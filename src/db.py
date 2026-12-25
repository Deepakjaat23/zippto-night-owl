import re
import duckdb
from .config import ROOT, PROCESSED

def connect():
    con = duckdb.connect()
    con.execute((ROOT / "sql/01_views.sql").read_text().replace("{P}", PROCESSED.as_posix()))
    return con

def queries():
    text = (ROOT / "sql/02_answers.sql").read_text()
    parts = re.split(r"^-- name: (\w+)\n", text, flags=re.M)[1:]
    return {parts[i]: parts[i + 1].strip() for i in range(0, len(parts), 2)}

def answers(con):
    return {name: con.execute(sql).df() for name, sql in queries().items()}
