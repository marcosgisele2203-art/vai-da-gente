import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from fastapi import HTTPException

DB_PATH = os.getenv("VAI_DB", "")
SCHEMA = Path(__file__).with_name("schema.sql")
PIX_KEY = os.getenv("VAI_PIX_KEY", "").strip()


@contextmanager
def database(write: bool = False):
    if not DB_PATH:
        raise HTTPException(503, "O painel ainda não foi configurado.")
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield connection
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize():
    if not DB_PATH:
        return
    os.umask(0o077)
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    with database(write=True) as connection:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version == 1:
            return
        if version != 0:
            raise RuntimeError("Versão de banco incompatível com este aplicativo.")
        # The initial schema is applied atomically and can be rerun on restart.
        connection.executescript("BEGIN IMMEDIATE;\n" + SCHEMA.read_text() + "\nPRAGMA user_version = 1;")


def balance_sql(driver_expression: str) -> str:
    return f"""
        COALESCE((SELECT SUM(amount) FROM credit_entries WHERE driver_id = {driver_expression}), 0)
        - (SELECT COUNT(*) FROM trips WHERE driver_id = {driver_expression} AND status = 'assigned')
    """


def list_rows(connection, sql, params=()):
    return [dict(row) for row in connection.execute(sql, params)]


def record(connection, table, record_id):
    row = connection.execute(f"SELECT * FROM {table} WHERE id = ?", (record_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Registro não encontrado.")
    return row
