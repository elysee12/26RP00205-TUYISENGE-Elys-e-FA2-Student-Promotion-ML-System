"""Thin PyMySQL layer. All SQL is parameterised (no string-built queries from user input)."""
import contextlib
from decimal import Decimal

import pymysql
from flask import current_app, g


def _connect():
    c = current_app.config
    return pymysql.connect(host=c["DB_HOST"], port=c["DB_PORT"], user=c["DB_USER"], password=c["DB_PASSWORD"],
                           database=c["DEPLOY_DB_NAME"], charset="utf8mb4",
                           cursorclass=pymysql.cursors.DictCursor, autocommit=True)


def get_conn():
    if "db" not in g:
        g.db = _connect()
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


@contextlib.contextmanager
def tx():
    """Database transaction: commit on success, roll back on ANY exception."""
    conn = get_conn()
    conn.begin()
    cur = conn.cursor()
    try:
        yield cur
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        cur.close()


def q_all(sql, args=()):
    with get_conn().cursor() as cur:
        cur.execute(sql, args)
        return cur.fetchall()


def q_one(sql, args=()):
    with get_conn().cursor() as cur:
        cur.execute(sql, args)
        return cur.fetchone()


def plain(v):
    """Make DB values JSON-safe (Decimal -> float)."""
    if isinstance(v, Decimal):
        return float(v)
    return v
