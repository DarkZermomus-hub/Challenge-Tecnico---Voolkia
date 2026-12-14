# ETL de publicaciones "Samsung Galaxy" en Mercado Libre Argentina

ETL en Python que consulta la API de Mercado Libre (sitio `MLA`), guarda las publicaciones **nuevas** de un
modelo Samsung Galaxy en PostgreSQL y responde cinco preguntas de negocio con SQL.

> **Estado:** extracción, transformación y carga implementadas y probadas offline (13 pruebas con la API simulada).
> La primera corrida contra la API real queda pendiente de la aprobación de la aplicación en Mercado Libre Developers.

## Arquitectura

```
Mercado Libre API ──► extract.py ──► transform.py ──► load.py ──► PostgreSQL ──► queries.sql
 (OAuth + /search       paginado 50     filas planas     1 transacción   (histórico por    (una por
  /items /currencies)   reintentos      + JOB_RUN                         JOB_RUN)         pregunta)
```

| Módulo | Responsabilidad |
|---|---|
| `config/config.yaml` | URL, endpoints, tamaño de página, búsqueda, tope de registros |
| `src/ml_etl/config.py` | Lee el YAML y las variables de entorno (`.env`) |
| `src/ml_etl/api.py` | OAuth `client_credentials`, reintentos con backoff exponencial, renovación de token |
| `src/ml_etl/extract.py` | `/currencies`, `/currency_conversions`, `/sites/MLA/search` (50 por página), `/items?ids=` |
| `src/ml_etl/transform.py` | JSON → filas; deriva `has_warranty` |
| `src/ml_etl/load.py` | Inserta todo en una transacción (todo o nada) |
| `src/ml_etl/main.py` | Orquesta y asigna un único `JOB_RUN` a toda la corrida |

## Cómo ejecutarlo

Requisitos: Python 3.11+ y PostgreSQL (con Docker o instalado localmente).

```bash
python -m venv .venv
.venv\Scripts\activate            # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env              # completar ML_CLIENT_ID, ML_CLIENT_SECRET y DB_*
docker compose up -d              # opcional: PostgreSQL 16 con el DDL ya aplicado

set PYTHONPATH=src                # Linux/macOS: export PYTHONPATH=src
python -m ml_etl.main --init-db   # crea tablas (si faltan), extrae, transforma y carga
python -m ml_etl.main --dry-run   # solo extrae y transforma, sin base de datos
pytest                            # pruebas offline
```

Las credenciales viven solo en variables de entorno (`.env` está en `.gitignore`).
Para cambiar el modelo (`query`), el tope (`max_records`) o la paginación (`page_size`) se edita `config/config.yaml`.

## Modelo de datos

DDL completo en [`sql/ddl.sql`](sql/ddl.sql). **Todas** las tablas llevan `job_run TIMESTAMP`, con el mismo valor
para todas las filas de una corrida. Cada corrida agrega filas (histórico); las vistas `v_items_latest` y
`v_conversions_latest` exponen solo la última.

| Tabla | Campos (tipo) |
|---|---|
| `currencies` | `currency_id` VARCHAR(10), `description` VARCHAR(100), `symbol` VARCHAR(10), `decimal_places` SMALLINT, `job_run` TIMESTAMP |
| `currency_conversions` | `from_currency_id` VARCHAR(10), `to_currency_id` VARCHAR(10), `ratio` NUMERIC(20,8), `date_last_updated` TIMESTAMP, `job_run` TIMESTAMP |
| `sellers` | `seller_id` BIGINT, `nickname` VARCHAR(200), `job_run` TIMESTAMP |
| `items` | `item_id` VARCHAR(20), `title` VARCHAR(500), `seller_id` BIGINT, `category_id` VARCHAR(20), `condition` VARCHAR(20), `price` NUMERIC(18,2), `currency_id` VARCHAR(10), `sold_quantity` INTEGER, `available_quantity` INTEGER, `listing_type_id` VARCHAR(30), `has_warranty` BOOLEAN, `warranty` VARCHAR(300), `shipping_mode` VARCHAR(30), `logistic_type` VARCHAR(30), `free_shipping` BOOLEAN, `store_pick_up` BOOLEAN, `permalink` VARCHAR(500), `date_created` TIMESTAMP, `job_run` TIMESTAMP |

Claves primarias: `(currency_id, job_run)`, `(from_currency_id, to_currency_id, job_run)`, `(seller_id, job_run)`, `(item_id, job_run)`.

## Respuestas a las preguntas (queries)

Las mismas queries están en [`sql/queries.sql`](sql/queries.sql). Todas usan la última corrida.

**1. ¿Algún vendedor con múltiples publicaciones? ¿Con cuántas?**
```sql
SELECT seller_id, COUNT(*) AS publicaciones
FROM v_items_latest
GROUP BY seller_id
HAVING COUNT(*) > 1
ORDER BY publicaciones DESC;
```

**2. Promedio de ventas por seller** (unidades vendidas por seller, promediadas entre sellers)
```sql
SELECT ROUND(AVG(ventas_seller), 2) AS promedio_ventas_por_seller
FROM (
    SELECT seller_id, SUM(COALESCE(sold_quantity, 0)) AS ventas_seller
    FROM v_items_latest
    GROUP BY seller_id
) t;
```

**3. Precio promedio en dólares**
```sql
SELECT ROUND(AVG(
           CASE WHEN i.currency_id = 'USD' THEN i.price
                ELSE i.price * c.ratio END), 2) AS precio_promedio_usd
FROM v_items_latest i
LEFT JOIN v_conversions_latest c
       ON c.from_currency_id = i.currency_id AND c.to_currency_id = 'USD'
WHERE i.currency_id = 'USD' OR c.ratio IS NOT NULL;
```

**4. Porcentaje de artículos con garantía**
```sql
SELECT ROUND(100.0 * COUNT(*) FILTER (WHERE has_warranty) / NULLIF(COUNT(*), 0), 2)
       AS pct_con_garantia
FROM v_items_latest;
```

**5. Métodos de shipping que ofrecen**
```sql
SELECT shipping_mode, logistic_type, free_shipping, store_pick_up, COUNT(*) AS publicaciones
FROM v_items_latest
GROUP BY shipping_mode, logistic_type, free_shipping, store_pick_up
ORDER BY publicaciones DESC;
```

## Decisiones de diseño

- **Búsqueda + multiget.** `/search` aporta ids y vendedor; el detalle (garantía, shipping, ventas) viene de
  `/items?ids=` en lotes de 20, que es el máximo de la API. Así se evita una llamada por publicación.
- **Paginado de 50** (`page_size`) con tope configurable (`max_records`). La API no pagina más allá del offset 1000.
- **Solo nuevos:** filtro `condition=new` en la búsqueda.
- **Histórico con `JOB_RUN`.** Se inserta en lugar de pisar, así se puede comparar entre corridas. `ON CONFLICT DO NOTHING`
  hace seguro reintentar una corrida ya cargada. Una corrida es una única transacción: si falla, no queda nada a medias.
- **Garantía.** `has_warranty` es verdadero si `warranty` o el término de venta `WARRANTY_TYPE` declaran algo distinto de
  "Sin garantía". Se guarda también el texto original.
- **Dólares.** Las tasas se piden a `/currency_conversions` solo para las monedas que aparecen en las publicaciones.
  Si falta una tasa, se registra el error y esas publicaciones quedan fuera del promedio, en lugar de abortar la corrida.
- **Errores.** Reintentos con backoff exponencial ante 429/5xx/red (respeta `Retry-After`), renovación de token ante 401,
  errores de configuración con mensaje claro, ítems individuales con error omitidos y registrados.

## Desafíos encontrados

- **Autenticación.** Probado sin token, solo `/currencies` es público; `/search`, `/items` y `/currency_conversions`
  exigen access token. El ETL usa OAuth `client_credentials` con una aplicación propia.
- **`sold_quantity`.** Mercado Libre puede entregarla agrupada en rangos para el público, así que el promedio de ventas
  por seller es una aproximación. La pregunta 2 depende de ese dato.

## Oportunidades de mejora

- Orquestar con Airflow/cron y alertar ante fallas.
- Guardar el JSON crudo en una capa *raw* antes de transformar.
- Paginar por categoría o rango de precio para superar el tope de 1000 resultados.
- Tablero en Looker Studio sobre las vistas `*_latest` y notebook de análisis.
- Validar el esquema de las respuestas (p. ej. con `pydantic`) y pruebas de integración contra una base real.
