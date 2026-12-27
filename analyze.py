import json
import os
import numpy as np
import pandas as pd
from scipy import stats

DATA_DIR = "data"
OUT_DIR = "outputs"
os.makedirs(OUT_DIR, exist_ok=True)

# 1. Load raw datasets
orders_raw = pd.read_csv(f"{DATA_DIR}/orders.csv", low_memory=False)
customers = pd.read_csv(f"{DATA_DIR}/customers.csv")
stores = pd.read_csv(f"{DATA_DIR}/stores.csv")
riders = pd.read_csv(f"{DATA_DIR}/riders.csv")
exp = pd.read_csv(f"{DATA_DIR}/experiment_assignment.csv")
cost_rider = pd.read_csv(f"{DATA_DIR}/cost_rider_by_hour.csv")
with open(f"{DATA_DIR}/cost_sheet.json", "r") as f:
    cost_sheet = json.load(f)


def pick_col(df, candidates):
    for c in candidates:
        if c in df.columns:
            return c
    raise KeyError(f"None of {candidates} found in {list(df.columns)}")


col_order_id = pick_col(orders_raw, ["order_id", "id"])
col_ts = pick_col(orders_raw, ["created_at", "order_timestamp", "placed_at", "timestamp"])
col_city = pick_col(orders_raw, ["city", "city_name"])
col_status = pick_col(orders_raw, ["status", "order_status"])
col_gmv = pick_col(orders_raw, ["gmv", "order_value", "gross_value"])
col_discount = pick_col(orders_raw, ["discount", "discount_amount", "promo_discount"])
col_del_fee = pick_col(orders_raw, ["delivery_fee", "fee"])
col_cust = pick_col(orders_raw, ["customer_id", "user_id"])
col_store = pick_col(orders_raw, ["store_id", "dark_store_id"])
col_promised = pick_col(orders_raw, ["promised_minutes", "sla_minutes"])
col_delivered = pick_col(orders_raw, ["delivered_minutes", "delivery_minutes", "actual_minutes"])

# ==========================================
# M1: DATA QUALITY & CLEANING
# ==========================================
df = orders_raw.copy()
dq_log = [("Raw rows", len(df), 0, "Initial load")]

# 1. Detect UTC timestamps vs IST (Q11)
ts_str = df[col_ts].astype(str)
is_utc = ts_str.str.contains(r"(Z|\+00:00|UTC)$", regex=True, case=False)
n_utc_rows = int(is_utc.sum())

out_ts = pd.Series(pd.NaT, index=df.index, dtype="datetime64[ns, Asia/Kolkata]")
if is_utc.any():
    out_ts.loc[is_utc] = pd.to_datetime(ts_str[is_utc], errors="coerce", utc=True).dt.tz_convert("Asia/Kolkata")
if (~is_utc).any():
    out_ts.loc[~is_utc] = pd.to_datetime(ts_str[~is_utc], errors="coerce").dt.tz_localize(
        "Asia/Kolkata", ambiguous="NaT", nonexistent="shift_forward"
    )
df["placed_ist"] = out_ts
dq_log.append(("UTC timestamps converted to IST", len(df), n_utc_rows, "Converted Z/+00:00 to Asia/Kolkata"))

# 2. Remove duplicate order rows (Q10)
before = len(df)
df = df.drop_duplicates(subset=[col_order_id], keep="first")
n_dups = before - len(df)
dq_log.append(("Duplicate order rows removed", len(df), n_dups, f"drop_duplicates on {col_order_id}"))

# 3. Standardize city spellings (including Gurgaon -> Gurugram merge)
city_map = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "mum": "Mumbai",
    "delhi": "Delhi NCR",
    "new delhi": "Delhi NCR",
    "delhi ncr": "Delhi NCR",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "ncr": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
    "pune": "Pune",
    "chennai": "Chennai",
    "kolkata": "Kolkata",
}
city_map.update({
    "gurgaon": "Gurugram",
    "gurugram": "Gurugram",
})

raw_city_norm = df[col_city].astype(str).str.strip().str.lower()
df["city_clean"] = raw_city_norm.map(lambda x: city_map.get(x, x.title()))
n_city_fixed = int((df[col_city].astype(str).str.strip() != df["city_clean"]).sum())
dq_log.append(("City spellings standardized", len(df), n_city_fixed, "Normalized city variants & merged Gurgaon->Gurugram"))

# 4. Audit & separate refund rows (negative GMV or refund statuses)
print("Raw status counts:\n", orders_raw[col_status].value_counts(dropna=False))
neg_gmv = orders_raw[orders_raw[col_gmv] < 0]
print("Negative GMV rows:", len(neg_gmv))
if not neg_gmv.empty:
    print(neg_gmv[[col_order_id, col_city, col_status, col_gmv]].head(5))

status_refund = df[col_status].astype(str).str.lower().str.contains("refund", na=False)
is_refund = (df[col_gmv] < 0) | status_refund
refunds_df = df[is_refund].copy()
df = df[~is_refund].copy()
dq_log.append(("Refund rows separated", len(df), int(is_refund.sum()), "Separated negative GMV / refund status rows"))

if not refunds_df.empty:
    refunds_df["refund_abs"] = refunds_df[col_gmv].abs()
    refund_by_order = refunds_df.groupby(col_order_id)["refund_abs"].sum().rename("refund_amt_order")
    df = df.merge(refund_by_order, on=col_order_id, how="left")
    df["refund_amt"] = df["refund_amt_order"].fillna(0.0)
    df = df.drop(columns=["refund_amt_order"])

    # Track unmatched refund rows so totals are visible even if order_ids don't overlap
    unmatched_mask = ~refunds_df[col_order_id].isin(set(df[col_order_id]))
    unmatched_refund_total = float(refunds_df.loc[unmatched_mask, "refund_abs"].sum())
    if unmatched_refund_total > 0:
        print(f"Warning: {unmatched_refund_total:,.2f} in unmatched refund GMV (no matching order_id in orders).")
else:
    df["refund_amt"] = 0.0
    unmatched_refund_total = 0.0

# 5. Remove test orders
test_mask = df["is_test"].fillna(False).astype(bool) if "is_test" in df.columns else pd.Series(False, index=df.index)
test_mask = test_mask | df[col_cust].astype(str).str.contains("test", case=False, na=False)
n_test = int(test_mask.sum())
df = df[~test_mask].copy()
dq_log.append(("Test orders removed", len(df), n_test, "Filtered test orders"))

# 6. Keep delivered orders only (Q1)
delivered_mask = df[col_status].astype(str).str.strip().str.lower().eq("delivered")
n_non_delivered = int((~delivered_mask).sum())
df = df[delivered_mask].copy()
dq_log.append(("Delivered orders retained", len(df), n_non_delivered, "Filtered status == delivered"))

# Derived fields
df["hour_ist"] = df["placed_ist"].dt.hour
df["is_night"] = df["hour_ist"].isin([0, 1, 2, 3])
df["hour_band"] = np.where(df["is_night"], "Night (00-04)", "Day (04-24)")
df["date_ist"] = df["placed_ist"].dt.date
df["week_start"] = df["placed_ist"].dt.to_period("W-SUN").dt.start_time.dt.date
df["on_time"] = df[col_delivered] <= df[col_promised]
df["net_gmv"] = df[col_gmv] - df["refund_amt"]

# Merge experiment assignment
exp_cust = pick_col(exp, ["customer_id", "user_id"])
exp_grp = pick_col(exp, ["experiment_group", "group", "variant"])
df = df.merge(exp[[exp_cust, exp_grp]].drop_duplicates(), left_on=col_cust, right_on=exp_cust, how="left")
df = df.rename(columns={exp_grp: "exp_group"})

# Merge rider cost by hour
cr_hour = pick_col(cost_rider, ["hour", "hour_ist"])
cr_cost = pick_col(cost_rider, ["rider_cost_per_order", "rider_cost", "cost"])
df = df.merge(cost_rider[[cr_hour, cr_cost]], left_on="hour_ist", right_on=cr_hour, how="left")
df["rider_cost"] = df[cr_cost].fillna(0.0)

# Cost sheet unit economics
gm_rate = float(cost_sheet["gross_margin_on_goods"])
packaging_cost = float(cost_sheet["packaging_cost_per_order"])
night_store_cost_inr = float(cost_sheet["night_store_cost_per_store_per_night_inr"])

df["packaging_cost"] = packaging_cost
df["net_revenue"] = (
    gm_rate * (df[col_gmv] - df[col_discount].fillna(0.0))
    + df[col_del_fee].fillna(0.0)
    - gm_rate * df["refund_amt"]
)

df.to_csv(f"{OUT_DIR}/cleaned_orders.csv", index=False)

# ==========================================
# SINCE LAUNCH (>= 2026-09-28 00:00 IST)
# ==========================================
launch_ts = pd.Timestamp("2026-09-28 00:00:00", tz="Asia/Kolkata")
sl = df[df["placed_ist"] >= launch_ts].copy()
night_sl = sl[sl["is_night"]].copy()
day_sl = sl[~sl["is_night"]].copy()

# Night store cost across all night-enabled stores & nights since launch (including zero-order store-nights)
night_stores = stores[stores["night_enabled"].fillna(False).astype(bool)].copy()
n_night_stores = len(night_stores)
n_launch_days = (sl["placed_ist"].max().normalize() - launch_ts.normalize()).days + 1
total_night_store_cost = n_night_stores * n_launch_days * night_store_cost_inr

store_night_counts = night_sl.groupby([col_store, "date_ist"])[col_order_id].count().rename("store_night_orders")
sl = sl.merge(store_night_counts, left_on=[col_store, "date_ist"], right_index=True, how="left")
sl["allocated_store_cost"] = np.where(
    sl["is_night"],
    night_store_cost_inr / sl["store_night_orders"].clip(lower=1),
    0.0,
)
sl["contribution_margin"] = sl["net_revenue"] - sl["rider_cost"] - sl["packaging_cost"] - sl["allocated_store_cost"]

active_store_nights = night_sl.groupby([col_store, "date_ist"]).ngroups
unallocated_store_night_overhead = max(0.0, total_night_store_cost - active_store_nights * night_store_cost_inr)
night_cm_total = sl[sl["is_night"]]["contribution_margin"].sum() - unallocated_store_night_overhead
q6_night = night_cm_total / max(len(night_sl), 1)
q6_day = sl[~sl["is_night"]]["contribution_margin"].mean()

# ==========================================
# M3: THE 12 QUESTIONS
# ==========================================
q1 = len(df)
q2 = sl.groupby("city_clean")["net_gmv"].sum().sort_values(ascending=False)
q3 = 100.0 * len(night_sl) / len(sl)
q4_night = night_sl[col_gmv].mean()
q4_day = day_sl[col_gmv].mean()
q5_night = 100.0 * night_sl["on_time"].mean()
q5_day = 100.0 * day_sl["on_time"].mean()

city_night_cm = sl[sl["is_night"]].groupby("city_clean")["contribution_margin"].mean().sort_values()
q7_city = city_night_cm.index[0]

night_cust_counts = night_sl.groupby(col_cust)[col_order_id].nunique()
q8 = 100.0 * (night_cust_counts >= 2).mean()
q9_night = 100.0 * night_sl["refund_amt"].sum() / max(night_sl[col_gmv].sum(), 1e-9)
q9_day = 100.0 * day_sl["refund_amt"].sum() / max(day_sl[col_gmv].sum(), 1e-9)
q10 = n_dups
q11 = n_utc_rows

night_by_user = night_sl.groupby(col_cust)[col_order_id].nunique()
exp_eval = exp[[exp_cust, exp_grp]].drop_duplicates().copy()
exp_eval["night_orders"] = exp_eval[exp_cust].map(night_by_user).fillna(0)
grp_stats = exp_eval.groupby(exp_grp)["night_orders"].agg(["count", "mean", "std"])
groups = list(grp_stats.index)
g0, g1 = groups[0], groups[1]
t_stat, p_val = stats.ttest_ind(
    exp_eval[exp_eval[exp_grp] == g0]["night_orders"],
    exp_eval[exp_eval[exp_grp] == g1]["night_orders"],
    equal_var=False,
)

ctrl_key = "control" if "control" in grp_stats["mean"].index else g0
treat_key = "free_delivery" if "free_delivery" in grp_stats["mean"].index else g1
ctrl_mean = float(grp_stats["mean"].loc[ctrl_key])
treat_mean = float(grp_stats["mean"].loc[treat_key])
lift_pct = ((treat_mean - ctrl_mean) / ctrl_mean * 100.0) if ctrl_mean else np.nan

answers_with_queries = [
    ("1. Delivered orders (all 16 weeks)", q1, "df[status=='delivered'].order_id.nunique()"),
    ("2. Net GMV by city since launch (ranked)", q2.round(2).to_dict(), "sl.groupby('city_clean')['net_gmv'].sum().sort_values(ascending=False)"),
    ("3. Night order share since launch (%)", round(q3, 2), "100 * sl['is_night'].mean()"),
    ("4. AOV (GMV) Night / Day", f"Night: {q4_night:.2f} | Day: {q4_day:.2f}", "sl.groupby('is_night')['gmv'].mean()"),
    ("5. On-time % Night / Day", f"Night: {q5_night:.2f}% | Day: {q5_day:.2f}%", "sl.groupby('is_night')['on_time'].mean() * 100"),
    ("6. Contribution margin/order Night / Day", f"Night: {q6_night:.2f} | Day: {q6_day:.2f}", "night_cm_total / len(night_sl); day sl['contribution_margin'].mean()"),
    ("7. Most negative night CM/order city", f"{q7_city} ({city_night_cm.iloc[0]:.2f})", "night_sl.groupby('city_clean')['contribution_margin'].mean().idxmin()"),
    ("8. Night repeat rate (2+ orders %)", round(q8, 2), "(night_sl.groupby('customer_id')['order_id'].nunique() >= 2).mean() * 100"),
    ("9. Refund rate % Night / Day", f"Night: {q9_night:.2f}% | Day: {q9_day:.2f}%", "100 * refund_amt.sum() / gmv.sum() by is_night"),
    ("10. Duplicate order rows removed", q10, "orders_raw.duplicated('order_id').sum()"),
    ("11. Raw rows with UTC timestamps", q11, "created_at.str.contains(r'(Z|+00:00|UTC)$').sum()"),
    (
        "12. Experiment night orders/user & lift",
        f"{grp_stats['mean'].round(4).to_dict()} | lift={lift_pct:.2f}% | p={p_val:.4e}",
        "Welch t-test on night_orders per assigned user",
    ),
]
ans_df = pd.DataFrame(answers_with_queries, columns=["Question", "Answer", "Query"])
ans_df.to_csv(f"{OUT_DIR}/answer_table_12_qs.csv", index=False)

summary = {
    "q1_delivered_orders": int(q1),
    "q2_net_gmv_by_city": {k: round(float(v), 2) for k, v in q2.items()},
    "q3_night_share_pct": round(float(q3), 2),
    "q4_aov_night": round(float(q4_night), 2),
    "q4_aov_day": round(float(q4_day), 2),
    "q5_on_time_night_pct": round(float(q5_night), 2),
    "q5_on_time_day_pct": round(float(q5_day), 2),
    "q6_night_cm": round(float(q6_night), 2),
    "q6_day_cm": round(float(q6_day), 2),
    "q7_worst_city": str(q7_city),
    "q7_worst_city_cm": round(float(city_night_cm.iloc[0]), 2),
    "q8_night_repeat_pct": round(float(q8), 2),
    "q9_refund_rate_night_pct": round(float(q9_night), 2),
    "q9_refund_rate_day_pct": round(float(q9_day), 2),
    "q10_dups_removed": int(q10),
    "q11_utc_rows": int(q11),
    "q12_exp_means": {str(k): round(float(v), 4) for k, v in grp_stats["mean"].items()},
    "q12_lift_pct": round(float(lift_pct), 2) if np.isfinite(lift_pct) else None,
    "q12_welch_p_value": float(p_val),
    "unmatched_refund_total": round(float(unmatched_refund_total), 2),
}
with open(f"{OUT_DIR}/summary_metrics.json", "w") as f:
    json.dump(summary, f, indent=2)

print("\n=== DATA QUALITY LOG (M1) ===")
print(pd.DataFrame(dq_log, columns=["Step", "Rows_After", "Rows_Affected", "Action"]).to_string(index=False))
print("\n=== 12 ANSWERS (M3) ===")
print(ans_df.to_string(index=False))