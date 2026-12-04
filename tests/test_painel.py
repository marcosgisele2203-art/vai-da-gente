import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pyotp
from fastapi.testclient import TestClient

from painel import accounts, app as web, store

ADMIN_PASSWORD = "admin senha de teste"
TEMP_PASSWORD = "senha temporaria teste"
NEW_PASSWORD = "senha nova do motorista"


class OperationTest(unittest.TestCase):
    def setUp(self):
        temporary = self.enterContext(tempfile.TemporaryDirectory())
        db = str(Path(temporary) / "operation.sqlite3")
        self.totp = pyotp.TOTP(pyotp.random_base32())
        self.enterContext(patch.multiple(store, DB_PATH=db))
        self.enterContext(patch.multiple(
            accounts, DB_PATH=db, TOTP_SECRET=self.totp.secret, SECURE_COOKIE=True,
        ))
        self.enterContext(patch.multiple(web, DB_PATH=db, PIX_KEY="loja@example.invalid"))
        self.enterContext(patch.dict("os.environ", {
            "VAI_ADMIN_USERNAME": "admin",
            "VAI_ADMIN_PASSWORD": ADMIN_PASSWORD,
        }))
        self.admin = self.enterContext(TestClient(web.app, base_url="https://testserver"))
        self.driver = self.enterContext(TestClient(web.app, base_url="https://testserver"))
        self.other = self.enterContext(TestClient(web.app, base_url="https://testserver"))

    def login_admin(self):
        self.assertEqual(self.admin.post("/api/login", json={
            "username": "admin", "password": ADMIN_PASSWORD,
        }).status_code, 401)
        data = {"username": "admin", "password": ADMIN_PASSWORD, "code": self.totp.now()}
        response = self.admin.post("/api/login", json=data)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("HttpOnly", response.headers["set-cookie"])
        self.assertIn("Secure", response.headers["set-cookie"])
        self.assertEqual(self.other.post("/api/login", json=data).status_code, 401)

    def add_driver(self, username, client):
        response = self.admin.post("/api/drivers", json={
            "username": username, "name": username.title(), "vehicle": "Moto", "password": TEMP_PASSWORD,
        })
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(client.post("/api/login", json={
            "username": username, "password": TEMP_PASSWORD,
        }).status_code, 200)
        self.assertTrue(client.get("/api/dashboard").json()["profile"]["change_password"])
        self.assertEqual(client.post("/api/purchases", json={
            "package_id": 1, "request_key": str(uuid4()),
        }).status_code, 403)
        self.assertEqual(client.post("/api/password", json={
            "current": TEMP_PASSWORD, "new": NEW_PASSWORD,
        }).status_code, 200)
        return response.json()["id"]

    def test_pix_credit_and_trip_are_atomic(self):
        self.login_admin()
        driver_id = self.add_driver("ana", self.driver)
        self.add_driver("bia", self.other)
        package_id = self.admin.post("/api/packages", json={
            "name": "Pacote piloto", "credits": 1, "price_cents": 1250,
        }).json()["id"]
        purchase = {"package_id": package_id, "request_key": str(uuid4())}
        purchase_id = self.driver.post("/api/purchases", json=purchase).json()["id"]
        self.assertEqual(self.driver.post("/api/purchases", json=purchase).json()["id"], purchase_id)
        self.assertEqual(self.other.get("/api/dashboard").json()["purchases"], [])

        path = f"/api/purchases/{purchase_id}/approve"
        payment = {"reference": "PIX-TESTE-01", "confirmed_cents": 1250}
        self.assertEqual(self.driver.post(path, json=payment).status_code, 403)
        self.assertEqual(self.admin.post(path, json={**payment, "confirmed_cents": 1249}).status_code, 409)
        with ThreadPoolExecutor(max_workers=2) as workers:
            result = list(workers.map(lambda _: self.admin.post(path, json=payment).status_code, range(2)))
        self.assertEqual(result, [200, 200])
        self.assertEqual(self.driver.get("/api/dashboard").json()["balance"], 1)
        other_id = self.other.post("/api/purchases", json={
            **purchase, "request_key": str(uuid4()),
        }).json()["id"]
        self.assertEqual(self.admin.post(f"/api/purchases/{other_id}/approve", json=payment).status_code, 409)

        trip = {"driver_id": driver_id, "origin": "Praça Central", "destination": "Mercado",
                "scheduled_at": "2031-04-10T08:00"}
        keys = [str(uuid4()), str(uuid4())]
        with ThreadPoolExecutor(max_workers=2) as workers:
            responses = list(workers.map(
                lambda key: self.admin.post("/api/trips", json={**trip, "request_key": key}), keys
            ))
        self.assertEqual(sorted(response.status_code for response in responses), [201, 409])
        trip_id = next(response.json()["id"] for response in responses if response.status_code == 201)
        summary = self.driver.get("/api/dashboard").json()
        self.assertEqual((summary["balance"], summary["reserved"]), (0, 1))
        self.assertEqual(summary["trips"][0]["scheduled_at"], "2031-04-10T12:00:00+00:00")
        self.assertEqual(self.other.get("/api/dashboard").json()["trips"], [])
        self.assertEqual(self.other.post(f"/api/trips/{trip_id}/complete", json={}).status_code, 404)
        self.assertEqual(self.driver.post(f"/api/trips/{trip_id}/cancel", json={}).status_code, 403)

        self.assertEqual(self.admin.post(f"/api/trips/{trip_id}/cancel", json={}).status_code, 200)
        self.assertEqual(self.driver.get("/api/dashboard").json()["balance"], 1)
        trip_id = self.admin.post("/api/trips", json={**trip, "request_key": str(uuid4())}).json()["id"]
        for _ in range(2):
            self.assertEqual(self.driver.post(f"/api/trips/{trip_id}/complete", json={}).status_code, 200)
        summary = self.driver.get("/api/dashboard").json()
        self.assertEqual((summary["balance"], summary["reserved"]), (0, 0))
        self.assertEqual([entry["amount"] for entry in summary["entries"]], [-1, 1])
        self.assertEqual(self.admin.post(f"/api/trips/{trip_id}/cancel", json={}).status_code, 409)

    def test_public_files_do_not_expose_database_or_api(self):
        self.assertEqual(self.driver.get("/").status_code, 200)
        self.assertEqual(self.driver.get("/painel").status_code, 200)
        self.assertEqual(self.driver.get("/painel/schema.sql").status_code, 404)
        self.assertEqual(self.driver.get("/api/dashboard").status_code, 401)
        self.assertEqual(self.driver.post("/api/login", content="{}").status_code, 415)
        self.assertEqual(self.driver.head("/manifest.webmanifest").headers["content-type"], "application/manifest+json")

    def test_self_registration_requires_admin_review(self):
        application = {
            "username": "Lia", "name": "Lia Silva", "vehicle": "Carro",
            "password": NEW_PASSWORD, "whatsapp": "+55 (67) 99999-0001",
        }
        self.assertEqual(self.driver.post("/api/signup", json={**application, "whatsapp": "999"}).status_code, 422)
        result = self.driver.post("/api/signup", json=application)
        self.assertEqual(result.status_code, 201, result.text)
        self.assertEqual(self.driver.post("/api/signup", json=application).status_code, 409)
        self.assertEqual(self.driver.post("/api/login", json={
            "username": "lia", "password": NEW_PASSWORD,
        }).status_code, 200)
        pending_profile = self.driver.get("/api/dashboard").json()
        self.assertEqual(set(pending_profile), {"profile"})
        self.assertEqual(pending_profile["profile"]["registration_status"], "pending")
        self.assertEqual(self.driver.post("/api/purchases", json={
            "package_id": 1, "request_key": str(uuid4()),
        }).status_code, 403)

        self.login_admin()
        admin_view = self.admin.get("/api/dashboard").json()
        self.assertEqual(admin_view["drivers"], [])
        registration = admin_view["registrations"][0]
        self.assertEqual(registration["whatsapp"], "5567999990001")
        driver_id = registration["id"]
        self.assertEqual(self.admin.post("/api/trips", json={
            "driver_id": driver_id, "request_key": str(uuid4()), "origin": "Praça", "destination": "Mercado",
        }).status_code, 404)
        path = f"/api/registrations/{driver_id}/approve"
        self.assertEqual(self.driver.post(path, json={}).status_code, 403)
        for _ in range(2):
            self.assertEqual(self.admin.post(path, json={}).status_code, 200)
        approved = self.driver.get("/api/dashboard").json()
        self.assertEqual(approved["profile"]["registration_status"], "active")
        self.assertEqual(approved["balance"], 0)
        self.assertNotIn("registrations", approved)

        self.assertEqual(self.other.post("/api/signup", json={
            **application, "username": "rute", "name": "Rute Silva", "whatsapp": "67 99999-0002",
        }).status_code, 201)
        second = self.admin.get("/api/dashboard").json()["registrations"][0]["id"]
        self.assertEqual(self.admin.post(f"/api/registrations/{second}/reject", json={}).status_code, 200)
        self.assertEqual(self.other.post("/api/login", json={
            "username": "rute", "password": NEW_PASSWORD,
        }).status_code, 200)
        rejected = self.other.get("/api/dashboard").json()
        self.assertEqual(set(rejected), {"profile"})
        self.assertEqual(rejected["profile"]["registration_status"], "rejected")

    def test_migrate_previous_database(self):
        path = Path(store.DB_PATH).with_name("previous.sqlite3")
        with sqlite3.connect(path) as connection:
            connection.executescript(store.SCHEMA.read_text() + "\nPRAGMA user_version = 1;")
            connection.execute(
                "INSERT INTO users(username, name, password_hash, role, vehicle) VALUES (?, ?, ?, 'driver', 'Moto')",
                ("bia", "Bia", accounts.PASSWORDS.hash(NEW_PASSWORD)),
            )
            connection.execute(
                """INSERT INTO packages(name, credits, price_cents) VALUES ('Pacote janeiro', 3, 2100)"""
            )
        with patch.object(store, "DB_PATH", str(path)):
            store.initialize()
            store.initialize()
            with store.database() as connection:
                self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 3)
                self.assertEqual(connection.execute("SELECT registration_status FROM users").fetchone()[0], "active")
                self.assertEqual(connection.execute("SELECT price_cents FROM packages").fetchone()[0], 2100)

    def client_from(self, host):
        return self.enterContext(TestClient(web.app, base_url="https://testserver", client=(host, 50000)))

    def test_wrong_passwords_from_other_network_do_not_lock_admin(self):
        attacker = self.client_from("203.0.113.9")
        for _ in range(8):
            self.assertEqual(attacker.post("/api/login", json={
                "username": "admin", "password": "senha errada",
            }).status_code, 401)
        self.assertEqual(attacker.post("/api/login", json={
            "username": "admin", "password": ADMIN_PASSWORD, "code": self.totp.now(),
        }).status_code, 429)
        self.login_admin()

        sprayer = self.client_from("203.0.113.10")
        codes = [sprayer.post("/api/login", json={"username": f"user{i}", "password": "x"}).status_code
                 for i in range(31)]
        self.assertEqual(codes[29:], [401, 429])

    def test_concurrent_attempts_respect_login_limit(self):
        attacker = self.client_from("203.0.113.11")
        attempt = {"username": "admin", "password": "senha errada"}
        with ThreadPoolExecutor(max_workers=12) as workers:
            codes = list(workers.map(lambda _: attacker.post("/api/login", json=attempt).status_code, range(12)))
        self.assertEqual(codes.count(401), 8)
        self.assertEqual(codes.count(429), 4)

    def test_signup_limit_uses_forwarded_client_address(self):
        from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

        proxied = ProxyHeadersMiddleware(web.app, trusted_hosts="127.0.0.1,172.16.0.0/12")
        proxy = self.enterContext(TestClient(proxied, base_url="https://testserver", client=("172.18.0.2", 50000)))
        application = {"name": "Teste", "vehicle": "Moto", "password": NEW_PASSWORD, "whatsapp": "67999990001"}

        def signup(index, client_ip):
            return proxy.post("/api/signup", json={**application, "username": f"teste{index}"},
                              headers={"X-Forwarded-For": f"198.51.100.77, {client_ip}"}).status_code

        self.assertEqual([signup(i, "198.51.100.1") for i in range(31)][29:], [201, 429])
        self.assertEqual(signup(99, "198.51.100.2"), 201)

    def test_admin_suspends_and_reactivates_driver(self):
        self.login_admin()
        driver_id = self.add_driver("caio", self.driver)
        package_id = self.admin.post("/api/packages", json={
            "name": "Pacote", "credits": 2, "price_cents": 1000,
        }).json()["id"]
        purchase_ids = [self.driver.post("/api/purchases", json={
            "package_id": package_id, "request_key": str(uuid4()),
        }).json()["id"] for _ in range(3)]
        fourth = self.driver.post("/api/purchases", json={"package_id": package_id, "request_key": str(uuid4())})
        self.assertEqual(fourth.status_code, 409)
        self.admin.post(f"/api/purchases/{purchase_ids[0]}/approve", json={
            "reference": "PIX-SUSPENDE", "confirmed_cents": 1000,
        })
        trip = {"driver_id": driver_id, "origin": "Rodoviária", "destination": "Hospital"}
        trip_id = self.admin.post("/api/trips", json={**trip, "request_key": str(uuid4())}).json()["id"]

        suspend = f"/api/drivers/{driver_id}/suspend"
        self.assertEqual(self.driver.post(suspend, json={}).status_code, 403)
        self.assertEqual(self.admin.post(suspend, json={}).status_code, 409)
        self.admin.post(f"/api/trips/{trip_id}/cancel", json={})
        self.assertEqual(self.admin.post(suspend, json={}).status_code, 200)
        self.assertEqual(self.driver.get("/api/dashboard").status_code, 401)
        self.assertEqual(self.driver.post("/api/login", json={
            "username": "caio", "password": NEW_PASSWORD,
        }).status_code, 200)
        self.assertEqual(self.driver.get("/api/dashboard").json()["profile"]["registration_status"], "suspended")
        self.assertEqual(self.driver.post("/api/purchases", json={
            "package_id": package_id, "request_key": str(uuid4()),
        }).status_code, 403)
        drivers = self.admin.get("/api/dashboard").json()["drivers"]
        self.assertEqual([driver["suspended"] for driver in drivers], [1])
        self.assertEqual(self.admin.post("/api/trips", json={**trip, "request_key": str(uuid4())}).status_code, 404)

        self.assertEqual(self.admin.post(f"/api/drivers/{driver_id}/reactivate", json={}).status_code, 200)
        summary = self.driver.get("/api/dashboard").json()
        self.assertEqual((summary["profile"]["registration_status"], summary["balance"]), ("active", 2))
        self.assertEqual(self.admin.post("/api/trips", json={**trip, "request_key": str(uuid4())}).status_code, 201)


if __name__ == "__main__":
    unittest.main()
