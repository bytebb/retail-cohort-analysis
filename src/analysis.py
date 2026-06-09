#!/usr/bin/env python3
"""
E-commerce аналитика: очистка, EDA, когортная активность и RFM-сегментация.
Датасет: Online Retail II (UCI) — UK online retailer, 2009–2011.

Запуск:  .venv/bin/python src/analysis.py
Результаты: outputs/ (графики PNG + агрегаты CSV для дашборда), data/clean.csv (для SQL-части).

RFM-скоры считаются методом, эквивалентным SQL NTILE(5) (см. ntile()), чтобы Python- и
SQL-реализации давали идентичные сегменты. Сверка: src/reconcile.py.
"""
import os
import sys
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
DATASET_URL = "https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip"

# Нетоварные StockCode (доставка, ручные корректировки, тесты, банк. сборы) — не merchandise.
# Исключаем, чтобы EDA «топ-товаров» и Monetary отражали реальные продажи. SP1002 — настоящий товар.
NON_PRODUCT_CODES = {
    "M", "POST", "DOT", "C2", "D", "PADS",
    "ADJUST", "ADJUST2", "BANK CHARGES", "TEST001", "TEST002",
}


# ---------------------------------------------------------------------------
# 1. Загрузка и очистка
# ---------------------------------------------------------------------------
def load_and_clean():
    os.makedirs(DATA, exist_ok=True)
    if os.path.exists(CLEAN_CSV):
        df = pd.read_csv(CLEAN_CSV, parse_dates=["InvoiceDate"])
        print(f"[clean] из кэша: {len(df):,} строк")
        return df

    if not os.path.exists(RAW):
        sys.exit(
            f"Не найден датасет: {RAW}\n"
            f"Скачайте Online Retail II (UCI) и положите xlsx в data/:\n  {DATASET_URL}"
        )

    print("[load] читаю xlsx (оба листа)…")
    sheets = pd.read_excel(RAW, sheet_name=None)  # dict листов
    df = pd.concat(sheets.values(), ignore_index=True)
    df = df.rename(columns={"Customer ID": "CustomerID"})
    n0 = len(df)

    df = df[df["CustomerID"].notna()]                                   # без клиента — не нужен
    df = df[~df["Invoice"].astype(str).str.startswith("C")]             # отмены/возвраты
    df = df[(df["Quantity"] > 0) & (df["Price"] > 0)]                   # ошибки/бесплатные позиции
    df = df[~df["StockCode"].astype(str).str.upper().isin(NON_PRODUCT_CODES)]  # сервис/корректировки
    df = df.dropna(subset=["InvoiceDate"])
    # ВАЖНО: не делаем full-row drop_duplicates — в данных нет line-item ID, и повторные
    # строки одной позиции в инвойсе (частый случай в этом экспорте) — легитимные сканы,
    # а не дубли. Полнострочный дедуп удалил бы ~26k реальных строк (£0.37 млн).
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

    # последний месяц неполный (данные обрываются 2011-12-09) — помечаем, чтобы провал не читался как тренд
    last_full = len(monthly) - 1
    plt.figure(figsize=(11, 4))
    plt.plot(monthly["InvoiceDate"][:last_full + 1], monthly["Revenue"][:last_full + 1] / 1e6,
             marker="o", color="#14708a")
    plt.plot(monthly["InvoiceDate"].iloc[last_full], monthly["Revenue"].iloc[last_full] / 1e6,
             marker="o", color="#c0392b")
    plt.annotate("неполный\n(до 09.12.2011)",
                 xy=(last_full, monthly["Revenue"].iloc[last_full] / 1e6),
                 xytext=(last_full - 3.2, monthly["Revenue"].iloc[last_full] / 1e6 + 0.25),
                 fontsize=8, color="#c0392b",
                 arrowprops=dict(arrowstyle="->", color="#c0392b"))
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
# 3. Когортный анализ — повторная активность по месяцам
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
    # доля клиентов когорты, активных в месяц N (повторная активность, не «классический» retention)
    activity = pivot.divide(pivot[0], axis=0)

    # экспорт (long-формат для дашборда)
    long = activity.reset_index().melt(id_vars="cohort_month",
                                       var_name="month_index", value_name="active_rate")
    long["cohort_month"] = long["cohort_month"].astype(str)
    long = long.dropna(subset=["active_rate"])
    long.to_csv(f"{OUT}/cohort_retention.csv", index=False)

    # heatmap
    plt.figure(figsize=(12, 8))
    data = activity.values.astype(float)
    plt.imshow(data, aspect="auto", cmap="YlGnBu", vmin=0, vmax=0.5)
    plt.colorbar(label="Доля активных")
    plt.yticks(range(len(activity.index)), [str(p) for p in activity.index])
    plt.xticks(range(activity.shape[1]), activity.columns)
    plt.xlabel("Месяцев с первой покупки"); plt.ylabel("Когорта (месяц первой покупки)")
    plt.title("Повторная активность по когортам (%)\n(поздние когорты право-цензурированы — короткое окно наблюдения)")
    for i in range(data.shape[0]):
        for j in range(data.shape[1]):
            if not np.isnan(data[i, j]):
                plt.text(j, i, f"{data[i, j]*100:.0f}", ha="center", va="center", fontsize=6)
    plt.tight_layout(); plt.savefig(f"{OUT}/cohort_retention.png", dpi=150); plt.close()

    m1 = activity[1].mean()
    return activity, m1


# ---------------------------------------------------------------------------
# 4. RFM-сегментация
# ---------------------------------------------------------------------------
# Порядок важен: специфичные правила раньше общих (first-match-wins). Все 7 сегментов достижимы.
# Идентичный порядок продублирован в sql/cohort_rfm.sql (CASE), чтобы реализации совпадали.
SEGMENT_MAP = [
    ("Champions",   lambda r, f: r >= 4 and f >= 4),
    ("Loyal",       lambda r, f: r >= 3 and f >= 3),
    ("New",         lambda r, f: r >= 4 and f == 1),
    ("Potential",   lambda r, f: r >= 4 and f <= 2),
    ("Can't Lose",  lambda r, f: r <= 2 and f >= 4),
    ("At Risk",     lambda r, f: r <= 2 and f >= 3),
    ("Hibernating", lambda r, f: r <= 2 and f <= 2),
]


def assign_segment(r, f):
    for name, rule in SEGMENT_MAP:
        if rule(r, f):
            return name
    return "Others"


def ntile(frame, by, ascending, n=5):
    """Воспроизводит SQL NTILE(n): сортируем по (by, CustomerID), делим на n групп
    равного размера (первые `остаток` групп на 1 крупнее — как в SQLite), нумеруем 1..n.
    Детерминированный tie-break по CustomerID => идентично оконной функции в SQL."""
    order = frame.sort_values([by, "CustomerID"], ascending=[ascending, True],
                              kind="mergesort").index
    N = len(order)
    base, rem = divmod(N, n)
    scores = np.empty(N, dtype=int)
    pos = 0
    for g in range(n):
        size = base + (1 if g < rem else 0)
        scores[pos:pos + size] = g + 1
        pos += size
    return pd.Series(scores, index=order)


def rfm_analysis(df):
    snapshot = df["InvoiceDate"].max() + pd.Timedelta(days=1)
    rfm = df.groupby("CustomerID").agg(
        Recency=("InvoiceDate", lambda x: (snapshot - x.max()).days),
        Frequency=("Invoice", "nunique"),
        Monetary=("Revenue", "sum"),
    ).reset_index()

    # скоры 1..5 (NTILE-эквивалент). R: меньше recency (свежее) -> выше балл.
    rfm["R"] = ntile(rfm, "Recency", ascending=False)   # высокая recency -> группа 1 (хуже)
    rfm["F"] = ntile(rfm, "Frequency", ascending=True)  # низкая частота -> 1
    rfm["M"] = ntile(rfm, "Monetary", ascending=True)   # M — value-tier (в сегментацию не входит)
    # сегмент определяется по R и F (классическая RF-матрица); M отчитывается как уровень ценности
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
    return summary, rfm


# ---------------------------------------------------------------------------
def main():
    df = load_and_clean()
    monthly = eda(df)
    activity, m1 = cohort_analysis(df)
    summary, rfm = rfm_analysis(df)

    total_rev = df["Revenue"].sum()
    n_cust = df["CustomerID"].nunique()
    rep = df.groupby("CustomerID")["Invoice"].nunique()
    print("\n=== КЛЮЧЕВЫЕ ВЫВОДЫ ===")
    print(f"• Выручка всего: £{total_rev/1e6:.2f} млн, клиентов: {n_cust:,}")
    print(f"• Средняя повторная активность 1-го месяца: {m1*100:.1f}%")
    print(f"• Доля повторных покупателей (>1 заказа): {(rep>1).mean()*100:.1f}%")
    print("\n  Сегменты (customers / доля клиентов / выручка / доля выручки):")
    for _, row in summary.iterrows():
        print(f"   {row['Segment']:<12} {int(row['customers']):>5} "
              f"({row['customers']/n_cust*100:>4.1f}%)  "
              f"£{row['total_revenue']/1e6:>6.2f}M ({row['total_revenue']/total_rev*100:>4.1f}%)  "
              f"avg_rec {row['avg_recency']:>5.0f}d  avg_freq {row['avg_frequency']:.1f}")
    print(f"\nГрафики и CSV сохранены в outputs/. Чистые данные: data/clean.csv")


if __name__ == "__main__":
    main()
