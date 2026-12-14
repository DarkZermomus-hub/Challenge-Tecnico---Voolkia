"""Extracción: monedas, tasas de conversión, búsqueda paginada y detalle de ítems."""
from __future__ import annotations

import logging

from .api import MercadoLibreClient
from .config import Config

log = logging.getLogger(__name__)

# La API de búsqueda no devuelve resultados más allá de offset 1000.
LIMITE_OFFSET_API = 1000


def extraer_monedas(client: MercadoLibreClient, cfg: Config) -> list[dict]:
    return client.get(cfg.url("currencies"))


def extraer_conversion(client: MercadoLibreClient, cfg: Config,
                       desde: str, hacia: str) -> dict:
    """Tasa de `desde` a `hacia`. Devuelve {'ratio': ..., 'date_last_updated': ...}."""
    return client.get(cfg.url("currency_conversions"),
                      params={"from": desde, "to": hacia})


def buscar_publicaciones(client: MercadoLibreClient, cfg: Config) -> list[dict]:
    """Recorre /search de a `page_size` (50) hasta agotar resultados o llegar a `max_records`."""
    ext = cfg.extraction
    page_size = ext["page_size"]
    tope = min(ext["max_records"], LIMITE_OFFSET_API)
    resultados: list[dict] = []
    vistos: set[str] = set()
    offset = 0

    while offset < tope:
        pagina = client.get(cfg.url("search"), params={
            "q": ext["query"],
            "condition": ext["condition"],
            "limit": min(page_size, tope - offset),
            "offset": offset,
        })
        filas = pagina.get("results", [])
        if not filas:
            break
        for fila in filas:
            if fila["id"] not in vistos:        # la paginación puede repetir ids
                vistos.add(fila["id"])
                resultados.append(fila)
        total = pagina.get("paging", {}).get("total", 0)
        offset += page_size
        log.info("Búsqueda: %d/%d publicaciones", len(resultados), min(total, tope))
        if offset >= total:
            break
    return resultados[:tope]


def detalle_items(client: MercadoLibreClient, cfg: Config, ids: list[str]) -> list[dict]:
    """Detalle (garantía, shipping, ventas) vía multiget; descarta los ítems con error."""
    lote = cfg.extraction["items_multiget_size"]
    detalles: list[dict] = []
    for i in range(0, len(ids), lote):
        respuesta = client.get(cfg.url("items"), params={"ids": ",".join(ids[i:i + lote])})
        for entrada in respuesta:
            if entrada.get("code") == 200 and entrada.get("body"):
                detalles.append(entrada["body"])
            else:
                log.warning("Ítem omitido (code=%s)", entrada.get("code"))
    return detalles
