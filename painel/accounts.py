import hashlib
import os
import secrets
import time

import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import HTTPException, Request, Response

from painel.store import DB_PATH, database

PASSWORDS = PasswordHasher()
DUMMY_HASH = PASSWORDS.hash(secrets.token_urlsafe(32))
TOTP_SECRET = os.getenv("VAI_ADMIN_TOTP_SECRET", "").strip()
SESSION_SECONDS = 60 * 60 * 12
COOKIE = "vai_session"
LOGIN_WINDOW = 60 * 10
LOGIN_ATTEMPTS = 8
NETWORK_ATTEMPTS = 30
SECURE_COOKIE = os.getenv("VAI_COOKIE_SECURE", "1") != "0"


def bootstrap():
    if not DB_PATH:
        return
    name = os.getenv("VAI_ADMIN_USERNAME", "").strip().lower()
    password = os.getenv("VAI_ADMIN_PASSWORD", "")
    if len(TOTP_SECRET) < 32:
        raise RuntimeError("Configure a chave TOTP do administrador.")
    pyotp.TOTP(TOTP_SECRET).now()
    with database(write=True) as connection:
        admin = connection.execute("SELECT id FROM users WHERE role = 'admin'").fetchone()
        if admin:
            return
        if not (name and 12 <= len(password) <= 128):
            raise RuntimeError("Configure o usuário e a senha do primeiro administrador.")
        connection.execute(
            "INSERT INTO users(username, name, password_hash, role) VALUES (?, ?, ?, 'admin')",
            (name, "Administração", PASSWORDS.hash(password)),
        )


def token_hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def matches_password(password_hash: str, password: str) -> bool:
    try:
        return PASSWORDS.verify(password_hash, password)
    except VerifyMismatchError:
        return False


def account(
    request: Request, role: str | None = None, *, allow_change: bool = False, allow_unapproved: bool = False,
):
    token = request.cookies.get(COOKIE)
    if not token:
        raise HTTPException(401, "Entre na sua conta para continuar.")
    with database() as connection:
        user = connection.execute(
            """SELECT u.* FROM users u JOIN sessions s ON s.user_id = u.id
               WHERE s.token_hash = ? AND s.expires_at > ?""",
            (token_hash(token), int(time.time())),
        ).fetchone()
    if user is None:
        raise HTTPException(401, "Entre na sua conta para continuar.")
    if role and user["role"] != role:
        raise HTTPException(403, "Sua conta não tem permissão para esta ação.")
    if user["registration_status"] != "active" and not allow_unapproved:
        raise HTTPException(403, "O acesso ao painel depende da aprovação do seu cadastro.")
    if user["disabled_at"] and not allow_unapproved:
        raise HTTPException(403, "Seu acesso ao painel está suspenso. Fale com o atendimento.")
    if user["change_password"] and not allow_change:
        raise HTTPException(403, "Troque sua senha temporária para continuar.")
    return user


def limit_registration(request: Request):
    now = int(time.time())
    bucket = "signup:" + token_hash(client_host(request))
    with database(write=True) as connection:
        connection.execute("DELETE FROM login_limits WHERE expires_at <= ?", (now,))
        allowed = connection.execute(
            """INSERT INTO login_limits VALUES (?, 1, ?) ON CONFLICT(bucket)
               DO UPDATE SET failures = failures + 1 WHERE failures < 30""",
            (bucket, now + 3600),
        ).rowcount
    if not allowed:
        raise HTTPException(429, "Muitas solicitações de cadastro nesta rede. Tente novamente mais tarde.")


def totp_step(code: str, current: int, last: int):
    if not TOTP_SECRET or not code:
        return None
    totp = pyotp.TOTP(TOTP_SECRET)
    step = current // totp.interval
    for candidate in (step, step - 1, step + 1):
        expected = totp.at(candidate * totp.interval)
        if candidate > last and secrets.compare_digest(code, expected):
            return candidate
    return None


def client_host(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def reserve_login_attempt(connection, buckets, now: int):
    for bucket, limit in buckets:
        row = connection.execute("SELECT failures FROM login_limits WHERE bucket = ?", (bucket,)).fetchone()
        if row and row["failures"] >= limit:
            raise HTTPException(429, "Muitas tentativas. Aguarde 10 minutos antes de tentar entrar.")
    for bucket, _ in buckets:
        connection.execute(
            """INSERT INTO login_limits VALUES (?, 1, ?) ON CONFLICT(bucket)
               DO UPDATE SET failures = failures + 1""",
            (bucket, now + LOGIN_WINDOW),
        )


def login(request: Request, response: Response, username: str, password: str, code: str):
    now = int(time.time())
    host = client_host(request)
    # Os erros contam por usuário na mesma rede e por rede. Assim, quem erra a senha
    # de outra pessoa não bloqueia o acesso dela a partir de outro endereço.
    pair = "login:" + token_hash(username + "\n" + host)
    network = "network:" + token_hash(host)
    with database(write=True) as connection:
        connection.execute("DELETE FROM login_limits WHERE expires_at <= ?", (now,))
        reserve_login_attempt(connection, ((pair, LOGIN_ATTEMPTS), (network, NETWORK_ATTEMPTS)), now)
        user = connection.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()

    valid = matches_password(user["password_hash"] if user else DUMMY_HASH, password) and user is not None
    step = None
    if valid and user["role"] == "admin":
        step = totp_step(code, now, user["last_totp_step"])
        valid = step is not None
    if not valid:
        raise HTTPException(401, "Usuário, senha ou código de autenticação inválido.")

    token = secrets.token_urlsafe(32)
    with database(write=True) as connection:
        fresh = connection.execute("SELECT password_hash FROM users WHERE id = ?", (user["id"],)).fetchone()
        valid = fresh is not None and fresh["password_hash"] == user["password_hash"]
        if valid and step is not None:
            valid = connection.execute(
                "UPDATE users SET last_totp_step = ? WHERE id = ? AND last_totp_step < ?",
                (step, user["id"], step),
            ).rowcount == 1
        if valid:
            connection.execute("DELETE FROM login_limits WHERE bucket = ?", (pair,))
            connection.execute(
                "UPDATE login_limits SET failures = failures - 1 WHERE bucket = ? AND failures > 0", (network,)
            )
            connection.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
            connection.execute(
                "INSERT INTO sessions VALUES (?, ?, ?)", (token_hash(token), user["id"], now + SESSION_SECONDS)
            )
    if not valid:
        raise HTTPException(401, "Usuário, senha ou código de autenticação inválido.")
    response.set_cookie(
        COOKIE, token, max_age=SESSION_SECONDS, secure=SECURE_COOKIE, httponly=True, samesite="strict"
    )


def logout(request: Request, response: Response):
    token = request.cookies.get(COOKIE)
    if token:
        with database(write=True) as connection:
            connection.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash(token),))
    response.delete_cookie(COOKIE, secure=SECURE_COOKIE, httponly=True, samesite="strict")


def change_password(request: Request, current: str, new: str):
    user = account(request, allow_change=True)
    if current == new or not matches_password(user["password_hash"], current):
        raise HTTPException(400, "Informe a senha atual e escolha uma nova senha diferente.")
    new_hash = PASSWORDS.hash(new)
    with database(write=True) as connection:
        updated = connection.execute(
            "UPDATE users SET password_hash = ?, change_password = 0 WHERE id = ? AND password_hash = ?",
            (new_hash, user["id"], user["password_hash"]),
        ).rowcount
        if not updated:
            raise HTTPException(409, "A senha foi alterada. Entre novamente.")
        connection.execute(
            "DELETE FROM sessions WHERE user_id = ? AND token_hash != ?",
            (user["id"], token_hash(request.cookies[COOKIE])),
        )
