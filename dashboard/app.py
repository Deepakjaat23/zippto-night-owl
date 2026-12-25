import sys
from pathlib import Path
import pandas as pd
import plotly.express as px
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dashboard import metrics as m

st.set_page_config(page_title="Zippto Night Owl", layout="wide")
DATA, OUT = ROOT / "data/processed", ROOT / "reports/outputs"

@st.cache_data
def load():
    fact = pd.read_parquet(DATA / "fact.parquet")
    sn = pd.read_parquet(DATA / "store_nights.parquet")
    for df in (fact, sn):
        df["order_date"] = pd.to_datetime(df.order_date).dt.date
    assign = pd.read_parquet(DATA / "assignment.parquet").merge(
        pd.read_parquet(DATA / "customers.parquet")[["customer_id", "city"]], on="customer_id")
    return fact, sn, assign

fact, store_nights, assignment = load()
st.title("Zippto Night Owl: should night delivery stay?")

s = st.sidebar
s.header("Filters")
all_cities = sorted(fact.city.unique())
cities = s.multiselect("City", all_cities, all_cities)
weeks = s.slider("Week (launch is week 9)", 1, 16, (9, 16))
lo, hi = fact.order_date.min(), fact.order_date.max()
picked = s.date_input("Dates", (lo, hi), min_value=lo, max_value=hi)
dates = (picked[0], picked[-1]) if picked else (lo, hi)
hours = s.slider("Hour band (IST, inclusive)", 0, 23, (0, 23))
groups = s.multiselect("Experiment group", ["control", "free_delivery"], ["control", "free_delivery"])
parts = s.multiselect("Day / night", ["day", "night"], ["day", "night"])
filters = (cities, weeks, dates, hours, groups, parts)
df = m.apply_filters(fact, *filters)
idle = m.idle_store_cost(store_nights, *filters)
if df.empty:
    st.warning("No orders match these filters.")
    st.stop()

def money(v):
    return f"{'-' if v < 0 else ''}₹{abs(v):,.0f}" if abs(v) >= 1000 else f"{'-' if v < 0 else ''}₹{abs(v):,.2f}"

def bar(data, x, y, title, **kw):
    fig = px.bar(data, x=x, y=y, title=title, barmode="group",
                 hover_data={c: ":,.2f" for c in ["aov", "cm_per_order"] if c in data}, **kw)
    st.plotly_chart(fig, width="stretch")

tabs = st.tabs(["Overview", "Night vs day", "Hourly", "Cities & drill-down", "Unit economics", "Experiment", "Data quality"])

with tabs[0]:
    k = m.kpis(df, idle)
    cells = [("Orders", f"{k['orders']:,}"), ("GMV", money(k["gmv"])), ("Net GMV", money(k["net_gmv"])),
             ("AOV", money(k["aov"])), ("CM per order", money(k["cm_per_order"])), ("Repeat rate", f"{k['repeat_pct']:.1f}%"),
             ("On time", f"{k['on_time_pct']:.1f}%"), ("Refunds", money(k["refunds"]))]
    for row in (cells[:4], cells[4:]):
        for col, (label, value) in zip(st.columns(4), row):
            col.metric(label, value)
    st.caption("Repeat rate = share of customers in this selection with 2+ orders in it.")
    bar(m.summarise(df, ["week", "day_part"]), "week", "orders", "Weekly orders", color="day_part")
    bar(m.summarise(df, ["week", "day_part"]), "week", "cm_per_order", "Contribution per order by week (₹)", color="day_part")

with tabs[1]:
    t = pd.DataFrame([{"day_part": p, **m.kpis(df[df.day_part == p], idle if p == "night" else 0)} for p in parts])
    st.dataframe(t, hide_index=True)
    for col, (y, title) in zip(st.columns(3), [("aov", "Average order value (₹)"), ("cm_per_order", "Contribution per order (₹)"), ("on_time_pct", "On time (%)")]):
        with col:
            st.plotly_chart(px.bar(t, x="day_part", y=y, title=title), width="stretch")
    st.info("Night is promised in 15 minutes and day in 10, so on-time rates are not like for like.")

with tabs[2]:
    h = m.summarise(df, ["hour"])
    for y, title in [("orders", "Orders by IST hour"), ("cm_per_order", "Contribution per order (₹)"), ("on_time_pct", "On time (%)")]:
        bar(h, "hour", y, title)

with tabs[3]:
    c = m.summarise(df, ["city"])
    bar(c, "city", "cm_per_order", "Contribution per order by city (₹)")
    st.dataframe(c, hide_index=True)
    st.subheader("Drill down")
    city = st.selectbox("City to open", sorted(df.city.unique()))
    d = df[df.city == city]
    st.dataframe(m.summarise(d, ["store_id"]), hide_index=True)
    store = st.selectbox("Store", sorted(d.store_id.unique()))
    d = d[d.store_id == store]
    st.dataframe(m.summarise(d, ["order_date"]), hide_index=True)
    date = st.selectbox("Date", sorted(d.order_date.unique()))
    d = d[d.order_date == date]
    hour = st.selectbox("Hour", sorted(d.hour.unique()))
    st.dataframe(d[d.hour == hour][["order_id", "created_ist", "customer_id", "experiment_group", "gmv", "discount",
                                    "delivery_fee", "rider_cost", "store_cost", "contribution_margin", "refund_amount"]], hide_index=True)

with tabs[4]:
    parts_sum = pd.DataFrame({"item": ["Net revenue", "Rider", "Packaging", "Night store (incl. idle)"],
                              "rupees": [df.net_revenue.sum(), -df.rider_cost.sum(), -df.packaging_cost.sum(), -df.store_cost.sum() - idle]})
    st.plotly_chart(px.bar(parts_sum, x="item", y="rupees", title=f"Contribution build-up: {money(parts_sum.rupees.sum())}"), width="stretch")
    st.caption("Net revenue = 22% × (GMV − discount) + delivery fee. Store cost is ₹2,300 per store-night spread over that night's orders; "
               "under hour or group filters only the selected orders' share is shown. Refunds are not deducted.")
    stores = m.summarise(df, ["city", "store_id"])
    bar(stores, "store_id", "contribution", "Contribution by store (₹)", color="city")

with tabs[5]:
    st.caption("Compares ALL assigned customers in the chosen cities, including those with no orders. The group filter is ignored here. "
               "Weeks before 9 are pre-experiment, so keep the week filter at 9 or later for a treatment effect.")
    if weeks[0] < 9:
        st.warning("The selection includes pre-launch weeks.")
    every_group = m.apply_filters(fact, cities, weeks, dates, hours, ["control", "free_delivery"], parts)
    ex = m.experiment(every_group, assignment[assignment.city.isin(cities)])
    st.dataframe(ex, hide_index=True)
    wk = every_group.groupby(["week", "experiment_group"], as_index=False).order_id.count()
    size = assignment[assignment.city.isin(cities)].experiment_group.value_counts()
    wk["orders_per_user"] = wk.order_id / wk.experiment_group.map(size)
    st.plotly_chart(px.line(wk, x="week", y="orders_per_user", color="experiment_group", markers=True, title="Weekly orders per assigned user"), width="stretch")
    st.info("Full result (all cities, since launch): free delivery raised night orders but lowered night contribution per user, and the order lift faded to about zero by week 16. "
            "Filtered cuts are exploratory: many cuts will produce some chance differences.")

with tabs[6]:
    st.caption("Pipeline-level audit; filters do not apply.")
    for name in ["quality_issues", "reconciliation", "sql_vs_python"]:
        st.subheader(name.replace("_", " ").capitalize())
        st.dataframe(pd.read_csv(OUT / f"{name}.csv"), hide_index=True)
