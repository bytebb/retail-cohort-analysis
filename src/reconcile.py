#!/usr/bin/env python3
"""Сверка Python- и SQL-реализаций RFM: грузит outputs/rfm_customers.csv (Python) и
считает те же R/F/M-скоры и сегменты в SQLite, затем сравнивает по каждому клиенту.
Печатает % совпадения и падает с ненулевым кодом, если сегменты расходятся.

Запуск (после analysis.py и load_sqlite.py):  .venv/bin/python src/reconcile.py
"""
import os
import sqlite3
import sys
import pandas as pd

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY_CSV = os.path.join(HERE, "outputs", "rfm_customers.csv")
DB = os.path.join(HERE, "data", "retail.db")

SQL = """
WITH base AS (
    SELECT CustomerID,
           CAST(julianday((SELECT MAX(InvoiceDate) FROM sales)) + 1 - julianday(MAX(InvoiceDate)) AS INT) AS recency,
           COUNT(DISTINCT Invoice) AS frequency,
           SUM(Revenue) AS monetary
    FROM sales GROUP BY CustomerID
),
scored AS (
    SELECT *,
           NTILE(5) OVER (ORDER BY recency DESC, CustomerID)  AS r,
           NTILE(5) OVER (ORDER BY frequency ASC, CustomerID) AS f,
           NTILE(5) OVER (ORDER BY monetary ASC, CustomerID)  AS m
    FROM base
)
SELECT CustomerID, r, f,
       CASE
           WHEN r >= 4 AND f >= 4 THEN 'Champions'
           WHEN r >= 3 AND f >= 3 THEN 'Loyal'
           WHEN r >= 4 AND f =  1 THEN 'New'
           WHEN r >= 4 AND f <= 2 THEN 'Potential'
           WHEN r <= 2 AND f >= 4 THEN 'Can''t Lose'
           WHEN r <= 2 AND f >= 3 THEN 'At Risk'
           WHEN r <= 2 AND f <= 2 THEN 'Hibernating'
           ELSE 'Others'
       END AS segment
FROM scored;
"""


def main():
    py = pd.read_csv(PY_CSV)[["CustomerID", "R", "F", "Segment"]]
    con = sqlite3.connect(DB)
    sql = pd.read_sql_query(SQL, con)
    con.close()

    m = py.merge(sql, on="CustomerID", suffixes=("_py", "_sql"), validate="one_to_one")
    n = len(m)
    r_agree = (m["R"] == m["r"]).mean()
    f_agree = (m["F"] == m["f"]).mean()
    seg_agree = (m["Segment"] == m["segment"]).mean()

    print(f"Клиентов сверено: {n:,}")
    print(f"  R-скор совпал:  {r_agree*100:6.2f}%")
    print(f"  F-скор совпал:  {f_agree*100:6.2f}%")
    print(f"  Сегмент совпал: {seg_agree*100:6.2f}%")

    if seg_agree < 1.0:
        diff = m[m["Segment"] != m["segment"]]
        print(f"\nРАСХОЖДЕНИЯ ({len(diff)}):")
        print(diff[["CustomerID", "R", "r", "F", "f", "Segment", "segment"]].head(20).to_string(index=False))
        sys.exit(1)
    print("\nOK: Python и SQL присваивают идентичные сегменты всем клиентам.")


if __name__ == "__main__":
    main()
