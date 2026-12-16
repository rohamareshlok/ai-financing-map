"""Find which private credit funds report loans to AI infrastructure companies.

Business development companies (BDCs) are US private credit funds that must file quarterly reports with
the SEC, including a list of every loan they hold. Their SEC file numbers start with "814-", which is how
this script tells them apart from other filers.

For each borrower name, the SEC's free full-text search lists the 2026 quarterly and annual reports that
mention it. Keeping only BDC filers gives a list of funds that mention the borrower, which for a BDC usually
means it is in the loan book. Confirming that, and reading the amount, needs each fund's full report.

Run:  python src/find_lenders.py
"""
import time

import duckdb
import pandas as pd

from config import DB_PATH, PROCESSED_DIR
from sec_client import SecClient

SEARCH_URL = "https://efts.sec.gov/LATEST/search-index"
WINDOW = ("2026-01-01", "2026-12-15")
FORMS = "10-K,10-Q"

# AI infrastructure borrowers: the data centre companies in our map, plus the main private ones
# that the Bank of England and IMF reports describe as funded by private credit.
BORROWERS = {
    "CoreWeave": '"CoreWeave"',
    "Applied Digital": '"Applied Digital"',
    "Core Scientific": '"Core Scientific"',
    "Crusoe": '"Crusoe Energy"',
    "Lambda": '"Lambda Labs"',
    "xAI": '"X.AI"',
    "Fluidstack": '"Fluidstack"',
    "TeraWulf": '"TeraWulf"',
    "Cipher Mining": '"Cipher Mining"',
    "Vantage Data Centers": '"Vantage Data Centers"',
    "Aligned Data Centers": '"Aligned Data Centers"',
    "Switch": '"Switch Ltd"',
    "DataBank": '"DataBank"',
    "Nebius": '"Nebius"',
}


def search(client, query):
    """All hits for one phrase, following the search's pages of 100."""
    hits, start = [], 0
    while True:
        r = client.get(f"{SEARCH_URL}?q={query}&dateRange=custom&startdt={WINDOW[0]}&enddt={WINDOW[1]}"
                       f"&forms={FORMS}&from={start}")
        page = r.json()["hits"]
        hits += page["hits"]
        start += 100
        if start >= page["total"]["value"] or not page["hits"]:
            return hits
        time.sleep(0.2)


def main():
    client = SecClient()
    rows = []
    for borrower, query in BORROWERS.items():
        hits = search(client, query)
        for h in hits:
            s = h["_source"]
            if not any(str(n).startswith("814-") for n in s.get("file_num") or []):
                continue  # not a BDC
            cik = int(s["ciks"][0])
            acc = s["adsh"]
            rows.append({"borrower": borrower, "fund": s["display_names"][0].split("  (")[0].strip(),
                         "fund_cik": cik, "form": s["form"], "filed": s["file_date"], "accession": acc,
                         "url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{h['_id'].split(':')[1]}"})
        n_funds = len({r["fund_cik"] for r in rows if r["borrower"] == borrower})
        print(f"{borrower:22} {len(hits):4} filings mention it, {n_funds:3} BDC funds")

    df = pd.DataFrame(rows).drop_duplicates()
    # One row per fund and borrower: the latest report that mentions it.
    latest = (df.sort_values("filed").groupby(["borrower", "fund_cik"]).tail(1)
                .sort_values(["borrower", "fund"]).reset_index(drop=True))
    with duckdb.connect(str(DB_PATH)) as con:
        con.execute("CREATE OR REPLACE TABLE lender_mentions AS SELECT * FROM latest")
    latest.to_csv(PROCESSED_DIR / "lender_mentions.csv", index=False)
    print(f"\n{len(latest)} fund-borrower pairs from {latest.fund_cik.nunique()} funds saved to lender_mentions.csv")


if __name__ == "__main__":
    main()
