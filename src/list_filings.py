"""List the filings in scope for every company and save them as a manifest (works without a contact email).

In scope: annual and quarterly reports, plus 8-Ks reporting a major new agreement (item 1.01),
a new debt obligation (2.03) or an event that speeds up an existing one (2.04).

Run:  <venv python> src/list_filings.py
"""
import duckdb
import pandas as pd

from config import COMPANIES, DB_PATH, PROCESSED_DIR
from sec_client import SecClient

START, END = "2026-01-01", "2026-12-31"  # snapshot window (see PLAN.md)
REPORTS = {"10-K", "10-Q", "10-K/A", "10-Q/A"}
DEAL_ITEMS = {"1.01", "2.03", "2.04"}


def in_scope(form, items):
    if form in REPORTS:
        return True
    return form in ("8-K", "8-K/A") and bool(DEAL_ITEMS & set(filter(None, items.split(","))))


def main():
    sec = SecClient()
    rows = []
    for ticker, info in COMPANIES.items():
        recent = sec.get_json(f"https://data.sec.gov/submissions/CIK{info['cik']:010d}.json")["filings"]["recent"]
        for i, form in enumerate(recent["form"]):
            date, items = recent["filingDate"][i], recent["items"][i] or ""
            if not (START <= date <= END and in_scope(form, items)):
                continue
            accession = recent["accessionNumber"][i]
            doc = recent["primaryDocument"][i]
            rows.append({
                "ticker": ticker, "company": info["name"], "cik": info["cik"], "form": form,
                "filed": date, "period": recent["reportDate"][i] or None, "items": items or None,
                "accession": accession, "document": doc, "size_mb": round(recent["size"][i] / 1e6, 2),
                "url": f"https://www.sec.gov/Archives/edgar/data/{info['cik']}/{accession.replace('-', '')}/{doc}",
            })
    manifest = pd.DataFrame(rows).sort_values(["ticker", "filed"])
    with duckdb.connect(str(DB_PATH)) as con:
        con.execute("CREATE OR REPLACE TABLE filings AS SELECT * FROM manifest")
    manifest.to_csv(PROCESSED_DIR / "filings_manifest.csv", index=False)

    summary = manifest.assign(kind=manifest.form.str.replace("/A", "", regex=False)).pivot_table(
        index="ticker", columns="kind", values="accession", aggfunc="count", fill_value=0).reindex(list(COMPANIES))
    print(summary.to_string())
    print(f"\n{len(manifest)} filings in scope, {manifest.size_mb.sum():,.0f} MB in total (whole submissions; "
          "the main documents downloaded are smaller).")


if __name__ == "__main__":
    main()
