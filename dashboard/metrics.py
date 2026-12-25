"""All dashboard numbers come from these pure functions, so they can be tested without a browser."""
import numpy as np
import pandas as pd

def apply_filters(df, cities, weeks, dates, hours, groups, parts):
    return df[df.city.isin(cities) & df.week.between(*weeks) & df.order_date.between(*dates)
              & df.hour.between(*hours) & df.experiment_group.isin(groups) & df.day_part.isin(parts)]

def idle_store_cost(store_nights, cities, weeks, dates, hours, groups, parts):
    """Cost of store-nights with no orders. Only meaningful when no order-level filter narrows the night."""
    if "night" not in parts or hours != (0, 23) or len(groups) < 2:
        return 0.0
    s = store_nights
    s = s[(s.orders == 0) & s.city.isin(cities) & s.week.between(*weeks) & s.order_date.between(*dates)]
    return float(s.night_store_cost.sum())

def kpis(df, idle_cost=0.0):
    n = len(df)
    if n == 0:
        return dict(orders=0, gmv=0.0, net_gmv=0.0, aov=np.nan, cm=-idle_cost, cm_per_order=np.nan,
                    repeat_pct=np.nan, on_time_pct=np.nan, refunds=0.0, refund_pct=np.nan)
    per_customer = df.customer_id.value_counts()
    gmv, refunds, cm = df.gmv.sum(), df.refund_amount.sum(), df.contribution_margin.sum() - idle_cost
    return dict(orders=n, gmv=gmv, net_gmv=gmv - refunds, aov=gmv / n, cm=cm, cm_per_order=cm / n,
                repeat_pct=100 * (per_customer >= 2).mean(),
                on_time_pct=100 * (df.delivered_minutes <= df.promised_minutes).mean(),
                refunds=refunds, refund_pct=100 * refunds / gmv)

def summarise(df, by):
    g = df.assign(on_time=df.delivered_minutes <= df.promised_minutes).groupby(by, as_index=False).agg(
        orders=("order_id", "size"), gmv=("gmv", "sum"), aov=("gmv", "mean"),
        contribution=("contribution_margin", "sum"), cm_per_order=("contribution_margin", "mean"),
        refunds=("refund_amount", "sum"), on_time_pct=("on_time", "mean"))
    g["on_time_pct"] *= 100
    return g

def experiment(filtered, assignment):
    """Per ASSIGNED user (zeros included) for the current filters, ignoring the group filter."""
    per = filtered.groupby("customer_id").agg(orders=("order_id", "size"), cm=("contribution_margin", "sum"))
    u = assignment.join(per, on="customer_id").fillna({"orders": 0, "cm": 0})
    u["converted"] = (u.orders > 0).astype(float)
    u["repeated"] = (u.orders >= 2).astype(float)
    rows = []
    for label, col in [("Orders per assigned user", "orders"), ("Conversion", "converted"),
                       ("Repeat (2+) per assigned user", "repeated"), ("Contribution per assigned user (Rs)", "cm")]:
        a, b = u[u.experiment_group == "control"][col], u[u.experiment_group == "free_delivery"][col]
        if len(a) < 2 or len(b) < 2:
            continue
        d = b.mean() - a.mean(); se = np.sqrt(a.var() / len(a) + b.var() / len(b))
        rows.append((label, a.mean(), b.mean(), d, d - 1.96 * se, d + 1.96 * se))
    return pd.DataFrame(rows, columns=["metric", "control", "free_delivery", "diff", "ci_low", "ci_high"])
