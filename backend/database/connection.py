from contextlib import contextmanager
from dataclasses import replace
import os

import pymysql
from pymysql.cursors import DictCursor

from backend.config import Settings


def connect(settings: Settings, *, database=True):
    if not settings.password or (settings.production and not settings.tls_ca):
        raise pymysql.OperationalError("Database credentials or TLS configuration unavailable")
    tls = {}
    if settings.tls_ca:
        tls.update(ssl_ca=settings.tls_ca, ssl_verify_cert=True, ssl_verify_identity=True)
    return pymysql.connect(
        host=settings.host, port=settings.port, user=settings.username,
        password=settings.password, database=settings.database if database else None,
        charset="utf8mb4", cursorclass=DictCursor, autocommit=False,
        connect_timeout=3, read_timeout=30, write_timeout=30, **tls,
    )


@contextmanager
def transaction(settings: Settings):
    connection = connect(settings)
    try:
        with connection.cursor() as cursor:
            yield cursor
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()


def migration_settings():
    return replace(
        Settings.from_env(),
        username=os.getenv("PK_MIGRATION_USER", "project_k_migrator"),
        password=os.getenv("PK_MIGRATION_PASSWORD", ""),
    )


def writer_configured(settings):
    return bool(settings.writer_username and settings.writer_password
                and settings.writer_username != settings.username
                and settings.writer_password != settings.password)


def writer_settings(settings):
    if not writer_configured(settings):
        raise pymysql.OperationalError("Dedicated dataset writer is unavailable")
    return replace(settings, username=settings.writer_username, password=settings.writer_password)


def read_snapshot(db):
    db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
    db.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
