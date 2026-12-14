"""Punto de entrada: python -m ml_etl.main [--init-db] [--dry-run]."""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime, timezone

from . import extract, transform
from .api import ApiError, MercadoLibreClient
from .config import (ConfigError, cargar_conexion_db, cargar_config,
                     cargar_credenciales)
from .load import cargar, crear_esquema

log = logging.getLogger("ml_etl")


def ejecutar(client: MercadoLibreClient, cfg, job_run: datetime) -> dict[str, list[dict]]:
    """Extract + Transform. Devuelve {tabla: filas} sin tocar la base."""
    destino = cfg.extraction["target_currency"]

    publicaciones = extract.buscar_publicaciones(client, cfg)
    detalles = extract.detalle_items(client, cfg, [p["id"] for p in publicaciones])
    items = [transform.transformar_item(d, job_run) for d in detalles]

    # Tasas hacia USD solo para las monedas que aparecen en las publicaciones.
    monedas_usadas = {i["currency_id"] for i in items if i["currency_id"]} - {destino}
    conversiones = []
    for moneda in sorted(monedas_usadas):
        try:
            resp = extract.extraer_conversion(client, cfg, moneda, destino)
            conversiones.append(transform.transformar_conversion(moneda, destino, resp, job_run))
        except ApiError as exc:
            log.error("Sin tasa %s->%s (%s): esos precios no entrarán al promedio en USD",
                      moneda, destino, exc)

    return {
        "currencies": transform.transformar_monedas(extract.extraer_monedas(client, cfg), job_run),
        "currency_conversions": conversiones,
        "sellers": transform.transformar_vendedores(publicaciones, job_run),
        "items": items,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ETL de publicaciones de Mercado Libre")
    parser.add_argument("--init-db", action="store_true", help="crea las tablas antes de cargar")
    parser.add_argument("--dry-run", action="store_true", help="extrae y transforma sin cargar")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # Misma fecha/hora para todas las filas de la corrida.
    job_run = datetime.now(timezone.utc).replace(microsecond=0, tzinfo=None)

    try:
        cfg = cargar_config()
        client = MercadoLibreClient(cfg, cargar_credenciales())
        datos = ejecutar(client, cfg, job_run)
        resumen = {t: len(f) for t, f in datos.items()}
        log.info("Extraído y transformado (JOB_RUN=%s): %s", job_run, resumen)
        if args.dry_run:
            return 0
        conexion = cargar_conexion_db()
        if args.init_db:
            crear_esquema(conexion)
        log.info("Cargado: %s", cargar(conexion, datos))
        return 0
    except (ConfigError, ApiError) as exc:
        log.error("%s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
