"""Cliente HTTP de Mercado Libre: OAuth client_credentials, reintentos y backoff."""
from __future__ import annotations

import logging
import time

import requests

from .config import Config, Credenciales

log = logging.getLogger(__name__)

# Códigos que vale la pena reintentar.
_REINTENTABLES = {429, 500, 502, 503, 504}


class ApiError(RuntimeError):
    """Respuesta no recuperable de la API."""

    def __init__(self, status: int, url: str, detalle: str):
        super().__init__(f"HTTP {status} en {url}: {detalle[:300]}")
        self.status = status


class MercadoLibreClient:
    def __init__(self, config: Config, credenciales: Credenciales,
                 session: requests.Session | None = None, sleep=time.sleep):
        self._cfg = config
        self._cred = credenciales
        self._session = session or requests.Session()
        self._sleep = sleep
        self._token: str | None = None

    # ---- autenticación -------------------------------------------------
    def _obtener_token(self) -> str:
        resp = self._session.post(
            self._cfg.url("token"),
            data={
                "grant_type": "client_credentials",
                "client_id": self._cred.client_id,
                "client_secret": self._cred.client_secret,
            },
            headers={"accept": "application/json"},
            timeout=self._cfg.api["timeout_seconds"],
        )
        if resp.status_code != 200:
            raise ApiError(resp.status_code, self._cfg.url("token"), resp.text)
        self._token = resp.json()["access_token"]
        log.info("Token de acceso obtenido")
        return self._token

    # ---- pedidos -------------------------------------------------------
    def get(self, url: str, params: dict | None = None):
        """GET con token, reintentos exponenciales y renovación de token ante 401."""
        if self._token is None:
            self._obtener_token()
        renovado = False
        intentos = self._cfg.api["max_retries"]
        espera = self._cfg.api["backoff_seconds"]

        for intento in range(intentos + 1):
            try:
                resp = self._session.get(
                    url, params=params,
                    headers={"Authorization": f"Bearer {self._token}"},
                    timeout=self._cfg.api["timeout_seconds"],
                )
            except (requests.ConnectionError, requests.Timeout) as exc:
                if intento == intentos:
                    raise ApiError(0, url, f"error de red: {exc}") from exc
                log.warning("Error de red (%s); reintento %d/%d", exc, intento + 1, intentos)
                self._sleep(espera * 2 ** intento)
                continue

            if resp.status_code == 200:
                return resp.json()
            if resp.status_code == 401 and not renovado:
                log.info("Token vencido; renovando")
                self._obtener_token()
                renovado = True
                continue
            if resp.status_code in _REINTENTABLES and intento < intentos:
                pausa = float(resp.headers.get("Retry-After", espera * 2 ** intento))
                log.warning("HTTP %d en %s; reintento en %.1fs", resp.status_code, url, pausa)
                self._sleep(pausa)
                continue
            raise ApiError(resp.status_code, url, resp.text)
        raise ApiError(0, url, "reintentos agotados")  # pragma: no cover
