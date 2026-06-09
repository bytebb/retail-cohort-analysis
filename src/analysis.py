#!/usr/bin/env python3
"""
E-commerce аналитика: очистка, EDA, когортный retention и RFM-сегментация.
Датасет: Online Retail II (UCI) — UK online retailer, 2009-2011.

Запуск:  .venv/bin/python src/analysis.py
Результаты: outputs/ (графики PNG + агрегаты CSV для дашборда), data/clean.csv (для SQL-части).
"""
import os
import matplotlib
matplotlib.use("Agg")  # без GUI
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(HERE, "data")
OUT = os.path.join(HERE, "outputs")
os.makedirs(OUT, exist_ok=True)
RAW = os.path.join(DATA, "online_retail_II.xlsx")
CLEAN_CSV = os.path.join(DATA, "clean.csv")


# ---------------------------------------------------------------------------
# 1. Загрузка и очистка
# ---------------------------------------------------------------------------
def load_and_clean():
    if os.path.exists(CLEAN_CSV):
        df = pd.read_csv(CLEAN_CSV, parse_dates=["InvoiceDate"])
        print(f"[clean] из кэша: {len(df):,} строк")
        return df

    print("[load] читаю xlsx (оба листа)…")
    sheets = pd.read_excel(RAW, sheet_name=None)  # dict листов
    df = pd.concat(sheets.values(), ignore_index=True)
    df = df.rename(columns={"Customer ID": "CustomerID"})
    n0 = len(df)

    df = df[df["CustomerID"].notna()]                                   # без клиента — не нужен
    df = df[~df["Invoice"].astype(str).str.startswith("C")]             # отмены заказов
    df = df[(df["Quantity"] > 0) & (df["Price"] > 0)]                   # возвраты/ошибки
    df = df.dropna(subset=["InvoiceDate"]).drop_duplicates()
    df["CustomerID"] = df["CustomerID"].astype(int)
    df["Revenue"] = df["Quantity"] * df["Price"]

    print(f"[clean] {n0:,} -> {len(df):,} строк "
          f"({len(df)/n0:.0%}); клиентов: {df['CustomerID'].nunique():,}; "
          f"период: {df['InvoiceDate'].min().date()}…{df['InvoiceDate'].max().date()}")
    df.to_csv(CLEAN_CSV, index=False)
    return df


# ---------------------------------------------------------------------------
# 2. EDA — выручка по месяцам, топ-товары, страны
# ---------------------------------------------------------------------------
def eda(df):
    monthly = (df.set_index("InvoiceDate")
                 .groupby(pd.Grouper(freq="ME"))["Revenue"].sum().reset_index())
    monthly["InvoiceDate"] = monthly["InvoiceDate"].dt.to_period("M").astype(str)
    monthly.to_csv(f"{OUT}/monthly_revenue.csv", index=False)

    plt.figure(figsize=(11, 4))
    plt.plot(monthly["InvoiceDate"], monthly["Revenue"] / 1e6, marker="o")
    plt.title("Выручка по месяцам (млн £)"); plt.xticks(rotation=45, ha="right")
    plt.tight_layout(); plt.savefig(f"{OUT}/monthly_revenue.png", dpi=150); plt.close()

    top_prod = (df.groupby("Description")["Revenue"].sum()
                  .sort_values(ascending=False).head(10).reset_index())
    top_prod.to_csv(f"{OUT}/top_products.csv", index=False)

    country = (df[df["Country"] != "United Kingdom"]
               .groupby("Country")["Revenue"].sum()
               .sort_values(ascending=False).head(10).reset_index())
    country.to_csv(f"{OUT}/country_summary.csv", index=False)
    return monthly


# ---------------------------------------------------------------------------
# 3. Когортный retention-анализ
# ---------------------------------------------------------------------------
def cohort_analysis(df):
    d = df.copy()
    d["order_month"] = d["InvoiceDate"].dt.to_period("M")
    d["cohort_month"] = (d.groupby("CustomerID")["InvoiceDate"]
                           .transform("min").dt.to_period("M"))
    d["cohort_index"] = ((d["order_month"].dt.year - d["cohort_month"].dt.year) * 12
                         + (d["order_month"].dt.month - d["cohort_month"].dt.month))

    grp = (d.groupby(["cohort_month", "cohort_index"])["CustomerID"]
             .nunique().reset_index())
    pivot = grp.pivot(index="cohort_month", columns="cohort_index", values="CustomerID")
    retention = pivot.divide(pivot[0], axis=0)

    # экспорт (long-формат для дашборда)
    long = retention.reset_index().melt(id_vars="cohort_month",
                                        var_name="month_index", value_name="retention")
    long["cohort_month"] = long["cohort_month"].astype(str)
    long = long.dropna(subset=["retention"])
    long.to_csv(f"{OUT}/cohort_retention.csv", index=False)

    # heatmap
    plt.figure(figsize=(12, 8))
    data = retention.values.astype(float)
    plt.imshow(data, aspect="auto", cmap="YlGnBu", vmin=0, vmax=0.5)
    plt.colorbar(label="Retention")
    plt.yticks(range(len(retention.index)), [str(p) for p in retention.index])
    plt.xticks(range(retention.shape[1]), retention.columns)
    plt.xlabel("Месяцев с первой покупки"); plt.ylabel("Когорта (месяц первой покупки)")
    plt.title("Когортный retention")
    for i in range(data.shape[0]):
        for j in range(data.shape[1]):
            if not np.isnan(data[i, j]):
                plt.text(j, i, f"{data[i, j]*100:.0f}", ha="center", va="center", fontsize=6)
    plt.tight_layout(); plt.savefig(f"{OUT}/cohort_retention.png", dpi=150); plt.close()

    m1 = retention[1].mean()
    return retention, m1


# ---------------------------------------------------------------------------
# 4. RFM-сегментация
# ---------------------------------------------------------------------------
SEGMENT_MAP = [
    ("Champions",        lambda r, f: r >= 4 and f >= 4),
    ("Loyal",            lambda r, f: r >= 3 and f >= 3),
    ("Potential",        lambda r, f: r >= 4 and f <= 2),
    ("New",              lambda r, f: r >= 4 and f == 1),
    ("At Risk",          lambda r, f: r <= 2 and f >= 3),
    ("Can't Lose",       lambda r, f: r <= 2 and f >= 4),
    ("Hibernating",      lambda r, f: r <= 2 and f <= 2),
]


def assign_segment(r, f):
    for name, rule in SEGMENT_MAP:
        if rule(r, f):
            return name
    return "Others"


def rfm_analysis(df):
    snapshot = df["InvoiceDate"].max() + pd.Timedelta(days=1)
    rfm = df.groupby("CustomerID").agg(
        Recency=("InvoiceDate", lambda x: (snapshot - x.max()).days),
        Frequency=("Invoice", "nunique"),
        Monetary=("Revenue", "sum"),
    ).reset_index()

    # скоры 1..5 (R: меньше recency = лучше; rank перед qcut, чтобы избежать дублей границ)
    rfm["R"] = pd.qcut(rfm["Recency"], 5, labels=[5, 4, 3, 2, 1]).astype(int)
    rfm["F"] = pd.qcut(rfm["Frequency"].rank(method="first"), 5, labels=[1, 2, 3, 4, 5]).astype(int)
    rfm["M"] = pd.qcut(rfm["Monetary"].rank(method="first"), 5, labels=[1, 2, 3, 4, 5]).astype(int)
    rfm["Segment"] = rfm.apply(lambda x: assign_segment(x["R"], x["F"]), axis=1)
    rfm.to_csv(f"{OUT}/rfm_customers.csv", index=False)

    summary = (rfm.groupby("Segment")
                  .agg(customers=("CustomerID", "count"),
                       avg_recency=("Recency", "mean"),
                       avg_frequency=("Frequency", "mean"),
                       avg_monetary=("Monetary", "mean"),
                       total_revenue=("Monetary", "sum"))
                  .sort_values("total_revenue", ascending=False).round(1).reset_index())
    summary.to_csv(f"{OUT}/rfm_segment_summary.csv", index=False)

    plt.figure(figsize=(10, 5))
    s = summary.sort_values("customers")
    plt.barh(s["Segment"], s["customers"], color="#14708a")
    plt.title("Клиенты по RFM-сегментам"); plt.xlabel("Клиентов")
    plt.tight_layout(); plt.savefig(f"{OUT}/rfm_segments.png", dpi=150); plt.close()
    return summary


# ---------------------------------------------------------------------------
def main():
    df = load_and_clean()
    monthly = eda(df)
    retention, m1 = cohort_analysis(df)
    summary = rfm_analysis(df)

    print("\n=== КЛЮЧЕВЫЕ ВЫВОДЫ ===")
    print(f"• Выручка всего: £{df['Revenue'].sum()/1e6:.1f} млн, клиентов: {df['CustomerID'].nunique():,}")
    print(f"• Средний retention 1-го месяца: {m1*100:.1f}%")
    rep = df.groupby('CustomerID')['Invoice'].nunique()
    print(f"• Доля повторных покупателей (>1 заказа): {(rep>1).mean()*100:.1f}%")
    top_seg = summary.iloc[0]
    print(f"• Топ-сегмент по выручке: {top_seg['Segment']} "
          f"({int(top_seg['customers'])} клиентов, £{top_seg['total_revenue']/1e6:.2f} млн)")
    print(f"\nГрафики и CSV сохранены в outputs/. Чистые данные: data/clean.csv")


if __name__ == "__main__":
    main()
