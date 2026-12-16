"""Pull the published totals (contracted revenue, debt, guarantees, purchase commitments, size measures)
for the companies in scope, keep the source filing for every figure, and store them in DuckDB.

The SEC's structured data API holds only standard (US GAAP) tags. Company-specific tags, and who each
commitment is with, are not in it: the AI reading step covers those.

Run:  <venv python> src/pull_totals.py
"""
import json
from datetime import date

import duckdb
import pandas as pd

from config import COMPANIES, DB_PATH, PROCESSED_DIR, RAW_DIR
from sec_client import SecClient

# Friendly name -> candidate definitions in order of preference. A candidate with several tags is their
# sum at the same date. The most recent candidate wins; preference order only breaks ties, because
# companies switch tags between filings and the first tag can be years old.
MEASURES = {
    "contracted_future_revenue": [["RevenueRemainingPerformanceObligation"]],
    "debt": [["LongTermDebt"], ["DebtLongtermAndShorttermCombinedAmount"],
             ["LongTermDebtNoncurrent", "LongTermDebtCurrent"], ["LongTermDebtNoncurrent"],
             ["LongTermNotesPayable", "NotesPayableCurrent"], ["LongTermNotesPayable"]],
    "guarantees_max_exposure": [["GuaranteeObligationsMaximumExposure"]],
    "purchase_obligations": [["PurchaseObligation"], ["UnrecordedUnconditionalPurchaseObligationBalanceSheetAmount"]],
    "cash": [["CashAndCashEquivalentsAtCarryingValue"]],
    "equity": [["StockholdersEquity"], ["StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"]],
    "revenue_annual": [["RevenueFromContractWithCustomerExcludingAssessedTax"], ["Revenues"]],
    "operating_cash_flow_annual": [["NetCashProvidedByUsedInOperatingActivities"]],
    "capex_annual": [["PaymentsToAcquirePropertyPlantAndEquipment"], ["PaymentsToAcquireProductiveAssets"]],
}
ALL_TAGS = {tag for cands in MEASURES.values() for cand in cands for tag in cand}
FLOW_MEASURES = {m for m in MEASURES if m.endswith("_annual")}
ANNUAL_DAYS = (330, 400)
FORMS = {"10-K", "10-Q", "10-K/A", "10-Q/A"}
SINCE = "2023-01-01"


def facts_to_rows(ticker, info, facts):
    rows = []
    for taxonomy, concepts in facts.get("facts", {}).items():
        for concept, body in concepts.items():
            if concept not in ALL_TAGS:
                continue
            for unit, points in body.get("units", {}).items():
                for p in points:
                    if p.get("form") not in FORMS or p.get("end", "") < SINCE:
                        continue
                    rows.append({
                        "ticker": ticker, "company": info["name"], "group": info["group"],
                        "taxonomy": taxonomy, "concept": concept, "label": body.get("label"),
                        "unit": unit, "value": p["val"], "start": p.get("start"), "end": p["end"],
                        "fy": p.get("fy"), "fp": p.get("fp"), "form": p["form"], "filed": p["filed"],
                        "accession": p["accn"],
                    })
    return rows


def candidate_latest(g, tags, flow):
    """Latest date at which every tag in the candidate has a value; returns the summed figure."""
    series = []
    for tag in tags:
        s = g[g.concept == tag]
        if flow:  # fiscal-year figures from annual reports only, so companies are comparable
            days = (pd.to_datetime(s.end) - pd.to_datetime(s.start)).dt.days
            s = s[s.start.notna() & s.form.str.startswith("10-K") & days.between(*ANNUAL_DAYS)]
        else:
            s = s[s.start.isna()]
        series.append(s.sort_values("filed").drop_duplicates("end", keep="last").set_index("end"))
    common = set.intersection(*(set(s.index) for s in series)) if series else set()
    if not common:
        return None
    end = max(common)
    rows = [s.loc[end] for s in series]
    return {"end": end, "value": sum(r.value for r in rows), "filed": max(r.filed for r in rows),
            "form": rows[0].form, "accession": rows[0].accession, "concept": "+".join(tags)}


def latest_per_measure(df):
    out = []
    usd = df[df.unit == "USD"]
    latest_period = usd.groupby("ticker").end.max()
    for ticker, g in usd.groupby("ticker"):
        info = COMPANIES[ticker]
        for measure, candidates in MEASURES.items():
            found = [c for c in (candidate_latest(g, tags, measure in FLOW_MEASURES) for tags in candidates) if c]
            if not found:
                continue
            best = max(found, key=lambda c: c["end"])  # ties keep the earlier (preferred) candidate
            out.append({"ticker": ticker, "company": info["name"], "group": info["group"], "measure": measure,
                        "value_bn": round(best["value"] / 1e9, 2), "as_of": best["end"],
                        "older_than_latest_filing": measure not in FLOW_MEASURES and best["end"] < latest_period[ticker],
                        "concept": best["concept"], "form": best["form"], "filed": best["filed"],
                        "accession": best["accession"]})
    return pd.DataFrame(out)


def main():
    sec = SecClient()
    rows = []
    for ticker, info in COMPANIES.items():
        facts = sec.company_facts(info["cik"])
        (RAW_DIR / "companyfacts").mkdir(exist_ok=True)
        (RAW_DIR / "companyfacts" / f"{ticker}_{date.today()}.json").write_text(json.dumps(facts))
        print(f"{ticker:5} {facts.get('entityName')}")
        rows += facts_to_rows(ticker, info, facts)

    facts_df = pd.DataFrame(rows)
    # The same figure is repeated in later filings; keep the most recently filed version.
    facts_df = (facts_df.sort_values("filed")
                .drop_duplicates(["ticker", "taxonomy", "concept", "unit", "start", "end"], keep="last"))
    latest = latest_per_measure(facts_df)

    with duckdb.connect(str(DB_PATH)) as con:
        con.execute("DROP TABLE IF EXISTS custom_commitment_tags")
        con.execute("CREATE OR REPLACE TABLE facts AS SELECT * FROM facts_df")
        con.execute("CREATE OR REPLACE TABLE totals_latest AS SELECT * FROM latest")
    latest.to_csv(PROCESSED_DIR / "totals_latest.csv", index=False)
    stale_file = PROCESSED_DIR / "custom_commitment_tags_to_review.csv"
    stale_file.unlink(missing_ok=True)

    wide = latest.pivot(index="ticker", columns="measure", values="value_bn").reindex(list(COMPANIES))
    pd.set_option("display.width", 220)
    print(f"\nLatest published figures, $bn ({len(facts_df):,} facts stored):\n")
    print(wide.to_string())
    old = latest[latest.older_than_latest_filing]
    print(f"\nFigures not repeated in the company's latest filing ({len(old)}), so treat with care:")
    print(old[["ticker", "measure", "value_bn", "as_of", "concept"]].to_string(index=False))
    print(f"\nDatabase: {DB_PATH}")


if __name__ == "__main__":
    main()
