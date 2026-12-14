import os
from contextlib import contextmanager
from pathlib import Path
from threading import BoundedSemaphore
import mysql.connector
from dotenv import load_dotenv

load_dotenv()
slots = BoundedSemaphore(4)


def production():
    mode = os.getenv("PRODUCTION", "0")
    if mode not in {"0", "1"} or (os.getenv("VERCEL") == "1" and mode != "1"):
        raise RuntimeError("Set PRODUCTION=1 for a hosted deployment.")
    return mode == "1"


def connection_options():
    hosted = production()
    host = os.getenv("DB_HOST", "localhost").strip()
    local = host.lower() in {"localhost", "127.0.0.1", "::1"}
    if not host or (hosted and local):
        raise RuntimeError("Configure DB_HOST with the managed database hostname.")
    for key in ("DB_NAME", "DB_USER", "DB_PASSWORD"):
        if not os.getenv(key):
            raise RuntimeError(f"Configure {key}.")
    port = int(os.getenv("DB_PORT", "3306"))
    if not 1 <= port <= 65535:
        raise RuntimeError("Configure a valid DB_PORT.")
    options = dict(host=host, port=port, database=os.environ["DB_NAME"],
                   user=os.environ["DB_USER"], password=os.environ["DB_PASSWORD"],
                   connection_timeout=5, read_timeout=20, write_timeout=20, use_pure=True)
    ca = os.getenv("DB_SSL_CA")
    if hosted or not local or ca:
        options.update(ssl_verify_cert=True, ssl_verify_identity=True)
        if ca:
            if not Path(ca).is_file():
                raise RuntimeError("DB_SSL_CA must name a readable CA certificate file.")
            options["ssl_ca"] = ca
    return options


@contextmanager
def transaction(lock=False):
    if not slots.acquire(timeout=3):
        raise mysql.connector.errors.PoolError("Database connection limit reached.")
    try:
        with mysql.connector.connect(**connection_options()) as connection:
            with connection.cursor(dictionary=True, buffered=True) as cursor:
                connection.start_transaction(isolation_level="READ COMMITTED")
                try:
                    cursor.execute("SET time_zone = '+05:30'")
                    cursor.execute("SET SESSION innodb_lock_wait_timeout = 8, max_execution_time = 15000")
                    if lock:
                        cursor.execute("SELECT id FROM operations_lock WHERE id=1 FOR UPDATE")
                        if not cursor.fetchone():
                            raise RuntimeError("Initialise the operations lock.")
                    yield cursor
                    connection.commit()
                except Exception:
                    connection.rollback()
                    raise
    finally:
        slots.release()


def rows(cursor, sql, values=()):
    cursor.execute(sql, values)
    return cursor.fetchall()


def one(cursor, sql, values=()):
    records = rows(cursor, sql, values)
    return records[0] if records else None
