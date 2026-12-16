"""Shared settings: where data lives, how we identify ourselves to the SEC, and which companies are in scope."""
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

PROJECT_DIR = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_DIR / ".env")

# Raw downloads and the database live outside OneDrive (large files, many writes).
DATA_DIR = Path(os.getenv("DATA_DIR", Path.home() / "ai-financing-data"))
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
DB_PATH = DATA_DIR / "db" / "ai_financing.duckdb"
for d in (RAW_DIR, PROCESSED_DIR, DB_PATH.parent):
    d.mkdir(parents=True, exist_ok=True)

# The SEC asks automated clients to declare who they are, e.g. "Jane Smith jane@example.com".
# The owner of this project sets it in .env. Without it, the structured data API still works,
# but filing documents on www.sec.gov are refused.
SEC_USER_AGENT = os.getenv("SEC_USER_AGENT", "").strip().strip('"')
# The template's example contact counts as not set: the SEC asks for a real one.
if not SEC_USER_AGENT or "example.com" in SEC_USER_AGENT or "Your Name" in SEC_USER_AGENT:
    SEC_USER_AGENT = "AIFinancingMap/0.1 student-research-project"
    print("Note: SEC_USER_AGENT is not set in .env, using a generic name. "
          "Document downloads will need your own contact details.", file=sys.stderr)

# The 11 public companies in the first version. CIK = the SEC's company ID.
COMPANIES = {
    "MSFT": {"name": "Microsoft", "cik": 789019, "group": "Big tech"},
    "AMZN": {"name": "Amazon", "cik": 1018724, "group": "Big tech"},
    "GOOGL": {"name": "Alphabet", "cik": 1652044, "group": "Big tech"},
    "META": {"name": "Meta", "cik": 1326801, "group": "Big tech"},
    "ORCL": {"name": "Oracle", "cik": 1341439, "group": "Big tech"},
    "NVDA": {"name": "Nvidia", "cik": 1045810, "group": "Chipmaker"},
    "AMD": {"name": "AMD", "cik": 2488, "group": "Chipmaker"},
    "AVGO": {"name": "Broadcom", "cik": 1730168, "group": "Chipmaker"},
    "CRWV": {"name": "CoreWeave", "cik": 1769628, "group": "Data centre"},
    "APLD": {"name": "Applied Digital", "cik": 1144879, "group": "Data centre"},
    "CORZ": {"name": "Core Scientific", "cik": 1839341, "group": "Data centre"},
}
