import numpy as np
import pandas as pd
from scipy import stats

def day_spillover_analysis(df: pd.DataFrame, launch_ts: str = "2026-09-28"):
    sl = df[df["placed_ist"] >= launch_ts].copy()
    night_users = set(sl[sl["is_night"]]["customer_id"].dropna().unique())
    day_users = sl[~sl["is_night"]].groupby("customer_id")["order_id"].nunique()
    all_users = pd.Index(sl["customer_id"].dropna().unique())
    tbl = pd.DataFrame({"customer_id": all_users})
    tbl["is_night_user"] = tbl["customer_id"].isin(night_users)
    tbl["day_orders"] = tbl["customer_id"].map(day_users).fillna(0)
    g1 = tbl[tbl["is_night_user"]]["day_orders"]
    g0 = tbl[~tbl["is_night_user"]]["day_orders"]
    t_stat, p_val = stats.ttest_ind(g1, g0, equal_var=False)
    return {
        "night_user_day_orders_mean": round(float(g1.mean()), 3),
        "non_night_user_day_orders_mean": round(float(g0.mean()), 3),
        "p_value": float(p_val),
    }

def forecast_night_orders_4w(df: pd.DataFrame, launch_ts: str = "2026-09-28"):
    night_wk = (
        df[(df["placed_ist"] >= launch_ts) & (df["is_night"])]
        .groupby("week_start")["order_id"]
        .nunique()
        .sort_index()
    )
    tail_mean = float(night_wk.tail(4).mean()) if len(night_wk) >= 4 else float(night_wk.mean())
    slope = float(np.polyfit(np.arange(len(night_wk)), night_wk.values, 1)[0]) if len(night_wk) >= 2 else 0.0
    last_wk = pd.to_datetime(night_wk.index.max())
    rows = []
    for h in range(1, 5):
        pred = max(0.0, tail_mean + slope * h * 0.5)
        rows.append({
            "week_start": (last_wk + pd.Timedelta(weeks=h)).strftime("%Y-%m-%d"),
            "forecast_night_orders": round(pred, 1),
        })
    return night_wk.reset_index(name="actual_night_orders"), pd.DataFrame(rows)

def ask_the_data(question: str, df: pd.DataFrame) -> str:
    q = question.lower()
    city_col = "city_fixed" if "city_fixed" in df.columns else "city_clean"
    if "refund" in q:
        return f"Total refund_amt in cleaned_orders.csv: ₹{df['refund_amt'].sum():,.2f} (audit raw negative GMV rows if 0)."
    if "city" in q or "gmv" in q:
        s = df.groupby(city_col)["net_gmv"].sum().sort_values(ascending=False).round(0)
        return s.to_string()
    if "on-time" in q or "sla" in q:
        s = (df.groupby("hour_band")["on_time"].mean() * 100).round(2)
        return s.to_string()
    return f"Orders: {len(df):,} | Night share: {df['is_night'].mean()*100:.2f}% | AOV: ₹{df['gmv'].mean():.2f}"