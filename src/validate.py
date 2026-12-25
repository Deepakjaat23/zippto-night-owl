"""Independent pandas recomputation of all 12 answers, straight from the ZIP.
It deliberately does not import clean.py, so a bug there cannot hide here."""
import numpy as np
import pandas as pd
from .config import read_member

def compute():
    o = pd.read_csv(read_member("orders.csv"), dtype={"created_at": str, "promo_code": str})
    utc = o.created_at.str[-1] == "Z"
    out = {"Q10": [len(o) - o.order_id.nunique()], "Q11": [int(utc.sum())]}
    t = pd.to_datetime(o.created_at, format="ISO8601", utc=True)        # naive parsed as UTC...
    o["t"] = t.dt.tz_localize(None) + pd.to_timedelta(np.where(utc, 5.5, 0), unit="h")  # ...only Z shifts
    first = o.city.str.strip().str.lower().str[0]
    o["city"] = first.map({"b": "?", "m": "Mumbai", "g": "Gurugram", "h": "Hyderabad"})
    low = o.city.eq("?")
    raw_city = pd.read_csv(read_member("orders.csv"), usecols=["city"]).city.str.strip().str.lower()
    o.loc[low, "city"] = np.where(raw_city[low] == "bombay", "Mumbai", "Bengaluru")
    o = o.drop_duplicates("order_id")
    o = o[~o.is_test]
    refunds = o[o.status == "REFUNDED"]
    f = o[o.status == "DELIVERED"].copy()
    back = dict(zip(refunds.order_id.str[:-2], -refunds.gmv))
    f["refund"] = f.order_id.map(back).fillna(0)
    out["Q1"] = [len(f)]
    p = f[f.t >= "2026-09-28"].copy()
    p["night"] = np.where(p.t.dt.hour < 4, "night", "day")
    net = (p.gmv - p.refund).groupby(p.city).sum().sort_values(ascending=False)
    out["Q2"] = list(net.values)
    out["Q3"] = [100 * (p.night == "night").mean()]
    out["Q4"] = list(p.groupby("night").gmv.mean())
    p["ontime"] = p.delivered_minutes <= p.promised_minutes
    out["Q5"] = list(100 * p.groupby("night").ontime.mean())
    rider = pd.read_csv(read_member("cost_rider_by_hour.csv")).set_index("hour").rider_cost_per_order
    p["pre"] = .22 * (p.gmv - p.discount) + p.delivery_fee - p.t.dt.hour.map(rider) - 7
    stores = pd.read_csv(read_member("stores.csv"))
    nights = (pd.Timestamp("2026-11-22") - pd.Timestamp("2026-09-28")).days + 1
    g = p.groupby("night").pre.agg(["sum", "count"])
    store_total = stores.night_enabled.sum() * nights * 2300
    out["Q6"] = [g.loc["day", "sum"] / g.loc["day", "count"],
                 (g.loc["night", "sum"] - store_total) / g.loc["night", "count"]]
    n = p[p.night == "night"]
    city_cost = stores[stores.night_enabled].groupby("city").size() * nights * 2300
    cg = n.groupby("city").pre.agg(["sum", "count"])
    out["Q7"] = list(((cg["sum"] - city_cost) / cg["count"]).sort_values().values)
    per = n.customer_id.value_counts()
    out["Q8"] = [100 * (per >= 2).mean()]
    s = p.groupby("night")[["refund", "gmv"]].sum()
    out["Q9"] = list(100 * s.refund / s.gmv)
    a = pd.read_csv(read_member("experiment_assignment.csv"))
    a["n"] = a.customer_id.map(per).fillna(0)
    out["Q12"] = list(a.groupby("experiment_group").n.mean())
    return out

COLUMN = {"Q1": "delivered_orders", "Q2": "net_gmv", "Q3": "night_share_pct", "Q4": "aov",
          "Q5": "on_time_pct", "Q6": "cm_per_order", "Q7": "night_cm_per_order",
          "Q8": "repeat_rate_pct", "Q9": "refund_rate_pct", "Q10": "duplicate_rows_removed",
          "Q11": "utc_rows", "Q12": "night_orders_per_user"}

def compare(sql_answers):
    py = compute()
    rows = []
    for q, col in COLUMN.items():
        a, b = sql_answers[q][col].to_numpy(float), np.array(py[q], float)
        rows.append((q, len(a) == len(b) and bool(np.allclose(a, b, rtol=0, atol=0.01)),
                     float(np.max(np.abs(a - b)))))
    return pd.DataFrame(rows, columns=["question", "match", "max_abs_diff"])
