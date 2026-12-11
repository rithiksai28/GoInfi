import os
from contextlib import contextmanager
import mysql.connector
from dotenv import load_dotenv

load_dotenv()


@contextmanager
def transaction(lock=False):
    connection = mysql.connector.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "3306")),
        database=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
    )
    cursor = connection.cursor(dictionary=True, buffered=True)
    try:
        connection.start_transaction(isolation_level="READ COMMITTED")
        cursor.execute("SET time_zone = '+05:30'")
        if lock:
            # One short write transaction at a time across the small transport fleet.
            cursor.execute("SELECT id FROM operations_lock WHERE id=1 FOR UPDATE")
            if not cursor.fetchone():
                raise RuntimeError("Initialise the operations lock.")
        yield cursor
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()


def rows(cursor, sql, values=()):
    cursor.execute(sql, values)
    return cursor.fetchall()


def one(cursor, sql, values=()):
    records = rows(cursor, sql, values)
    return records[0] if records else None
