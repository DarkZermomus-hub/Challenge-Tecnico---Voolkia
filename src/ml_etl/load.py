"""Carga en PostgreSQL: una sola transacción por corrida (todo o nada)."""
from __future__ import annotations

import logging
from pathlib import Path

import psycopg

from .config import RAIZ, ConexionDB

log = logging.getLogger(__name__)

DDL = RAIZ / "sql" / "ddl.sql"

# Columnas por tabla; el orden define el INSERT.
TABLAS = {
    "currencies": ["currency_id", "description", "symbol", "decimal_places", "job_run"],
    "currency_conversions": ["from_currency_id", "to_currency_id", "ratio",
                             "date_last_updated", "job_run"],
    "sellers": ["seller_id", "nickname", "job_run"],
    "items": ["item_id", "title", "seller_id", "category_id", "condition", "price",
              "currency_id", "sold_quantity", "available_quantity", "listing_type_id",
              "has_warranty", "warranty", "shipping_mode", "logistic_type",
              "free_shipping", "store_pick_up", "permalink", "date_created", "job_run"],
}


def crear_esquema(conexion: ConexionDB, ruta_ddl: Path = DDL) -> None:
    with psycopg.connect(conexion.dsn()) as conn:
        conn.execute(ruta_ddl.read_text(encoding="utf-8"))
    log.info("Esquema creado/verificado")


def _insert_sql(tabla: str) -> str:
    cols = TABLAS[tabla]
    marcadores = ", ".join(f"%({c})s" for c in cols)
    # Si se reintenta la misma corrida no duplica filas.
    return f"INSERT INTO {tabla} ({', '.join(cols)}) VALUES ({marcadores}) ON CONFLICT DO NOTHING"


def cargar(conexion: ConexionDB, datos: dict[str, list[dict]]) -> dict[str, int]:
    """Inserta `datos` ({tabla: [filas]}) en una única transacción. Devuelve filas por tabla."""
    conteo: dict[str, int] = {}
    with psycopg.connect(conexion.dsn()) as conn:   # commit al salir; rollback ante error
        with conn.cursor() as cur:
            for tabla, filas in datos.items():
                if filas:
                    cur.executemany(_insert_sql(tabla), filas)
                conteo[tabla] = len(filas)
    return conteo
