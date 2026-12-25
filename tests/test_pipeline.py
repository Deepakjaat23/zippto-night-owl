"""Integration checks on the built outputs. Run `python -m src.pipeline` first."""
import numpy as np
import pandas as pd
import pytest
from src import db, validate, experiment
from src.config import OUT, ROOT
from dashboard import metrics as m

@pytest.fixture(scope="module")
def con():
    return db.connect()

def sql(con, q):
    return con.execute(q).fetchone()[0]

def test_sql_matches_independent_pandas(con):
    assert validate.compare(db.answers(con)).match.all()

def test_keys_nulls_and_integrity(con):
    assert sql(con, "select count(*)-count(distinct order_id) from fact") == 0
    assert sql(con, "select count(*) from fact where experiment_group is null or delivered_minutes is null or gmv<=0") == 0
    assert sql(con, "select count(*) from fact where refund_amount<0 or refund_amount>gmv+0.01") == 0

def test_contribution_formula(con):
    worst = sql(con, """select max(abs(contribution_margin-(0.22*(gmv-discount)+delivery_fee
                        -case when hour<4 then 58 when hour<6 or hour>=22 then 42 else 34 end-7-store_cost))) from fact""")
    assert worst < 1e-9

def test_store_night_allocation_reconciles(con):
    total = 16 * 56 * 2300
    assert sql(con, "select sum(night_store_cost) from store_nights") == pytest.approx(total)
    allocated = sql(con, "select sum(store_cost) from fact")
    idle = sql(con, "select sum(night_store_cost) from store_nights where orders=0") or 0
    assert allocated + float(idle) == pytest.approx(total)

def test_idle_store_night_is_charged():
    sn = pd.DataFrame({"orders": [0, 3], "city": ["Mumbai"] * 2, "week": [9, 9], "order_date": [1, 1], "night_store_cost": [2300.0, 2300.0]})
    args = (["Mumbai"], (9, 16), (0, 2), (0, 23), ["control", "free_delivery"], ["night"])
    assert m.idle_store_cost(sn, *args) == 2300.0

def test_experiment_metric_counts_zero_order_users():
    orders = pd.DataFrame({"customer_id": ["a", "a"], "order_id": [1, 2], "contribution_margin": [5.0, 5.0]})
    users = pd.DataFrame({"customer_id": list("abcd"), "experiment_group": ["control"] * 2 + ["free_delivery"] * 2})
    out = m.experiment(orders, users).set_index("metric")
    assert out.control["Orders per assigned user"] == 1.0

def test_experiment_table_agrees_with_q12(con):
    r = pd.read_csv(OUT / "experiment_results.csv").set_index("metric")
    q12 = db.answers(con)["Q12"].set_index("experiment_group").night_orders_per_user
    row = r.loc["Night orders per assigned user (primary)"]
    assert row.control == pytest.approx(q12["control"], abs=1e-5)
    assert row.free_delivery == pytest.approx(q12["free_delivery"], abs=1e-5)

def test_dashboard_runs_and_filters_change_metrics():
    from streamlit.testing.v1 import AppTest
    app = AppTest.from_file(str(ROOT / "dashboard/app.py"), default_timeout=120).run()
    assert not app.exception
    before = app.metric[0].value
    app.sidebar.multiselect[0].set_value(["Mumbai"]).run()
    assert not app.exception and app.metric[0].value != before
    app.sidebar.multiselect[2].set_value(["night"]).run()
    assert not app.exception
