#!/usr/bin/env python3
"""Загружает очищенные данные (data/clean.csv) в SQLite (data/retail.db, таблица sales)
для SQL-части анализа. Запуск: .venv/bin/python src/load_sqlite.py"""
import os
import sqlite3
import pandas as pd

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLEAN = os.path.join(HERE, "data", "clean.csv")
DB = os.path.join(HERE, "data", "retail.db")

df = pd.read_csv(CLEAN, parse_dates=["InvoiceDate"])
df["InvoiceDate"] = df["InvoiceDate"].dt.strftime("%Y-%m-%d %H:%M:%S")

con = sqlite3.connect(DB)
df.to_sql("sales", con, if_exists="replace", index=False)
con.execute("CREATE INDEX IF NOT EXISTS idx_cust ON sales(CustomerID)")
con.commit()
n = con.execute("SELECT COUNT(*) FROM sales").fetchone()[0]
con.close()
print(f"Загружено {n:,} строк в {DB} (таблица sales)")
