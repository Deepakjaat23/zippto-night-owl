"""Business constants in one place, so every number can be traced."""
from pathlib import Path
import json, zipfile

ROOT = Path(__file__).resolve().parents[1]
ZIP_PATH = ROOT / "data/raw/zippto_night_owl_v1_1.zip"
PROCESSED = ROOT / "data/processed"
OUT = ROOT / "reports/outputs"
FIG = ROOT / "reports/figures"

START = "2026-08-03"       # first day of week 1
LAUNCH = "2026-09-28"      # 00:00 IST, first night of week 9
END = "2026-11-22"         # last day of week 16
NIGHT_END_HOUR = 4         # night = 00:00 <= t < 04:00 IST
SEED = 42

CITY_MAP = {"bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
            "mumbai": "Mumbai", "bombay": "Mumbai",
            "gurugram": "Gurugram", "gurgaon": "Gurugram",
            "hyderabad": "Hyderabad", "hyd": "Hyderabad"}

def read_member(name):
    """Return an open file handle for one file inside the dataset ZIP."""
    return zipfile.ZipFile(ZIP_PATH).open(name)

def cost_sheet():
    return json.load(read_member("cost_sheet.json"))
