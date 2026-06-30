from __future__ import annotations

import pyodbc

PREFERRED_SQL_SERVER_DRIVERS = [
    "ODBC Driver 18 for SQL Server",
    "ODBC Driver 17 for SQL Server",
    "ODBC Driver 13 for SQL Server",
    "ODBC Driver 11 for SQL Server",
    "SQL Server Native Client 11.0",
    "SQL Server Native Client 10.0",
    "SQL Server",
]


def list_sql_server_drivers() -> list[str]:
    installed = pyodbc.drivers()
    return [name for name in PREFERRED_SQL_SERVER_DRIVERS if name in installed]


def resolve_sql_server_driver(requested: str | None = None) -> str:
    """Pick an installed SQL Server ODBC driver.

    If *requested* is set and not ``auto``, use it when installed.
    Otherwise walk :data:`PREFERRED_SQL_SERVER_DRIVERS`.
    """
    installed = set(pyodbc.drivers())
    if requested and requested.strip().lower() not in ("", "auto"):
        if requested in installed:
            return requested
        available = list_sql_server_drivers() or sorted(installed)
        raise ValueError(
            f"ODBC driver '{requested}' is not installed. "
            f"Available SQL Server drivers: {', '.join(available) or '(none)'}. "
            f"Set driver: auto in config or install Microsoft ODBC Driver for SQL Server."
        )

    for name in PREFERRED_SQL_SERVER_DRIVERS:
        if name in installed:
            return name

    raise ValueError(
        "No SQL Server ODBC driver found. Install "
        "'ODBC Driver 17 for SQL Server' or set driver explicitly in config. "
        f"Installed drivers: {', '.join(sorted(installed))}"
    )


def build_sql_server_connection_string(
    *,
    driver: str,
    host: str,
    port: int,
    database: str,
    username: str,
    password: str,
    trust_server_certificate: bool = False,
) -> str:
    odbc_driver = resolve_sql_server_driver(driver)
    trust = "yes" if trust_server_certificate else "no"
    return (
        f"DRIVER={{{odbc_driver}}};"
        f"SERVER={host},{port};"
        f"DATABASE={database};"
        f"UID={username};PWD={password};"
        f"TrustServerCertificate={trust};"
    )
