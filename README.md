# Zippto Night Owl — Unit Economics & Experiment Analysis

Analysis of Zippto's midnight-to-4 AM (`00:00–04:00 IST`) "Night Owl" grocery delivery launch across **4 cities** (8 weeks post-launch, from **28 September 2026, 00:00 IST**), evaluating whether late-night orders are margin-positive or cash-burning and measuring the impact of the randomized free-delivery experiment.

## Executive Summary

- **Unit Economics (M2):** Night orders are currently **margin-negative at −₹21.52/order** vs. **+₹97.17/order** for day orders (after rider cost, ₹7/order packaging, and ₹2,300/store-night fixed dark-store costs including zero-order store-nights). **Hyderabad** is the most negative at **−₹52.14/order**.
- **Demand & Retention (M3):** Night orders represent **16.89%** of post-launch volume across **316,981** cleaned delivered orders (16 weeks total), with an **85.72%** repeat rate (2+ night orders) and **80.31%** on-time SLA (vs. **66.58%** by day).
- **Experiment (M4):** Free delivery lifted night orders per assigned user from **0.6501** (control) to **0.7467** (**+14.85% lift**, Welch's _t_-test _p_ = `1.66e-10`).
- **Recommendation:** **Do not scale nationwide with blanket free delivery.** Restrict Night Owl to higher-density markets, remove/gate the delivery-fee waiver with a minimum order threshold (above the current ₹475.08 night AOV), and pause or optimize **Hyderabad** night operations.

## Deliverables

- **Analysis Pipeline:** `analyze.py` (M1 data cleaning, M2 unit economics, M3 12 business questions, M4 Welch's _t_-test experiment readout)
- **Live Dashboard:** `app.py` (Streamlit app with city, hour-band, week, experiment-group filters, drill-down, novelty chart, and bonus analytics)
- **Bonus Module:** `bonus.py` (day-order spillover test, 4-week night demand forecast, deterministic "Ask the Data" query router)
- **SQL / Notebook:** `queries.sql` / `analysis.ipynb`
- **Generated Outputs:** `outputs/cleaned_orders.csv`, `outputs/answer_table_12_qs.csv`, `outputs/summary_metrics.json`
- **Report & CFO Memo:** `REPORT_AND_CFO_MEMO.md` (export/paste to public Google Doc or PDF)

## Quickstart

1. Extract `1797833337810-zippto_night_owl_v1.1.zip` into `data/`.
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Run the analysis pipeline:
   ```bash
   python analyze.py
   ```
4. Launch the dashboard locally:
   ```bash
   streamlit run app.py
   ```

## Key Data Quality Fixes (M1)

| Issue                          | Rows / Impact                          | Fix Applied                                                                                                                                  |
| :----------------------------- | :------------------------------------- | :------------------------------------------------------------------------------------------------------------------------------------------- |
| Mixed UTC & IST timestamps     | **102,224** raw UTC rows               | Converted `Z`/`+00:00`/`UTC` strings to `Asia/Kolkata` before classifying the `00:00–04:00 IST` window                                       |
| Duplicate order rows           | **3,702** duplicates removed           | Deduplicated on `order_id` keeping first occurrence                                                                                          |
| City spelling variants         | `Gurgaon` → `Gurugram`                 | Standardized all city names before grouping (**Gurugram** Net GMV: ₹17,351,666.92)                                                           |
| Unmatched negative refund rows | **₹3,374,553.45** unmatched refund GMV | Separated negative GMV refund rows and flagged unmatched `order_id`s so refund drag is transparently documented rather than silently dropped |
| Test & non-delivered orders    | Filtered to delivered non-test         | Retained **316,981** delivered orders across all 16 weeks                                                                                    |

## 12 Business Questions — Summary Table (M3)

| #   | Question                                           | Answer                                                                                                                   |
| :-- | :------------------------------------------------- | :----------------------------------------------------------------------------------------------------------------------- |
| 1   | Delivered orders after cleaning (all 16 weeks)     | **316,981**                                                                                                              |
| 2   | Net GMV by city since launch (ranked)              | Bengaluru: ₹32,768,928.70 · Mumbai: ₹29,750,190.00 · Gurugram: ₹17,351,666.92 · Hyderabad: ₹17,133,019.82                |
| 3   | Night order share since launch (%)                 | **16.89%**                                                                                                               |
| 4   | AOV (GMV) — Night vs. Day                          | Night: **₹475.08** · Day: **₹575.30**                                                                                    |
| 5   | On-time % — Night vs. Day                          | Night: **80.31%** · Day: **66.58%**                                                                                      |
| 6   | Contribution margin/order — Night vs. Day          | Night: **−₹21.52** · Day: **+₹97.17**                                                                                    |
| 7   | Most negative contribution margin/night order city | **Hyderabad (−₹52.14/order)**                                                                                            |
| 8   | Night repeat rate (2+ night orders since launch)   | **85.72%**                                                                                                               |
| 9   | Refund rate % — Night vs. Day                      | Night: **0.00%** · Day: **0.00%** _(matched `order_id` basis; **₹3,374,553.45** unmatched refund GMV logged separately)_ |
| 10  | Duplicate order rows removed                       | **3,702**                                                                                                                |
| 11  | Raw rows with UTC timestamps                       | **102,224**                                                                                                              |
| 12  | Experiment: night orders/user & lift               | Control: **0.6501** · Free delivery: **0.7467** · Lift: **+14.85%** (Welch _p_ = **1.66e-10**)                           |

## AI Judgment (M7)

- **Where AI helped:** Bootstrapping the Python cleaning pipeline, UTC-to-IST timezone conversion, Streamlit dashboard layout, and statistical experiment readout.
- **How I verified it:** Cross-checked row counts and city totals against raw CSVs (catching the `Gurgaon`/`Gurugram` split and the `₹3.37M` unmatched refund pool), inspected UTC-tagged rows around midnight IST, and validated `cost_sheet.json` formula alignment (`22%` gross margin on `GMV - discount` + delivery fee, ₹7 packaging, ₹2,300/night per night-enabled store).
- **One place AI was wrong:** Initial auto-generated scripts calculated `net_revenue` as raw `GMV - discount` instead of applying the `22%` gross margin factor from `cost_sheet.json`, allocated fixed night store costs only to active store-nights (ignoring zero-order store-nights), and silently left `refund_amt` at `0.00%` without surfacing unmatched refund rows.
