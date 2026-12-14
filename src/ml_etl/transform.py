"""Transformación: JSON de la API -> filas planas listas para cargar."""
from __future__ import annotations

import unicodedata
from datetime import datetime


def _normalizar(texto: str | None) -> str:
    sin_acentos = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in sin_acentos if not unicodedata.combining(c)).strip().lower()


def _fecha(valor: str | None) -> datetime | None:
    if not valor:
        return None
    # "2026-01-05T12:30:00.000Z" -> naive UTC
    return datetime.fromisoformat(valor.replace("Z", "+00:00")).replace(tzinfo=None)


def _valor_sale_term(item: dict, term_id: str) -> str | None:
    for term in item.get("sale_terms") or []:
        if term.get("id") == term_id:
            return term.get("value_name")
    return None


def tiene_garantia(item: dict) -> bool:
    """True si la publicación declara una garantía real.

    Mira el campo `warranty` (texto libre) y el término de venta WARRANTY_TYPE.
    "Sin garantía" cuenta como NO tener garantía.
    """
    for texto in (item.get("warranty"), _valor_sale_term(item, "WARRANTY_TYPE")):
        valor = _normalizar(texto)
        if valor and not valor.startswith("sin garantia"):
            return True
    return False


def transformar_item(item: dict, job_run: datetime) -> dict:
    envio = item.get("shipping") or {}
    return {
        "item_id": item["id"],
        "title": item.get("title"),
        "seller_id": item["seller_id"],
        "category_id": item.get("category_id"),
        "condition": item.get("condition"),
        "price": item.get("price"),
        "currency_id": item.get("currency_id"),
        "sold_quantity": item.get("sold_quantity"),
        "available_quantity": item.get("available_quantity"),
        "listing_type_id": item.get("listing_type_id"),
        "has_warranty": tiene_garantia(item),
        "warranty": item.get("warranty") or _valor_sale_term(item, "WARRANTY_TYPE"),
        "shipping_mode": envio.get("mode"),
        "logistic_type": envio.get("logistic_type"),
        "free_shipping": envio.get("free_shipping"),
        "store_pick_up": envio.get("store_pick_up"),
        "permalink": item.get("permalink"),
        "date_created": _fecha(item.get("date_created")),
        "job_run": job_run,
    }


def transformar_vendedores(publicaciones: list[dict], job_run: datetime) -> list[dict]:
    """Un vendedor por id, con el nickname que trae el resultado de búsqueda."""
    vendedores: dict[int, dict] = {}
    for pub in publicaciones:
        vendedor = pub.get("seller") or {}
        if vendedor.get("id") is not None:
            vendedores[vendedor["id"]] = {
                "seller_id": vendedor["id"],
                "nickname": vendedor.get("nickname"),
                "job_run": job_run,
            }
    return list(vendedores.values())


def transformar_monedas(monedas: list[dict], job_run: datetime) -> list[dict]:
    return [{
        "currency_id": m["id"],
        "description": m.get("description"),
        "symbol": m.get("symbol"),
        "decimal_places": m.get("decimal_places"),
        "job_run": job_run,
    } for m in monedas]


def transformar_conversion(desde: str, hacia: str, respuesta: dict, job_run: datetime) -> dict:
    return {
        "from_currency_id": desde,
        "to_currency_id": hacia,
        "ratio": respuesta["ratio"],
        "date_last_updated": _fecha(respuesta.get("date_last_updated")),
        "job_run": job_run,
    }
