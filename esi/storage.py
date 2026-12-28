"""Local connections for loading the five independent synthetic data sources."""

import os
from contextlib import contextmanager
from pathlib import Path


def host(system):
    return system if os.getenv("HARBOR_SOURCE_DOCKER") == "1" else "127.0.0.1"


@contextmanager
def relational(system):
    if system == "lending":
        import pymysql

        conn = pymysql.connect(
            host=host(system),
            port=int(os.getenv("ESI_MYSQL_PORT", "3307")),
            user="esi",
            password=os.getenv("ESI_" + system.upper() + "_PASSWORD", "esi_local_only"),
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
            host=host(system),
            port=port,
            user="esi",
            password=os.getenv("ESI_" + system.upper() + "_PASSWORD", "esi_local_only"),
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
        host("kyc"),
        int(os.getenv("ESI_MONGO_PORT", "27018")),
        username="esi_app",
        password=(
            (
                Path(
                    os.getenv(
                        "HARBOR_OPERATOR_DIR",
                        Path(os.environ["HC16_HOME"]) / "operator",
                    )
                )
                / "mongo_app.secret"
            )
            .read_text()
            .strip()
            if os.getenv("HARBOR_OPERATIONAL") == "1"
            else os.getenv("ESI_MONGO_APP_PASSWORD") or local_password("mongo_app")
        ),
        authSource="kyc",
        serverSelectionTimeoutMS=5000,
    )


def clickhouse():
    import clickhouse_connect

    return clickhouse_connect.get_client(
        host=host("trading"),
        port=int(os.getenv("ESI_CLICKHOUSE_PORT", "8124")),
        username="esi",
        password=os.getenv("ESI_TRADING_PASSWORD", "esi_local_only"),
        database="trading",
    )
