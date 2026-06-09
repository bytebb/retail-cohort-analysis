-- E-commerce аналитика на SQL (SQLite): оконные функции + CTE.
-- Данные: таблица sales (см. src/load_sqlite.py).
-- Запуск: sqlite3 data/retail.db < sql/cohort_rfm.sql
--
-- Скоры RFM считаются через NTILE(5) с детерминированным tie-break по CustomerID —
-- идентично NTILE-эквиваленту в src/analysis.py, поэтому сегменты совпадают
-- с Python до клиента (автосверка: src/reconcile.py).

.mode column
.headers on

-- 1) Выручка по месяцам: running total и прирост месяц-к-месяцу (window: SUM OVER, LAG)
.print '\n=== 1. Месячная выручка: running total + MoM (все 25 месяцев) ==='
WITH monthly AS (
    SELECT strftime('%Y-%m', InvoiceDate) AS ym,
           ROUND(SUM(Revenue), 0) AS revenue
    FROM sales
    GROUP BY ym
)
SELECT ym,
       revenue,
       SUM(revenue) OVER (ORDER BY ym)                              AS running_total,
       revenue - LAG(revenue) OVER (ORDER BY ym)                    AS mom_change
FROM monthly
ORDER BY ym;

-- 2) Топ-10 товаров по выручке (window: RANK)
.print '\n=== 2. Топ-10 товаров (RANK) ==='
SELECT Description, revenue, rnk FROM (
    SELECT Description,
           ROUND(SUM(Revenue), 0) AS revenue,
           RANK() OVER (ORDER BY SUM(Revenue) DESC) AS rnk
    FROM sales
    GROUP BY Description
)
WHERE rnk <= 10;

-- 3) Когорты: доля активных клиентов по месяцам, все когорты (CTE + дата-арифметика + FIRST_VALUE)
--    Это long-форма той же матрицы, что и Python-heatmap (outputs/cohort_retention.png).
.print '\n=== 3. Повторная активность по когортам, month_index 0..12 (все когорты) ==='
WITH first_purchase AS (
    SELECT CustomerID, MIN(strftime('%Y-%m', InvoiceDate)) AS cohort_month
    FROM sales GROUP BY CustomerID
),
activity AS (
    SELECT DISTINCT s.CustomerID, fp.cohort_month,
           strftime('%Y-%m', s.InvoiceDate) AS active_month
    FROM sales s
    JOIN first_purchase fp ON s.CustomerID = fp.CustomerID
),
indexed AS (
    SELECT cohort_month,
           (CAST(substr(active_month, 1, 4) AS INT) * 12 + CAST(substr(active_month, 6, 2) AS INT))
         - (CAST(substr(cohort_month, 1, 4) AS INT) * 12 + CAST(substr(cohort_month, 6, 2) AS INT)) AS month_index,
           CustomerID
    FROM activity
),
cohort AS (
    SELECT cohort_month, month_index, COUNT(DISTINCT CustomerID) AS customers
    FROM indexed GROUP BY cohort_month, month_index
)
SELECT cohort_month,
       month_index,
       customers,
       -- доля активных = клиенты в N-м месяце / размер когорты (window: FIRST_VALUE)
       ROUND(100.0 * customers /
             FIRST_VALUE(customers) OVER (PARTITION BY cohort_month ORDER BY month_index), 1) AS active_pct
FROM cohort
WHERE month_index <= 12
ORDER BY cohort_month, month_index;

-- 4) RFM-сегментация (window: NTILE для скоров R/F/M + CASE)
.print '\n=== 4. RFM-сегменты ==='
WITH base AS (
    SELECT CustomerID,
           -- snapshot = max(date)+1 день, как в Python; CAST усекает до целых дней
           CAST(julianday((SELECT MAX(InvoiceDate) FROM sales)) + 1 - julianday(MAX(InvoiceDate)) AS INT) AS recency,
           COUNT(DISTINCT Invoice) AS frequency,
           SUM(Revenue) AS monetary
    FROM sales GROUP BY CustomerID
),
scored AS (
    SELECT *,
           -- детерминированный tie-break по CustomerID => идентично NTILE-эквиваленту в Python
           NTILE(5) OVER (ORDER BY recency DESC, CustomerID)   AS r,   -- свежее -> выше балл
           NTILE(5) OVER (ORDER BY frequency ASC, CustomerID)  AS f,
           NTILE(5) OVER (ORDER BY monetary ASC, CustomerID)   AS m
    FROM base
),
segmented AS (
    SELECT *,
           CASE   -- тот же порядок правил, что и SEGMENT_MAP в src/analysis.py
               WHEN r >= 4 AND f >= 4 THEN 'Champions'
               WHEN r >= 3 AND f >= 3 THEN 'Loyal'
               WHEN r >= 4 AND f =  1 THEN 'New'
               WHEN r >= 4 AND f <= 2 THEN 'Potential'
               WHEN r <= 2 AND f >= 4 THEN 'Can''t Lose'
               WHEN r <= 2 AND f >= 3 THEN 'At Risk'
               WHEN r <= 2 AND f <= 2 THEN 'Hibernating'
               ELSE 'Others'
           END AS segment
    FROM scored
)
SELECT segment,
       COUNT(*)                  AS customers,
       ROUND(AVG(recency), 1)    AS avg_recency,
       ROUND(AVG(monetary), 1)   AS avg_monetary,
       ROUND(SUM(monetary), 0)   AS total_revenue
FROM segmented
GROUP BY segment
ORDER BY total_revenue DESC;
