"""Raw ZIP -> cleaned tables + audit trail."""
import numpy as np
import pandas as pd
from .config import *

def to_ist(created_at: pd.Series) -> pd.Series:
    """Strings ending in Z are UTC (+05:30 to get IST); the rest are already IST."""
    is_utc = created_at.str.endswith("Z")
    ts = pd.to_datetime(created_at.str.rstrip("Z"), format="ISO8601")
    return ts + pd.to_timedelta(np.where(is_utc, 330, 0), unit="m")

def map_city(city: pd.Series) -> pd.Series:
    out = city.str.strip().str.lower().map(CITY_MAP)
    if out.isna().any():
        raise ValueError(f"Unmapped city spellings: {sorted(city[out.isna()].unique())}")
    return out

def is_night(ts: pd.Series) -> pd.Series:
    return ts.dt.hour < NIGHT_END_HOUR

def normalise(raw: pd.DataFrame) -> pd.DataFrame:
    df = raw.copy()
    df["raw_row"] = np.arange(2, len(df) + 2)          # line number in orders.csv
    df["is_utc"] = df.created_at.str.endswith("Z")
    df["created_ist"] = to_ist(df.created_at)
    df["city_raw"] = df.city
    df["city"] = map_city(df.city)
    return df

BUSINESS_COLS = ["order_id", "customer_id", "store_id", "rider_id", "city", "created_ist", "status",
                 "gmv", "discount", "delivery_fee", "promo_code", "promised_minutes",
                 "delivered_minutes", "is_test"]

def deduplicate(df: pd.DataFrame):
    """One row per order_id. Canonical = app source, then already-clean city spelling,
    then earliest file line. Stops if copies disagree on any business field."""
    repeated = df[df.order_id.duplicated(keep=False)]
    variants = repeated[BUSINESS_COLS].drop_duplicates()
    conflicts = variants.order_id[variants.order_id.duplicated()].unique()
    if len(conflicts):
        raise ValueError(f"{len(conflicts)} order IDs have conflicting copies; review them first")
    ranked = df.assign(_src=(df.source_system != "app").astype(int),
                       _city=(df.city_raw != df.city).astype(int)
                       ).sort_values(["order_id", "_src", "_city", "raw_row"])
    keep = ~ranked.order_id.duplicated()
    clean = ranked[keep].drop(columns=["_src", "_city"]).sort_values("raw_row")
    removed = ranked[~keep].drop(columns=["_src", "_city"])
    kept_row = clean.set_index("order_id").raw_row
    removed = removed.assign(kept_raw_row=removed.order_id.map(kept_row))
    return clean, removed

def link_refunds(clean: pd.DataFrame):
    """Refund ID = original order_id + '-R'."""
    ref = clean[clean.status == "REFUNDED"].copy()
    ref["original_order_id"] = ref.order_id.str.replace(r"-R$", "", regex=True)
    orders = clean[clean.status != "REFUNDED"]
    orphan = ~ref.original_order_id.isin(orders.order_id[orders.status == "DELIVERED"])
    if orphan.any():
        raise ValueError(f"{orphan.sum()} refunds do not link to a delivered order")
    amount = (-ref.gmv).groupby(ref.original_order_id).sum()
    orders = orders.assign(refund_amount=orders.order_id.map(amount).fillna(0.0))
    return orders, ref

def load_raw():
    dtypes = {"order_id": str, "customer_id": str, "created_at": str, "city": str, "promo_code": str}
    return pd.read_csv(read_member("orders.csv"), dtype=dtypes)

def run():
    PROCESSED.mkdir(parents=True, exist_ok=True); OUT.mkdir(parents=True, exist_ok=True)
    raw = load_raw()
    customers = pd.read_csv(read_member("customers.csv"))
    stores = pd.read_csv(read_member("stores.csv"))
    riders = pd.read_csv(read_member("riders.csv"))
    assign = pd.read_csv(read_member("experiment_assignment.csv"))
    for table, key in [(customers, "customer_id"), (stores, "store_id"),
                       (riders, "rider_id"), (assign, "customer_id")]:
        assert table[key].is_unique and table.notna().all().all(), f"bad dimension {key}"

    norm = normalise(raw)
    canon, removed = deduplicate(norm)
    tests = canon[canon.is_test]
    real = canon[~canon.is_test]
    orders, refunds = link_refunds(real)

    for col, dim in [("customer_id", customers), ("store_id", stores), ("rider_id", riders),
                     ("customer_id", assign)]:
        assert orders[col].isin(dim[col]).all(), f"orders have unknown {col}"
    city_check = orders.merge(stores[["store_id", "city"]], on="store_id", suffixes=("", "_store"))
    assert (city_check.city == city_check.city_store).all(), "order city differs from store city"

    orders = orders.merge(assign[["customer_id", "experiment_group"]], on="customer_id", how="left")
    cols = ["order_id", "customer_id", "store_id", "rider_id", "city", "created_ist", "status",
            "source_system", "experiment_group", "gmv", "discount", "delivery_fee",
            "promo_code", "promised_minutes", "delivered_minutes", "refund_amount"]
    orders[cols].to_parquet(PROCESSED / "orders_clean.parquet", index=False)
    stores.to_parquet(PROCESSED / "stores.parquet", index=False)
    customers.to_parquet(PROCESSED / "customers.parquet", index=False)
    assign.to_parquet(PROCESSED / "assignment.parquet", index=False)
    pd.read_csv(read_member("cost_rider_by_hour.csv")).to_parquet(PROCESSED / "rider_cost.parquet", index=False)
    norm[["raw_row", "order_id", "created_at", "status", "is_test"]].to_parquet(PROCESSED / "raw_flags.parquet", index=False)

    removed[["raw_row", "kept_raw_row", "order_id", "source_system", "city_raw", "created_at"]
            ].to_csv(OUT / "dedup_audit.csv", index=False)
    missing = raw.isna().sum()
    issues = [
        ("Exact duplicate rows (all 15 raw columns equal)", int(raw.duplicated().sum()), "Subset of duplicate order-ID rows"),
        ("Extra rows with a repeated order_id", int(raw.order_id.duplicated().sum()), "Removed after IST and city normalisation"),
        ("UTC-stamped rows (end in Z)", int(norm.is_utc.sum()), "Converted to IST"),
        ("Rows with a non-canonical city spelling", int((norm.city_raw != norm.city).sum()), "Mapped to 4 cities"),
        ("Test rows (raw)", int(raw.is_test.sum()), "Excluded"),
        ("Cancelled rows (after dedup, non-test)", int((real.status == "CANCELLED").sum()), "Excluded from delivered analysis"),
        ("Refund rows (after dedup, non-test)", len(refunds), "Kept separate, linked to original"),
        ("Missing delivered_minutes (raw)", int(missing["delivered_minutes"]), "Expected for cancelled and refund rows"),
        ("Missing promo_code (raw)", int(missing["promo_code"]), "Means no promo"),
        ("Orphan refunds / unknown dimension keys", 0, "Asserted in code"),
    ]
    pd.DataFrame(issues, columns=["issue", "rows", "treatment"]).to_csv(OUT / "quality_issues.csv", index=False)
    steps = [("Raw rows", len(raw)), ("Less duplicate order rows", -len(removed)),
             ("Less test orders", -len(tests)), ("Less refund rows (moved to refund table)", -len(refunds)),
             ("Less cancelled orders", -int((orders.status == "CANCELLED").sum())),
             ("Cleaned delivered orders", int((orders.status == "DELIVERED").sum()))]
    assert sum(v for _, v in steps[:-1]) == steps[-1][1]
    pd.DataFrame(steps, columns=["step", "rows"]).to_csv(OUT / "reconciliation.csv", index=False)
    return orders

if __name__ == "__main__":
    run()
