import json
import pandas as pd
import plotly.express as px
import streamlit as st
from bonus import ask_the_data, day_spillover_analysis, forecast_night_orders_4w

st.set_page_config(page_title="Zippto Night Owl", layout="wide")
st.title("Zippto Night Owl — Unit Economics, Experiment & Bonus")

@st.cache_data
def load_data():
    df = pd.read_csv("outputs/cleaned_orders.csv.gz", low_memory=False)
    df["city_fixed"] = df["city_clean"].replace({"Gurgaon": "Gurugram"})
    with open("outputs/summary_metrics.json") as f:
        summary = json.load(f)
    return df, summary

df, summary = load_data()

# Sidebar filters
st.sidebar.header("Filters")
cities = st.sidebar.multiselect("City", sorted(df["city_fixed"].dropna().unique()), default=sorted(df["city_fixed"].dropna().unique()))
bands = st.sidebar.multiselect("Hour Band", sorted(df["hour_band"].dropna().unique()), default=sorted(df["hour_band"].dropna().unique()))
weeks = st.sidebar.multiselect("Week", sorted(df["week_start"].dropna().unique()), default=sorted(df["week_start"].dropna().unique()))
groups = st.sidebar.multiselect("Experiment Group", sorted(df["exp_group"].dropna().astype(str).unique()), default=sorted(df["exp_group"].dropna().astype(str).unique()))

f = df[
    df["city_fixed"].isin(cities) &
    df["hour_band"].isin(bands) &
    df["week_start"].isin(weeks) &
    df["exp_group"].astype(str).isin(groups)
].copy()

tab1, tab2, tab3 = st.tabs(["Overview & Drill-down", "Experiment & Novelty", "Bonus Analytics"])

with tab1:
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Orders", f"{len(f):,}")
    c2.metric("Net GMV", f"₹{f['net_gmv'].sum():,.0f}")
    c3.metric("AOV", f"₹{f['gmv'].mean():,.1f}")
    c4.metric("Night CM/Order", f"₹{summary['q6_night_cm']:.2f}")
    c5.metric("Day CM/Order", f"₹{summary['q6_day_cm']:.2f}")
    c6.metric("On-Time %", f"{100 * f['on_time'].mean():.1f}%")

    col_l, col_r = st.columns(2)
    with col_l:
        by_city = f.groupby(["city_fixed", "hour_band"])["net_gmv"].sum().reset_index()
        st.plotly_chart(px.bar(by_city, x="city_fixed", y="net_gmv", color="hour_band", barmode="group", title="Net GMV by City & Hour Band"), use_container_width=True)
    with col_r:
        by_hr = f.groupby("hour_ist")["order_id"].nunique().reset_index(name="orders")
        st.plotly_chart(px.bar(by_hr, x="hour_ist", y="orders", title="Orders by Hour (IST)"), use_container_width=True)

    st.dataframe(f.head(250), use_container_width=True)

with tab2:
    ctrl = summary["q12_exp_means"]["control"]
    treat = summary["q12_exp_means"]["free_delivery"]
    lift = (treat - ctrl) / ctrl * 100
    m1, m2, m3 = st.columns(3)
    m1.metric("Control Night Orders/User", f"{ctrl:.4f}")
    m2.metric("Free Delivery Night Orders/User", f"{treat:.4f}")
    m3.metric("Lift (Welch p)", f"+{lift:.2f}%", f"p={summary['q12_welch_p_value']:.2e}")

    wk_grp = f[f["is_night"]].groupby(["week_start", "exp_group"])["order_id"].nunique().reset_index(name="night_orders")
    st.plotly_chart(px.line(wk_grp, x="week_start", y="night_orders", color="exp_group", markers=True, title="Weekly Night Orders by Experiment Group (Novelty Check)"), use_container_width=True)

with tab3:
    st.subheader("1. Day-Order Spillover")
    st.json(day_spillover_analysis(df))

    st.subheader("2. 4-Week Night Demand Forecast")
    hist_wk, fc_wk = forecast_night_orders_4w(df)
    combined = pd.concat([
        hist_wk.assign(series="Actual"),
        fc_wk.rename(columns={"forecast_night_orders": "actual_night_orders"}).assign(series="Forecast"),
    ])
    st.plotly_chart(px.line(combined, x="week_start", y="actual_night_orders", color="series", markers=True), use_container_width=True)

    st.subheader("3. Ask the Data")
    q = st.text_input("Ask a question about orders, cities, refunds, or SLA", "Net GMV by city")
    st.code(ask_the_data(q, f))
