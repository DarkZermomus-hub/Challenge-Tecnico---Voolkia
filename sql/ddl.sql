-- Modelo de datos del ETL de Mercado Libre.
-- Cada corrida AGREGA filas (histórico); job_run es igual para todas las filas
-- de una misma corrida. Las vistas v_*_latest exponen solo la última corrida.

CREATE TABLE IF NOT EXISTS currencies (
    currency_id    VARCHAR(10)  NOT NULL,   -- ARS, USD, ...
    description    VARCHAR(100),
    symbol         VARCHAR(10),
    decimal_places SMALLINT,
    job_run        TIMESTAMP    NOT NULL,
    PRIMARY KEY (currency_id, job_run)
);

CREATE TABLE IF NOT EXISTS currency_conversions (
    from_currency_id VARCHAR(10)   NOT NULL,
    to_currency_id   VARCHAR(10)   NOT NULL,
    ratio            NUMERIC(20,8) NOT NULL,  -- 1 from = ratio to
    date_last_updated TIMESTAMP,
    job_run          TIMESTAMP     NOT NULL,
    PRIMARY KEY (from_currency_id, to_currency_id, job_run)
);

CREATE TABLE IF NOT EXISTS sellers (
    seller_id BIGINT       NOT NULL,
    nickname  VARCHAR(200),
    job_run   TIMESTAMP    NOT NULL,
    PRIMARY KEY (seller_id, job_run)
);

CREATE TABLE IF NOT EXISTS items (
    item_id            VARCHAR(20)   NOT NULL,   -- MLA123456789
    title              VARCHAR(500),
    seller_id          BIGINT        NOT NULL,
    category_id        VARCHAR(20),
    condition          VARCHAR(20),              -- 'new'
    price              NUMERIC(18,2),
    currency_id        VARCHAR(10),
    sold_quantity      INTEGER,
    available_quantity INTEGER,
    listing_type_id    VARCHAR(30),
    has_warranty       BOOLEAN       NOT NULL,   -- derivado de warranty / sale_terms
    warranty           VARCHAR(300),             -- texto original de la garantía
    shipping_mode      VARCHAR(30),              -- me2, me1, custom, not_specified
    logistic_type      VARCHAR(30),              -- fulfillment, xd_drop_off, cross_docking, ...
    free_shipping      BOOLEAN,
    store_pick_up      BOOLEAN,
    permalink          VARCHAR(500),
    date_created       TIMESTAMP,
    job_run            TIMESTAMP     NOT NULL,
    PRIMARY KEY (item_id, job_run)
);

CREATE INDEX IF NOT EXISTS ix_items_job_run_seller ON items (job_run, seller_id);

-- Última corrida de cada tabla.
CREATE OR REPLACE VIEW v_items_latest AS
    SELECT * FROM items WHERE job_run = (SELECT MAX(job_run) FROM items);

CREATE OR REPLACE VIEW v_conversions_latest AS
    SELECT * FROM currency_conversions
    WHERE job_run = (SELECT MAX(job_run) FROM currency_conversions);
