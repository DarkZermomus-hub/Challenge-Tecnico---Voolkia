"""Carga de configuración: parámetros desde YAML, secretos desde variables de entorno."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import yaml
from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parents[2]
CONFIG_POR_DEFECTO = RAIZ / "config" / "config.yaml"


class ConfigError(RuntimeError):
    """Falta una variable de entorno o el YAML es inválido."""


def _requerida(nombre: str) -> str:
    valor = os.environ.get(nombre, "").strip()
    if not valor:
        raise ConfigError(f"Falta la variable de entorno {nombre} (ver .env.example)")
    return valor


@dataclass(frozen=True)
class Credenciales:
    client_id: str
    client_secret: str


@dataclass(frozen=True)
class ConexionDB:
    host: str
    port: int
    dbname: str
    user: str
    password: str

    def dsn(self) -> str:
        return (f"host={self.host} port={self.port} dbname={self.dbname} "
                f"user={self.user} password={self.password}")


@dataclass(frozen=True)
class Config:
    api: dict
    extraction: dict
    database: dict

    def url(self, endpoint: str) -> str:
        """URL completa de un endpoint definido en config.yaml."""
        ruta = self.api["endpoints"][endpoint].format(site_id=self.api["site_id"])
        return self.api["base_url"].rstrip("/") + ruta


def cargar_config(ruta: Path | str = CONFIG_POR_DEFECTO) -> Config:
    load_dotenv(RAIZ / ".env")
    try:
        datos = yaml.safe_load(Path(ruta).read_text(encoding="utf-8"))
        return Config(api=datos["api"], extraction=datos["extraction"],
                      database=datos.get("database", {}))
    except (OSError, KeyError, yaml.YAMLError) as exc:
        raise ConfigError(f"No se pudo leer la configuración {ruta}: {exc}") from exc


def cargar_credenciales() -> Credenciales:
    return Credenciales(_requerida("ML_CLIENT_ID"), _requerida("ML_CLIENT_SECRET"))


def cargar_conexion_db() -> ConexionDB:
    return ConexionDB(
        host=os.environ.get("DB_HOST", "localhost"),
        port=int(os.environ.get("DB_PORT", "5432")),
        dbname=_requerida("DB_NAME"),
        user=_requerida("DB_USER"),
        password=_requerida("DB_PASSWORD"),
    )
