import re
import sqlite3
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from painel import accounts
from painel.store import DB_PATH, PIX_KEY, balance_sql, database, initialize, list_rows, record

ROOT = Path(__file__).resolve().parent.parent
MIRANDA = ZoneInfo("America/Campo_Grande")
USERNAME = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, pattern=r"^[A-Za-z0-9][A-Za-z0-9._@-]{2,79}$")]
PASSWORD = Annotated[str, StringConstraints(min_length=12, max_length=128)]
NAME = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
ADDRESS = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]
VEHICLE = Literal["Carro", "Moto"]
MONEY = Annotated[int, Field(gt=0, le=10000000)]
MAX_PENDING_PURCHASES = 3


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Payload):
    username: USERNAME
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    code: Annotated[str, StringConstraints(pattern=r"^(?:[0-9]{6})?$")] = ""


class PasswordChange(Payload):
    current: PASSWORD
    new: PASSWORD


class Driver(Payload):
    username: USERNAME
    name: NAME
    vehicle: VEHICLE
    password: PASSWORD


class Signup(Driver):
    whatsapp: Annotated[str, StringConstraints(max_length=32)]

    @field_validator("whatsapp")
    @classmethod
    def normalize_whatsapp(cls, value: str) -> str:
        number = re.sub(r"[\s()+.-]", "", value)
        if len(number) in (12, 13) and number.startswith("55"):
            number = number[2:]
        if not re.fullmatch(r"[1-9][0-9](?:9[0-9]{8}|[2-5][0-9]{7})", number):
            raise ValueError("Informe um número brasileiro com DDD.")
        return "55" + number


class Package(Payload):
    name: NAME
    credits: Annotated[int, Field(gt=0, le=1000)]
    price_cents: MONEY


class Purchase(Payload):
    package_id: Annotated[int, Field(gt=0)]
    request_key: UUID


class Payment(Payload):
    reference: Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z0-9-]{6,80}$")]
    confirmed_cents: MONEY


class Trip(Payload):
    driver_id: Annotated[int, Field(gt=0)]
    request_key: UUID
    origin: ADDRESS
    destination: ADDRESS
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    scheduled_at: datetime | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    initialize()
    accounts.bootstrap()
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def headers(request: Request, call_next):
    is_api = request.url.path.startswith("/api/")
    if is_api and request.method == "POST" and request.headers.get("content-type", "").split(";")[0] != "application/json":
        response = JSONResponse({"detail": "Envie os dados do formulário em JSON."}, status_code=415)
    else:
        response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store" if is_api or request.url.path == "/painel" else "no-cache"
    if request.url.path == "/painel":
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
    return response


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, error: RequestValidationError):
    if request.url.path == "/api/signup" and any(item["loc"] == ("body", "whatsapp") for item in error.errors()):
        return JSONResponse({"detail": "Informe um número de WhatsApp válido com DDD."}, status_code=422)
    return JSONResponse({"detail": "Confira os campos e tente novamente."}, status_code=422)


@app.get("/health")
def health():
    if DB_PATH:
        with database() as connection:
            connection.execute("SELECT id FROM users LIMIT 1").fetchone()
    return {"ok": True}


@app.api_route("/", methods=["GET", "HEAD"])
def home():
    return FileResponse(ROOT / "index.html")


@app.api_route("/painel", methods=["GET", "HEAD"])
def panel():
    return FileResponse(ROOT / "painel" / "index.html")


ASSETS = {
    "index.html", "styles.css", "app.js", "config.js", "sw.js", "manifest.webmanifest",
    "icons/app-192.png", "icons/app-512.png", "painel/painel.js", "painel/painel.css",
}


@app.post("/api/login")
def login(request: Request, body: Login, response: Response):
    accounts.login(request, response, body.username, body.password, body.code)
    return {"ok": True}


@app.post("/api/logout")
def logout(request: Request, response: Response):
    accounts.logout(request, response)
    return {"ok": True}


@app.post("/api/password")
def change_password(request: Request, body: PasswordChange):
    accounts.change_password(request, body.current, body.new)
    return {"ok": True}


@app.get("/api/dashboard")
def dashboard(request: Request):
    user = accounts.account(request, allow_change=True, allow_unapproved=True)
    profile = {key: user[key] for key in ("id", "name", "role", "vehicle", "change_password", "registration_status")}
    if user["disabled_at"]:
        profile["registration_status"] = "suspended"
    if user["change_password"] or profile["registration_status"] != "active":
        return {"profile": profile}
    with database() as connection:
        admin = user["role"] == "admin"
        selector = "" if admin else "WHERE driver_id = ?"
        params = () if admin else (user["id"],)
        result = {
            "profile": profile,
            "shop_open": bool(PIX_KEY),
            "packages": list_rows(connection, "SELECT * FROM packages " + ("" if admin else "WHERE active = 1") + " ORDER BY id DESC"),
            "purchases": list_rows(connection, f"""
                SELECT p.id, p.package_name, p.credits, p.price_cents, p.status, p.created_at,
                       p.payment_ref, u.name AS driver_name, CASE WHEN p.status = 'pending' THEN p.pix_key END AS pix_key
                FROM purchases p JOIN users u ON u.id = p.driver_id {selector}
                ORDER BY p.status != 'pending', p.id DESC LIMIT 100
            """, params),
            "trips": list_rows(connection, f"""
                SELECT t.id, t.origin, t.destination, t.notes, t.scheduled_at, t.status,
                       u.name AS driver_name, u.vehicle, t.created_at
                FROM trips t JOIN users u ON u.id = t.driver_id {selector}
                ORDER BY t.status != 'assigned', t.id DESC LIMIT 100
            """, params),
        }
        if admin:
            result["assigned_count"] = connection.execute(
                "SELECT COUNT(*) FROM trips WHERE status = 'assigned'"
            ).fetchone()[0]
            result["pending_count"] = connection.execute(
                "SELECT COUNT(*) FROM purchases WHERE status = 'pending'"
            ).fetchone()[0]
            result["drivers"] = list_rows(connection, f"""
                SELECT u.id, u.name, u.username, u.vehicle, u.whatsapp, ({balance_sql("u.id")}) AS available,
                       u.disabled_at IS NOT NULL AS suspended
                FROM users u WHERE u.role = 'driver' AND u.registration_status = 'active' ORDER BY u.name, u.id
            """)
            result["registrations"] = list_rows(connection, """
                SELECT id, name, username, vehicle, whatsapp
                FROM users WHERE role = 'driver' AND registration_status = 'pending' ORDER BY id
            """)
        else:
            result["balance"] = connection.execute(
                f"SELECT ({balance_sql('u.id')}) FROM users u WHERE u.id = ?", (user["id"],)
            ).fetchone()[0]
            result["reserved"] = connection.execute(
                "SELECT COUNT(*) FROM trips WHERE driver_id = ? AND status = 'assigned'", params
            ).fetchone()[0]
            result["entries"] = list_rows(connection, """
                SELECT amount, trip_id, purchase_id, created_at FROM credit_entries
                WHERE driver_id = ? ORDER BY id DESC LIMIT 100
            """, params)
    return result


def save_driver(body: Driver, *, whatsapp: str | None = None):
    self_registered = whatsapp is not None
    password_hash = accounts.PASSWORDS.hash(body.password)
    try:
        with database(write=True) as connection:
            driver_id = connection.execute(
                """INSERT INTO users(username, name, password_hash, role, vehicle, change_password,
                   registration_status, whatsapp) VALUES (?, ?, ?, 'driver', ?, ?, ?, ?)""",
                (body.username, body.name, password_hash, body.vehicle, int(not self_registered),
                 "pending" if self_registered else "active", whatsapp),
            ).lastrowid
    except sqlite3.IntegrityError as error:
        raise HTTPException(409, "Esse nome de usuário já está em uso.") from error
    return {"id": driver_id}


@app.post("/api/drivers", status_code=201)
def create_driver(request: Request, body: Driver):
    accounts.account(request, "admin")
    return save_driver(body)


@app.post("/api/signup", status_code=201)
def signup(request: Request, body: Signup):
    accounts.limit_registration(request)
    save_driver(body, whatsapp=body.whatsapp)
    return {"ok": True}


@app.post("/api/drivers/{driver_id}/{action}")
def driver_access(request: Request, driver_id: int, action: Literal["suspend", "reactivate"]):
    accounts.account(request, "admin")
    with database(write=True) as connection:
        driver = connection.execute(
            "SELECT disabled_at FROM users WHERE id = ? AND role = 'driver' AND registration_status = 'active'",
            (driver_id,),
        ).fetchone()
        if driver is None:
            raise HTTPException(404, "Motorista não encontrado.")
        if action == "reactivate":
            connection.execute("UPDATE users SET disabled_at = NULL WHERE id = ?", (driver_id,))
            return {"ok": True}
        if driver["disabled_at"]:
            return {"ok": True}
        assigned = connection.execute(
            "SELECT COUNT(*) FROM trips WHERE driver_id = ? AND status = 'assigned'", (driver_id,)
        ).fetchone()[0]
        if assigned:
            raise HTTPException(409, "Conclua ou cancele as viagens atribuídas a este motorista antes de suspender o acesso.")
        connection.execute("UPDATE users SET disabled_at = CURRENT_TIMESTAMP WHERE id = ?", (driver_id,))
        connection.execute("DELETE FROM sessions WHERE user_id = ?", (driver_id,))
    return {"ok": True}


@app.post("/api/registrations/{driver_id}/{action}")
def review_registration(request: Request, driver_id: int, action: Literal["approve", "reject"]):
    admin = accounts.account(request, "admin")
    status = "active" if action == "approve" else "rejected"
    with database(write=True) as connection:
        driver = connection.execute(
            "SELECT registration_status FROM users WHERE id = ? AND role = 'driver' AND whatsapp IS NOT NULL",
            (driver_id,),
        ).fetchone()
        if driver is None:
            raise HTTPException(404, "Cadastro não encontrado.")
        if driver["registration_status"] == status:
            return {"ok": True}
        if driver["registration_status"] != "pending":
            raise HTTPException(409, "Este cadastro já foi analisado.")
        connection.execute(
            """UPDATE users SET registration_status = ?, reviewed_by = ?, reviewed_at = CURRENT_TIMESTAMP
               WHERE id = ?""", (status, admin["id"], driver_id),
        )
    return {"ok": True}


@app.post("/api/packages", status_code=201)
def create_package(request: Request, body: Package):
    accounts.account(request, "admin")
    with database(write=True) as connection:
        package_id = connection.execute(
            "INSERT INTO packages(name, credits, price_cents) VALUES (?, ?, ?)",
            (body.name, body.credits, body.price_cents),
        ).lastrowid
    return {"id": package_id}


@app.post("/api/packages/{package_id}/disable")
def disable_package(request: Request, package_id: int):
    accounts.account(request, "admin")
    with database(write=True) as connection:
        record(connection, "packages", package_id)
        connection.execute("UPDATE packages SET active = 0 WHERE id = ?", (package_id,))
    return {"ok": True}


@app.post("/api/purchases", status_code=201)
def create_purchase(request: Request, body: Purchase):
    driver = accounts.account(request, "driver")
    with database(write=True) as connection:
        key = str(body.request_key)
        existing = connection.execute(
            "SELECT id, package_id FROM purchases WHERE driver_id = ? AND request_key = ?", (driver["id"], key)
        ).fetchone()
        if existing:
            if existing["package_id"] != body.package_id:
                raise HTTPException(409, "Este pedido de compra já existe para outro pacote.")
            return {"id": existing["id"]}
        if not PIX_KEY:
            raise HTTPException(409, "A loja ainda não está recebendo pagamentos.")
        pending = connection.execute(
            "SELECT COUNT(*) FROM purchases WHERE driver_id = ? AND status = 'pending'", (driver["id"],)
        ).fetchone()[0]
        if pending >= MAX_PENDING_PURCHASES:
            raise HTTPException(
                409, f"Você já tem {MAX_PENDING_PURCHASES} pedidos aguardando pagamento. "
                "Pague um deles ou peça ao atendimento para cancelar antes de criar outro.",
            )
        package = record(connection, "packages", body.package_id)
        if not package["active"]:
            raise HTTPException(409, "Este pacote saiu da loja. Atualize a página e escolha outro.")
        purchase_id = connection.execute(
            """INSERT INTO purchases(driver_id, package_id, package_name, credits, price_cents, pix_key, request_key)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (driver["id"], package["id"], package["name"], package["credits"], package["price_cents"], PIX_KEY, key),
        ).lastrowid
    return {"id": purchase_id}


@app.post("/api/purchases/{purchase_id}/approve")
def approve_purchase(request: Request, purchase_id: int, body: Payment):
    admin = accounts.account(request, "admin")
    try:
        with database(write=True) as connection:
            purchase = record(connection, "purchases", purchase_id)
            if body.confirmed_cents != purchase["price_cents"]:
                raise HTTPException(409, "O valor recebido precisa corresponder ao valor do pedido.")
            if purchase["status"] == "approved" and purchase["payment_ref"] == body.reference:
                return {"ok": True}
            if purchase["status"] != "pending":
                raise HTTPException(409, "Esse pedido já foi resolvido.")
            connection.execute(
                """UPDATE purchases SET status = 'approved', payment_ref = ?, decided_by = ?,
                   decided_at = CURRENT_TIMESTAMP WHERE id = ?""",
                (body.reference, admin["id"], purchase_id),
            )
            connection.execute(
                "INSERT INTO credit_entries(driver_id, amount, purchase_id) VALUES (?, ?, ?)",
                (purchase["driver_id"], purchase["credits"], purchase_id),
            )
    except sqlite3.IntegrityError as error:
        raise HTTPException(409, "A referência bancária já foi usada em outra compra.") from error
    return {"ok": True}


@app.post("/api/purchases/{purchase_id}/cancel")
def cancel_purchase(request: Request, purchase_id: int):
    admin = accounts.account(request, "admin")
    with database(write=True) as connection:
        purchase = record(connection, "purchases", purchase_id)
        if purchase["status"] == "approved":
            raise HTTPException(409, "Essa compra já foi confirmada.")
        if purchase["status"] == "pending":
            connection.execute(
                """UPDATE purchases SET status = 'cancelled', decided_by = ?,
                   decided_at = CURRENT_TIMESTAMP WHERE id = ?""", (admin["id"], purchase_id)
            )
    return {"ok": True}


@app.post("/api/trips", status_code=201)
def create_trip(request: Request, body: Trip):
    admin = accounts.account(request, "admin")
    scheduled_at = body.scheduled_at
    if scheduled_at is not None:
        if scheduled_at.tzinfo is None:
            scheduled_at = scheduled_at.replace(tzinfo=MIRANDA)
        scheduled_at = scheduled_at.astimezone(timezone.utc).isoformat()
    with database(write=True) as connection:
        key = str(body.request_key)
        existing = connection.execute("SELECT * FROM trips WHERE request_key = ?", (key,)).fetchone()
        details = (body.driver_id, body.origin, body.destination, body.notes, scheduled_at)
        if existing:
            if details != tuple(existing[field] for field in ("driver_id", "origin", "destination", "notes", "scheduled_at")):
                raise HTTPException(409, "O envio anterior já registrou uma viagem. Atualize a lista antes de repetir.")
            return {"id": existing["id"]}
        driver = connection.execute(
            f"""SELECT ({balance_sql('u.id')}) AS available FROM users u
                WHERE u.id = ? AND u.role = 'driver' AND u.registration_status = 'active'
                AND u.disabled_at IS NULL""", (body.driver_id,)
        ).fetchone()
        if driver is None:
            raise HTTPException(404, "Motorista não encontrado.")
        if driver["available"] < 1:
            raise HTTPException(409, "O motorista precisa de 1 crédito disponível para receber esta viagem.")
        trip_id = connection.execute(
            """INSERT INTO trips(created_by, request_key, driver_id, origin, destination, notes, scheduled_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""", (admin["id"], key, *details)
        ).lastrowid
    return {"id": trip_id}


@app.post("/api/trips/{trip_id}/{action}")
def finish_trip(request: Request, trip_id: int, action: Literal["complete", "cancel"]):
    user = accounts.account(request, "admin" if action == "cancel" else None)
    new_status = "completed" if action == "complete" else "cancelled"
    with database(write=True) as connection:
        trip = record(connection, "trips", trip_id)
        if user["role"] == "driver" and trip["driver_id"] != user["id"]:
            raise HTTPException(404, "Registro não encontrado.")
        if trip["status"] == new_status:
            return {"ok": True}
        if trip["status"] != "assigned":
            raise HTTPException(409, "Essa viagem já foi resolvida.")
        connection.execute(
            "UPDATE trips SET status = ?, decided_by = ?, decided_at = CURRENT_TIMESTAMP WHERE id = ?",
            (new_status, user["id"], trip_id),
        )
        if new_status == "completed":
            connection.execute(
                "INSERT INTO credit_entries(driver_id, amount, trip_id) VALUES (?, -1, ?)", (trip["driver_id"], trip_id)
            )
    return {"ok": True}


@app.api_route("/{path:path}", methods=["GET", "HEAD"])
def static_file(path: str):
    if path not in ASSETS:
        raise HTTPException(404, "Página não encontrada.")
    mime = "application/manifest+json" if path == "manifest.webmanifest" else None
    return FileResponse(ROOT / path, media_type=mime)
