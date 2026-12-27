"""Local connections for loading the five independent synthetic data sources."""

import os
from contextlib import contextmanager


@contextmanager
def relational(system):
    if system == "lending":
        import pymysql

        conn = pymysql.connect(
            host="127.0.0.1",
            port=int(os.getenv("ESI_MYSQL_PORT", "3307")),
            user="esi",
            password="esi_local_only",
            database="lending",
        )
    else:
        import psycopg

        port = int(
            os.getenv(
                f"ESI_{system.upper()}_PORT", "5433" if system == "core" else "5434"
            )
        )
        conn = psycopg.connect(
            host="127.0.0.1",
            port=port,
            user="esi",
            password="esi_local_only",
            dbname=system,
        )
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def mongo():
    from pymongo import MongoClient

    from .local_auth import local_password

    return MongoClient(
        "127.0.0.1",
        int(os.getenv("ESI_MONGO_PORT", "27018")),
        username="esi_app",
        password=os.getenv("ESI_MONGO_APP_PASSWORD") or local_password("mongo_app"),
        authSource="kyc",
        serverSelectionTimeoutMS=5000,
    )


def clickhouse():
    import clickhouse_connect

    return clickhouse_connect.get_client(
        host="127.0.0.1",
        port=int(os.getenv("ESI_CLICKHOUSE_PORT", "8124")),
        username="esi",
        password="esi_local_only",
        database="trading",
    )
