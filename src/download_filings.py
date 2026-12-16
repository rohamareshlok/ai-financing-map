"""Download the main document of every filing in the manifest (needs your SEC contact in .env).

Already-downloaded files are skipped, so it is safe to rerun.

Run:  <venv python> src/download_filings.py
"""
import sys

import duckdb

from config import DB_PATH, RAW_DIR, SEC_USER_AGENT
from sec_client import SecClient

FILINGS_DIR = RAW_DIR / "filings"


def local_path(ticker, accession, document):
    return FILINGS_DIR / ticker / f"{accession}_{document.replace('/', '_')}"


def main():
    if "@" not in SEC_USER_AGENT:
        sys.exit("Stopped: the SEC needs a contact email. Copy .env.example to .env and set SEC_USER_AGENT, "
                 'e.g. SEC_USER_AGENT="Your Name your.email@example.com".')
    with duckdb.connect(str(DB_PATH), read_only=True) as con:
        manifest = con.execute("SELECT ticker, accession, document, url FROM filings ORDER BY ticker, filed").df()

    sec = SecClient()
    got = skipped = failed = 0
    for row in manifest.itertuples():
        path = local_path(row.ticker, row.accession, row.document)
        if path.exists() and path.stat().st_size > 0:
            skipped += 1
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            path.write_bytes(sec.get(row.url).content)
            got += 1
            print(f"{row.ticker:5} {row.accession}  {path.stat().st_size / 1e6:5.1f} MB")
        except Exception as e:  # keep going; report at the end
            failed += 1
            print(f"{row.ticker:5} {row.accession}  FAILED: {e}")
    print(f"\nDownloaded {got}, already had {skipped}, failed {failed}. Files: {FILINGS_DIR}")


if __name__ == "__main__":
    main()
