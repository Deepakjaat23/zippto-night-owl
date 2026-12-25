"""Intention-to-treat analysis. Unit of randomisation = customer, so unit of inference = customer."""
import numpy as np
import pandas as pd
from scipy import stats
import statsmodels.formula.api as smf
from statsmodels.stats.multitest import multipletests
from .config import *

T, C = "free_delivery", "control"
B = 2000

def user_table(con) -> pd.DataFrame:
    """One row per ASSIGNED customer (zero-order users included)."""
    return con.execute("""
    WITH u AS (
      SELECT customer_id,
        count(*) FILTER (WHERE since_launch) AS orders,
        count(*) FILTER (WHERE since_launch AND day_part='night') AS night_orders,
        count(*) FILTER (WHERE since_launch AND day_part='day') AS day_orders,
        sum(gmv) FILTER (WHERE since_launch) AS gmv,
        sum(gmv) FILTER (WHERE since_launch AND day_part='night') AS night_gmv,
        sum(net_revenue-rider_cost-packaging_cost) FILTER (WHERE since_launch) AS cm_var,
        sum(net_revenue-rider_cost-packaging_cost) FILTER (WHERE since_launch AND day_part='night') AS night_cm_var,
        sum(contribution_margin) FILTER (WHERE since_launch) AS cm,
        sum(contribution_margin) FILTER (WHERE since_launch AND day_part='night') AS night_cm,
        sum(refund_amount) FILTER (WHERE since_launch) AS refunds,
        count(*) FILTER (WHERE NOT since_launch) AS pre_orders,
        sum(gmv) FILTER (WHERE NOT since_launch) AS pre_gmv,
        sum(refund_amount) FILTER (WHERE NOT since_launch) AS pre_refunds
      FROM fact GROUP BY customer_id)
    SELECT a.customer_id, a.experiment_group, c.city,
           date_diff('day', CAST(c.signup_date AS DATE), DATE '2026-09-28') AS tenure_days, u.* EXCLUDE (customer_id)
    FROM assignment a JOIN '""" + (PROCESSED / "customers.parquet").as_posix() + """' c USING (customer_id)
    LEFT JOIN u USING (customer_id) ORDER BY a.customer_id""").df().fillna(0)

# name: (numerator column, denominator column or None for per-user mean)
def add_flags(u):
    u["converted_night"] = (u.night_orders > 0).astype(float)
    u["converted_any"] = (u.orders > 0).astype(float)
    u["night_repeat_assigned"] = (u.night_orders >= 2).astype(float)
    u["night_buyer"] = u.converted_night
    u["night_repeater"] = u.night_repeat_assigned
    u["any_repeater"] = (u.orders >= 2).astype(float)
    u["any_buyer"] = u.converted_any
    return u

METRICS = {
    "Night conversion (any night order)": ("converted_night", None),
    "Overall conversion (any order)": ("converted_any", None),
    "Night orders per assigned user (primary)": ("night_orders", None),
    "Day orders per assigned user": ("day_orders", None),
    "All orders per assigned user": ("orders", None),
    "Night orders per night purchaser*": ("night_orders", "night_buyer"),
    "Night repeat (2+) per assigned user": ("night_repeat_assigned", None),
    "Night repeat among night purchasers*": ("night_repeater", "night_buyer"),
    "Any repeat (2+) among purchasers*": ("any_repeater", "any_buyer"),
    "Night AOV (Rs)*": ("night_gmv", "night_orders"),
    "Overall AOV (Rs)*": ("gmv", "orders"),
    "Night CM per night order (Rs)*": ("night_cm", "night_orders"),
    "CM per order, all hours (Rs)*": ("cm", "orders"),
    "Night CM per assigned user, before store cost (Rs)": ("night_cm_var", None),
    "Night CM per assigned user, after store cost (Rs)": ("night_cm", None),
    "Total CM per assigned user, before store cost (Rs)": ("cm_var", None),
    "Total CM per assigned user, after store cost (Rs)": ("cm", None),
}

def ratio_and_if(df, num, den):
    """Estimate and per-user influence values (delta method, clustered by customer)."""
    x = df[num].to_numpy(float)
    d = np.ones_like(x) if den is None else df[den].to_numpy(float)
    r = x.sum() / d.sum()
    return r, (x - r * d) / d.mean(), x, d

def analyse(u):
    rng = np.random.default_rng(SEED)
    arms = {g: u[u.experiment_group == g] for g in (C, T)}
    idx = {g: rng.integers(0, len(df), (B, len(df)), dtype=np.int32) for g, df in arms.items()}
    rows = []
    for name, (num, den) in METRICS.items():
        est, se2, boot = {}, {}, {}
        for g, df in arms.items():
            r, inf, x, d = ratio_and_if(df, num, den)
            est[g], se2[g] = r, inf.var(ddof=1) / len(df)
            boot[g] = x[idx[g]].sum(1) / d[idx[g]].sum(1)
        diff = est[T] - est[C]; se = np.sqrt(se2[T] + se2[C])
        lo, hi = diff - 1.96 * se, diff + 1.96 * se
        lift = 100 * diff / abs(est[C])
        llo, lhi = np.percentile(100 * (boot[T] - boot[C]) / np.abs(boot[C]), [2.5, 97.5])
        rows.append(dict(metric=name, control=est[C], free_delivery=est[T], diff=diff, ci_low=lo, ci_high=hi,
                         lift_pct=lift, lift_ci_low=llo, lift_ci_high=lhi,
                         p_value=2 * stats.norm.sf(abs(diff / se)), mde_80pct_power=2.8 * se,
                         n_control=len(arms[C]), n_treatment=len(arms[T])))
    res = pd.DataFrame(rows)
    res["p_holm"] = multipletests(res.p_value, method="holm")[1]
    return res

def balance(u):
    rows = []
    for col in ["pre_orders", "pre_gmv", "pre_refunds", "tenure_days"]:
        a, b = u[u.experiment_group == C][col], u[u.experiment_group == T][col]
        smd = (b.mean() - a.mean()) / np.sqrt((a.var() + b.var()) / 2)
        rows.append((col, a.mean(), b.mean(), smd, stats.ttest_ind(b, a, equal_var=False).pvalue))
    tab = pd.crosstab(u.city, u.experiment_group)
    p_city = stats.chi2_contingency(tab).pvalue
    for city in tab.index:
        a = (u[u.experiment_group == C].city == city).mean(); b = (u[u.experiment_group == T].city == city).mean()
        rows.append((f"share in {city}", a, b, (b - a) / np.sqrt((a*(1-a) + b*(1-b)) / 2), p_city))
    srm = stats.binomtest(int((u.experiment_group == T).sum()), len(u), 0.5).pvalue
    rows.append(("assignment split (50/50 test)", (u.experiment_group == C).mean(),
                 (u.experiment_group == T).mean(), np.nan, srm))
    return pd.DataFrame(rows, columns=["covariate", "control", "free_delivery", "std_mean_diff", "p_value"])

def weekly(con, u):
    w = con.execute("""SELECT customer_id, week, count(*) n FROM fact
                       WHERE since_launch AND day_part='night' GROUP BY ALL""").df()
    wide = w.pivot(index="customer_id", columns="week", values="n").reindex(u.customer_id).fillna(0)
    weeks = np.arange(9, 17); wide = wide.reindex(columns=weeks, fill_value=0)
    arm = u.experiment_group.to_numpy()
    rows = []
    for k in weeks:
        a, b = wide[k].to_numpy()[arm == C], wide[k].to_numpy()[arm == T]
        diff = b.mean() - a.mean(); se = np.sqrt(a.var(ddof=1)/len(a) + b.var(ddof=1)/len(b))
        rows.append((k - 8, k, a.mean(), b.mean(), diff, diff - 1.96*se, diff + 1.96*se,
                     100*diff/a.mean(), (b > 0).mean() - (a > 0).mean()))
    out = pd.DataFrame(rows, columns=["launch_week", "week", "control", "free_delivery", "diff",
                                      "ci_low", "ci_high", "lift_pct", "conversion_diff"])
    # Novelty test: per-customer linear slope over the 8 weeks, compared between arms.
    x = weeks - weeks.mean(); slope = wide.to_numpy() @ x / (x @ x)
    a, b = slope[arm == C], slope[arm == T]
    test = stats.ttest_ind(b, a, equal_var=False)
    trend = dict(slope_diff_per_week=b.mean() - a.mean(), p_value=test.pvalue)
    return out, trend

def adjusted(u):
    """Sensitivity check: ITT effect controlling for pre-launch orders, tenure and city."""
    rows = []
    for col in ["night_orders", "night_cm_var", "cm_var"]:
        d = u.assign(treated=(u.experiment_group == T).astype(int))
        fit = smf.ols(f"{col} ~ treated + pre_orders + tenure_days + city", d).fit(cov_type="HC3")
        lo, hi = fit.conf_int().loc["treated"]
        rows.append((col, fit.params["treated"], lo, hi, fit.pvalues["treated"]))
    return pd.DataFrame(rows, columns=["metric", "adjusted_diff", "ci_low", "ci_high", "p_value"])

def run(con):
    u = add_flags(user_table(con))
    res, bal, adj = analyse(u), balance(u), adjusted(u)
    wk, trend = weekly(con, u)
    for name, df in [("experiment_results", res), ("experiment_balance", bal),
                     ("experiment_weekly", wk), ("experiment_adjusted", adj)]:
        df.to_csv(OUT / f"{name}.csv", index=False)
    pd.DataFrame([trend]).to_csv(OUT / "experiment_trend.csv", index=False)
    return res, bal, wk, trend, adj, u
