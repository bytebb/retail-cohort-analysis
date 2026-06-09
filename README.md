# E-commerce: когортный анализ, retention и RFM-сегментация

Анализ онлайн-ритейлера на данных **Online Retail II** (UCI, UK, 2009–2011, ~1 млн транзакций):
кто приносит выручку, как удерживаются клиенты и какие сегменты требуют действий. Анализ выполнен
**и на Python, и на SQL** (результаты сверены — совпадают).

## Бизнес-вопрос
Куда направить маркетинг, чтобы вырастить выручку: на привлечение или на удержание? Какие сегменты
клиентов самые ценные и какие «утекают»?

## Данные
Online Retail II: `Invoice, StockCode, Description, Quantity, InvoiceDate, Price, Customer ID, Country`.
После очистки (удалены отмены заказов, возвраты, строки без клиента, дубли): **1 067 371 → 779 425 строк**,
**5 878 клиентов**, период 2009-12 … 2011-12.

## Ключевые выводы
- **Выручка £17.4 млн; правило Парето подтверждается:** сегмент **Champions** — это **25% клиентов (1 485), но 69% выручки (£12.1 млн)**.
- **Удержание есть:** **72% клиентов** делают больше одного заказа; ранняя когорта (2009-12) держится на уровне **35–50%** даже через год.
- **Зона риска — £1.7 млн:** сегмент **At Risk** — 818 клиентов, которые раньше тратили в среднем **£2 082**, но не покупали уже **~370 дней**.

## Рекомендации
1. **Удерживать Champions** (VIP-программа, ранний доступ) — на них держится 69% выручки, их отток дороже всего.
2. **Реактивировать At Risk** — таргетированная win-back кампания на 818 клиентов (£1.7 млн потенциала).
3. **Не переинвестировать в привлечение** при retention 72% — выгоднее растить частоту повторных покупок.

## Что внутри (методы)
| Метод | Python | SQL |
|---|---|---|
| Очистка и EDA | pandas | — |
| Выручка: running total, MoM | — | `SUM() OVER`, `LAG() OVER` |
| Топ-товары | pandas | `RANK() OVER` |
| Когортный retention | pivot + heatmap | CTE + `FIRST_VALUE() OVER` |
| RFM-сегментация | `qcut` (квинтили) | `NTILE(5) OVER` + `CASE` |

## Визуализации
![Когортный retention](outputs/cohort_retention.png)
![RFM-сегменты](outputs/rfm_segments.png)
![Выручка по месяцам](outputs/monthly_revenue.png)

## Дашборд
Интерактивный дашборд в **Yandex DataLens** (источники — агрегаты из `outputs/`): _ссылка/скриншот будут добавлены_.

## Как воспроизвести
```bash
uv venv --python 3.11 && uv pip install pandas numpy matplotlib seaborn openpyxl
# датасет: data/online_retail_II.xlsx (UCI Online Retail II)
.venv/bin/python src/analysis.py        # очистка, EDA, когорты, RFM -> outputs/
.venv/bin/python src/load_sqlite.py     # data/clean.csv -> SQLite
sqlite3 data/retail.db < sql/cohort_rfm.sql   # те же метрики на SQL
```

## Структура
```
src/analysis.py      — очистка, EDA, когортный retention, RFM (Python/pandas)
src/load_sqlite.py   — загрузка чистых данных в SQLite
sql/cohort_rfm.sql   — те же метрики на SQL (оконные функции + CTE)
outputs/             — графики (PNG) и агрегаты (CSV) для дашборда
```
