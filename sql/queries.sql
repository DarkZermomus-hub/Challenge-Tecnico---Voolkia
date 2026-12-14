-- Una query por pregunta del desafío (PostgreSQL). Todas trabajan sobre la última corrida.

-- 1) ¿Hay algún vendedor con múltiples publicaciones? ¿Con cuántas?
SELECT seller_id, COUNT(*) AS publicaciones
FROM v_items_latest
GROUP BY seller_id
HAVING COUNT(*) > 1
ORDER BY publicaciones DESC;

-- 2) Promedio de ventas por seller (unidades vendidas por seller, promediadas entre sellers).
SELECT ROUND(AVG(ventas_seller), 2) AS promedio_ventas_por_seller
FROM (
    SELECT seller_id, SUM(COALESCE(sold_quantity, 0)) AS ventas_seller
    FROM v_items_latest
    GROUP BY seller_id
) t;

-- 3) Precio promedio en dólares (convierte cada moneda con el ratio de la corrida).
SELECT ROUND(AVG(
           CASE WHEN i.currency_id = 'USD' THEN i.price
                ELSE i.price * c.ratio END), 2) AS precio_promedio_usd
FROM v_items_latest i
LEFT JOIN v_conversions_latest c
       ON c.from_currency_id = i.currency_id AND c.to_currency_id = 'USD'
WHERE i.currency_id = 'USD' OR c.ratio IS NOT NULL;

-- 4) Porcentaje de artículos con garantía.
SELECT ROUND(100.0 * COUNT(*) FILTER (WHERE has_warranty) / NULLIF(COUNT(*), 0), 2)
       AS pct_con_garantia
FROM v_items_latest;

-- 5) Métodos de shipping que ofrecen (modo, tipo logístico, envío gratis, retiro en tienda).
SELECT shipping_mode,
       logistic_type,
       free_shipping,
       store_pick_up,
       COUNT(*) AS publicaciones
FROM v_items_latest
GROUP BY shipping_mode, logistic_type, free_shipping, store_pick_up
ORDER BY publicaciones DESC;
