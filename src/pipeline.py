"""Run everything from the raw ZIP:  python -m src.pipeline"""
import pandas as pd
from . import clean, db, validate, experiment, extras, report
from .config import *

def main():
    FIG.mkdir(parents=True, exist_ok=True)
    print("1/5 cleaning"); clean.run()
    print("2/5 SQL answers"); con = db.connect(); ans = db.answers(con)
    check = validate.compare(ans); check.to_csv(OUT / "sql_vs_python.csv", index=False)
    if not check.match.all():
        raise SystemExit("SQL and pandas disagree:\n" + check.to_string())
    for q, df in ans.items():
        df.to_csv(OUT / f"{q}.csv", index=False)
    for table in ["fact", "store_nights"]:
        con.execute(f"COPY {table} TO '{(PROCESSED / table).as_posix()}.parquet' (FORMAT parquet, COMPRESSION zstd)")
    print("3/5 experiment"); exp = experiment.run(con)
    print("4/5 economics, scenarios, forecast")
    u = exp[-1]; city = extras.economics(con, "city")
    x = dict(city=city, store=extras.economics(con, "store_id"), hourly=extras.hourly(con),
             scen=extras.scenarios(u, con), cons=extras.consolidation(u, con, city))
    x["link"], x["link_fit"] = extras.day_night_link(u)
    x["daily"], x["scores"], x["model"], x["future"] = extras.forecast(con)
    x["refund"] = con.execute("""SELECT day_part, avg(contribution_margin) AS base,
        avg(contribution_margin - 0.22*refund_amount) AS lose_margin_on_refunded_gmv,
        avg(contribution_margin - refund_amount) AS refund_full_cost
        FROM fact WHERE since_launch GROUP BY 1 ORDER BY 1""").df()
    for k, v in x.items():
        if isinstance(v, pd.DataFrame):
            v.to_csv(OUT / f"{k}.csv", index=False)
    print("5/5 report"); report.build(ans, exp, x, check)
    print("done")

if __name__ == "__main__":
    main()
