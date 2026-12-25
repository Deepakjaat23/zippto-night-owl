"""Unit economics cuts, what-if scenarios, day/night behaviour and demand forecast."""
import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from .config import *

def economics(con, by):
    """Night economics since launch at any grain found in both fact and store_nights."""
    return con.execute(f"""
      WITH o AS (SELECT {by}, count(*) orders, sum(gmv) gmv, sum(net_revenue) net_revenue,
                        sum(rider_cost) rider_cost, sum(packaging_cost) packaging_cost
                 FROM fact WHERE since_launch AND day_part='night' GROUP BY {by}),
           s AS (SELECT {by}, sum(night_store_cost) store_cost, count(*) store_nights FROM store_nights GROUP BY {by})
      SELECT *, net_revenue-rider_cost-packaging_cost-store_cost AS contribution,
             (net_revenue-rider_cost-packaging_cost-store_cost)/orders AS cm_per_order,
             orders/store_nights AS orders_per_store_night,
             store_cost/((net_revenue-rider_cost-packaging_cost)/orders)/store_nights AS breakeven_orders_per_store_night
      FROM o JOIN s USING ({by}) ORDER BY {by}""").df()

def hourly(con):
    return con.execute("""SELECT hour, count(*) orders, avg(gmv) aov, avg(contribution_margin) cm_per_order,
      100*avg((delivered_minutes<=promised_minutes)::INT) on_time_pct
      FROM fact WHERE since_launch GROUP BY hour ORDER BY hour""").df()

def scenarios(u, con):
    """8-week night P&L. Scaled from each arm's per-user behaviour to all 42,000 assigned users."""
    n_all = len(u); store_total = con.execute("SELECT sum(night_store_cost) FROM store_nights").fetchone()[0]
    actual = con.execute("""SELECT sum(contribution_margin) FROM fact
                            WHERE since_launch AND day_part='night'""").fetchone()[0]
    arm = u.groupby("experiment_group")[["night_cm_var", "night_orders"]].mean()
    rows = [("Observed (half free delivery)", u.night_orders.sum(), actual)]
    for label, g in [("Rs 25 night fee for everyone", "control"), ("Free delivery for everyone", "free_delivery")]:
        rows.append((label, arm.night_orders[g]*n_all, arm.night_cm_var[g]*n_all - store_total))
    rows.append(("Close night operations (day spillover unknown)", 0, 0.0))
    out = pd.DataFrame(rows, columns=["scenario", "night_orders_8wk", "night_contribution_8wk"])
    out["annualised"] = out.night_contribution_8wk * 52 / 8
    return out

def consolidation(u, con, city_econ):
    """ASSUMPTION-DRIVEN: Rs 25 fee, and close n of 4 night stores, keeping a share of the closed stores' demand."""
    arm = u.groupby("experiment_group")[["night_cm_var", "night_orders"]].mean()
    margin = arm.night_cm_var["control"] / arm.night_orders["control"]
    volume = arm.night_orders["control"] / u.night_orders.mean()
    rows = []
    for r in city_econ.itertuples():
        for stores_open in [4, 3, 2]:
            for retained in [0.5, 0.75, 1.0]:
                keep = stores_open/4 + (1 - stores_open/4)*retained
                orders = r.orders * volume * keep
                rows.append((r.city, stores_open, retained, orders*margin - stores_open*56*2300))
    return pd.DataFrame(rows, columns=["city", "night_stores", "demand_retained_from_closed", "contribution_8wk"])

def day_night_link(u):
    """Do night customers also order more by day? Pre-launch gap shows how much is self-selection."""
    x = u.assign(night_user=np.where(u.night_orders > 0, "night orderer", "no night order"))
    t = x.groupby("night_user").agg(users=("customer_id", "size"), pre_orders=("pre_orders", "mean"),
                                    post_day_orders=("day_orders", "mean"))
    fit = smf.ols("day_orders ~ night_user + pre_orders + C(city)", data=x).fit(cov_type="HC3")
    term = [k for k in fit.params.index if k.startswith("night_user")][0]
    lo, hi = fit.conf_int().loc[term]
    # flip sign so the estimate reads as night orderers minus non-night orderers
    return t.reset_index(), dict(adjusted_extra_day_orders=-fit.params[term], ci_low=-hi, ci_high=-lo,
                                 p_value=fit.pvalues[term])

def forecast(con, horizon=28):
    """Daily night orders. Train weeks 1-6 after launch, validate on the last 2 weeks."""
    d = con.execute("""SELECT order_date, sum(orders) y FROM store_nights GROUP BY 1 ORDER BY 1""").df()
    d["order_date"] = pd.to_datetime(d.order_date); d["t"] = np.arange(len(d)); d["dow"] = d.order_date.dt.dayofweek
    train, test = d.iloc[:-14], d.iloc[-14:]
    models = {"weekday mean + trend": "y ~ t + C(dow)", "weekday mean (no trend)": "y ~ C(dow)"}
    preds = {k: smf.ols(f, train).fit().predict(test).to_numpy() for k, f in models.items()}
    preds["baseline: repeat last training week"] = np.tile(train.y.to_numpy()[-7:], 2)
    preds["baseline: last value"] = np.repeat(train.y.iloc[-1], 14)
    scores = pd.DataFrame([(k, np.mean(np.abs(test.y - p)), 100*np.mean(np.abs(test.y - p)/test.y))
                           for k, p in preds.items()], columns=["model", "MAE", "MAPE_pct"]).sort_values("MAE")
    # The regressions did not beat the naive baselines, so forecast with seasonal naive:
    # repeat the last observed week. Interval = +/-1.96 x its validation RMSE.
    best = "baseline: repeat last training week"
    rmse = float(np.sqrt(np.mean((test.y.to_numpy() - preds[best]) ** 2)))
    assert scores.set_index("model").MAE[best] <= scores[scores.model.isin(models)].MAE.min(), "re-pick model"
    future = pd.DataFrame({"order_date": pd.date_range(d.order_date.iloc[-1] + pd.Timedelta(days=1), periods=horizon)})
    future["forecast"] = np.resize(d.y.to_numpy()[-7:], horizon)
    future["low_95"], future["high_95"] = future.forecast - 1.96 * rmse, future.forecast + 1.96 * rmse
    return d, scores, best, future
