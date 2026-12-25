import pandas as pd
import pytest
from src import clean

def frame(**cols):
    base = dict(order_id=["O1"], customer_id=["C1"], store_id=["S1"], rider_id=["R1"], city=["Mumbai"],
                created_at=["2026-10-01 01:00:00"], source_system=["app"], status=["DELIVERED"], gmv=[100.0],
                discount=[0.0], delivery_fee=[15.0], promo_code=[None], promised_minutes=[10],
                delivered_minutes=[9.0], is_test=[False])
    n = len(next(iter(cols.values()))) if cols else 1
    return pd.DataFrame({k: cols.get(k, v * n) for k, v in base.items()})

def test_timezone_crosses_midnight():
    out = clean.to_ist(pd.Series(["2026-09-27T18:30:00Z", "2026-09-28 00:00:00"]))
    assert out[0] == out[1] == pd.Timestamp("2026-09-28 00:00:00")

def test_night_boundaries():
    t = pd.Series(pd.to_datetime(["2026-10-01 00:00:00", "2026-10-01 03:59:59", "2026-10-01 04:00:00", "2026-10-01 23:59:59"]))
    assert clean.is_night(t).tolist() == [True, True, False, False]

def test_city_mapping_and_unknown():
    assert clean.map_city(pd.Series(["BLR", "Bombay", "Gurgaon", "hyderabad "])).tolist() == ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
    with pytest.raises(ValueError):
        clean.map_city(pd.Series(["Pune"]))

def test_dedup_mirrored_record_keeps_app_copy():
    raw = frame(order_id=["O1", "O1"], source_system=["legacy_pos", "app"],
                created_at=["2026-09-30T19:30:00Z", "2026-10-01 01:00:00"], city=["bombay", "Mumbai"])
    kept, removed = clean.deduplicate(clean.normalise(raw))
    assert kept.source_system.tolist() == ["app"] and len(removed) == 1

def test_dedup_refuses_conflicts():
    with pytest.raises(ValueError):
        clean.deduplicate(clean.normalise(frame(order_id=["O1", "O1"], gmv=[100.0, 101.0])))

def test_refund_links_to_original():
    orders, refunds = clean.link_refunds(frame(order_id=["O1", "O1-R"], status=["DELIVERED", "REFUNDED"], gmv=[100.0, -40.0]))
    assert orders.refund_amount.tolist() == [40.0] and refunds.original_order_id.tolist() == ["O1"]

def test_orphan_refund_fails():
    with pytest.raises(ValueError):
        clean.link_refunds(frame(order_id=["O9-R"], status=["REFUNDED"], gmv=[-1.0]))
