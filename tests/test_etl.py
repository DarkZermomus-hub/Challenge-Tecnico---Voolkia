"""Pruebas offline: sin red ni base de datos (API simulada)."""
from datetime import datetime

import pytest
import requests

from ml_etl import extract, transform
from ml_etl.api import ApiError, MercadoLibreClient
from ml_etl.config import Config, Credenciales

JOB_RUN = datetime(2026, 1, 1, 12, 0, 0)

CFG = Config(
    api={
        "base_url": "https://api.test", "site_id": "MLA", "timeout_seconds": 5,
        "max_retries": 2, "backoff_seconds": 0,
        "endpoints": {"token": "/oauth/token", "currencies": "/currencies",
                      "currency_conversions": "/currency_conversions/search",
                      "search": "/sites/{site_id}/search", "items": "/items"},
    },
    extraction={"query": "Samsung Galaxy S24", "condition": "new", "page_size": 50,
                "max_records": 120, "items_multiget_size": 20, "target_currency": "USD"},
    database={},
)


class FakeClient:
    """Reemplaza MercadoLibreClient: contesta /search con 130 resultados paginados."""

    def __init__(self, total=130):
        self.total = total
        self.llamadas = []

    def get(self, url, params=None):
        self.llamadas.append((url, params))
        if url.endswith("/search"):
            ini = params["offset"]
            fin = min(ini + params["limit"], self.total)
            return {"paging": {"total": self.total},
                    "results": [{"id": f"MLA{n}"} for n in range(ini, fin)]}
        if url.endswith("/items"):
            return [{"code": 200, "body": {"id": i}} for i in params["ids"].split(",")]
        raise AssertionError(url)


def test_paginado_de_50_y_tope_max_records():
    client = FakeClient()
    res = extract.buscar_publicaciones(client, CFG)
    assert len(res) == 120                                   # tope de config
    pedidos = [p for u, p in client.llamadas if u.endswith("/search")]
    assert [p["offset"] for p in pedidos] == [0, 50, 100]
    assert [p["limit"] for p in pedidos] == [50, 50, 20]
    assert all(p["condition"] == "new" for p in pedidos)     # solo nuevos


def test_multiget_en_lotes_de_20():
    client = FakeClient()
    ids = [f"MLA{n}" for n in range(45)]
    assert len(extract.detalle_items(client, CFG, ids)) == 45
    assert len([1 for u, _ in client.llamadas if u.endswith("/items")]) == 3


@pytest.mark.parametrize("item,esperado", [
    ({"warranty": "Garantía de fábrica: 12 meses"}, True),
    ({"warranty": None, "sale_terms": [{"id": "WARRANTY_TYPE", "value_name": "Garantía del vendedor"}]}, True),
    ({"warranty": "Sin garantía"}, False),
    ({"warranty": None, "sale_terms": [{"id": "WARRANTY_TYPE", "value_name": "Sin garantía"}]}, False),
    ({}, False),
])
def test_tiene_garantia(item, esperado):
    assert transform.tiene_garantia(item) is esperado


def test_transformar_item_y_job_run():
    fila = transform.transformar_item({
        "id": "MLA1", "seller_id": 7, "price": 1500000.5, "currency_id": "ARS",
        "sold_quantity": 25, "condition": "new", "date_created": "2026-01-05T12:30:00.000Z",
        "warranty": "12 meses",
        "shipping": {"mode": "me2", "logistic_type": "fulfillment",
                     "free_shipping": True, "store_pick_up": False},
    }, JOB_RUN)
    assert fila["has_warranty"] is True
    assert fila["shipping_mode"] == "me2" and fila["logistic_type"] == "fulfillment"
    assert fila["date_created"] == datetime(2026, 1, 5, 12, 30)
    assert fila["job_run"] == JOB_RUN


def test_vendedores_sin_duplicados():
    pubs = [{"seller": {"id": 1, "nickname": "A"}}, {"seller": {"id": 1, "nickname": "A"}},
            {"seller": {"id": 2, "nickname": "B"}}, {}]
    assert [v["seller_id"] for v in transform.transformar_vendedores(pubs, JOB_RUN)] == [1, 2]


# ---- cliente HTTP ---------------------------------------------------------
class Resp:
    def __init__(self, status, datos=None, headers=None):
        self.status_code, self._d, self.headers, self.text = status, datos, headers or {}, str(datos)

    def json(self):
        return self._d


class FakeSession:
    def __init__(self, respuestas):
        self.respuestas, self.tokens = list(respuestas), 0

    def post(self, *a, **k):
        self.tokens += 1
        return Resp(200, {"access_token": f"tok{self.tokens}"})

    def get(self, *a, **k):
        r = self.respuestas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def _cliente(respuestas):
    s = FakeSession(respuestas)
    return MercadoLibreClient(CFG, Credenciales("id", "sec"), session=s, sleep=lambda _: None), s


def test_reintenta_429_y_5xx():
    c, _ = _cliente([Resp(429, {}, {"Retry-After": "0"}), Resp(503, {}), Resp(200, {"ok": 1})])
    assert c.get("https://api.test/x") == {"ok": 1}


def test_renueva_token_ante_401():
    c, s = _cliente([Resp(401, {}), Resp(200, {"ok": 1})])
    assert c.get("https://api.test/x") == {"ok": 1}
    assert s.tokens == 2


def test_error_de_red_agota_reintentos():
    c, _ = _cliente([requests.ConnectionError("x")] * 3)
    with pytest.raises(ApiError):
        c.get("https://api.test/x")


def test_403_no_se_reintenta():
    c, s = _cliente([Resp(403, {"error": "forbidden"})])
    with pytest.raises(ApiError) as e:
        c.get("https://api.test/x")
    assert e.value.status == 403
