"""Print every question's SQL and result:  python -m src.run_sql"""
from . import db
con = db.connect()
for name, sql in db.queries().items():
    print(f"\n=== {name} ===\n{sql}\n")
    print(con.execute(sql).df().to_string(index=False))
