"""Turn the checked financing links into a network of who is exposed to whom, and measure how much of it
the filings actually name.

An edge A -> B means "A loses money if B fails to pay". For example, a bank that lends to CoreWeave gets
the edge Bank -> CoreWeave, and a landlord gets Landlord -> Tenant.

Outputs (in the processed folder and the database):
  network_nodes.csv, network_edges.csv  for the dashboard or Power BI
  coverage.csv                          how much of each kind of commitment has a named counterparty

Run:  python src/build_network.py
"""
import re

import duckdb
import networkx as nx
import pandas as pd

from config import COMPANIES, DB_PATH, PROCESSED_DIR
from quotes import quote_in_source
from sections import TEXT_DIR

EUR_USD = 1.15  # assumption for the one euro bond; stated in the README and the note

# Ordered rules: the first pattern that matches the counterparty text gives the node name and its kind.
NODE_RULES = [
    (r"^OpenAI", "OpenAI", "AI lab"),
    (r"^Anthropic", "Anthropic", "AI lab"),
    (r"Crux AI", "Crux AI (Alphabet-Blackstone venture)", "AI venture"),
    (r"Jane Street", "Jane Street", "Other customer"),
    (r"^Blackstone", "Blackstone", "Private capital"),
    (r"SB Energy", "SB Energy", "Data centre developer"),
    (r"Babcock|Base Electron", "Base Electron", "Energy developer"),
    (r"Ekso|ChronoScale", "ChronoScale", "Other company"),
    (r"Texas Capital", "Texas Capital Bank", "Bank"),
    (r"^MUFG Bank", "Bank lenders (agent: MUFG)", "Bank"),
    (r"^Morgan Stanley|agent Morgan Stanley", "Bank lenders (agent: Morgan Stanley)", "Bank"),
    (r"^JPMorgan|agent JPMorgan", "Bank lenders (agent: JPMorgan)", "Bank"),
    (r"^Citibank", "Bank lenders (agent: Citibank)", "Bank"),
    (r"^Option counterparties", "Banks (capped call counterparties)", "Bank"),
    (r"^Meta's Louisiana", "Meta data centre ventures (80% partners unnamed)", "Data centre developer"),
    (r"^Meta Platforms|^Meta$", "Meta", "Big tech"),
    (r"^Oracle$", "Oracle", "Big tech"),
    (r"^CoreWeave(,|$)|^DDTL", "CoreWeave", "Data centre"),
    (r"^AMD$", "AMD", "Chipmaker"),
    (r"[Bb]ond|[Bb]ondholders|[Cc]ommercial paper investors|^Holders of", "Bond and note investors (unnamed)", "Bond market"),
    (r"^Public equity investors", "Public equity investors", "Equity market"),
    (r"preferred equity investors", "Preferred equity investors (unnamed)", "Private capital"),
    (r"^Financial partner|^Special purpose vehicle of unnamed financial", "Unnamed financial partner (Broadcom racks)", "Private capital"),
    (r"Broadcom's AI rack customer|unnamed customer's AI rack", "Unnamed AI lab customer (Broadcom)", "AI lab"),
    (r"^Unnamed CoreWeave customer", "Unnamed CoreWeave customers", "Unnamed"),
    (r"landlords|^A data centre service provider|^Data centre (and|landlords)", "Unnamed data centre landlords", "Unnamed"),
    (r"(?i)suppliers|^Construction|^Chip and component|^Infrastructure, energy", "Unnamed suppliers", "Unnamed"),
    (r"cloud service provider|^Cloud service providers|^Neoclouds|^A cloud service|^Third-party cloud", "Unnamed cloud and neocloud providers", "Unnamed"),
    (r"^Third-party data centre providers|^Future data centre|^Neocloud partners|^Two special-purpose|^Energy counterparties|^Buyers of Alphabet", "Unnamed backstop beneficiaries", "Unnamed"),
    (r"^AMD commercial partners", "Unnamed AMD partners", "Unnamed"),
    (r"(?i)lenders|^Revolving credit|^Supplier financing|^Original equipment", "Unnamed lenders", "Unnamed"),
    (r"[Cc]ustomers|top five|largest", "Unnamed customers", "Unnamed"),
    (r"^A private company|^Privately held|^Investee|^AI infrastructure financiers|development entities|^Seller", "Unnamed investees", "Unnamed"),
]

# A few guarantees name the protected party, not the party whose default triggers payment.
# For the exposure edge we want the party whose default matters, as stated in the same filing.
RISK_OVERRIDES = {
    "cumulatively capped at $105 billion": ("OpenAI", "AI lab"),  # Nvidia pays if OpenAI defaults on the leases
    "anticipated total contract price of approximately $2.4 billion": ("Base Electron", "Energy developer"),
    "is approximately $43 billion": ("Unnamed AI lab customer (Broadcom)", "AI lab"),  # Broadcom pays if its
    "was approximately $29 billion": ("Unnamed AI lab customer (Broadcom)", "AI lab"),  # rack customer defaults
}

# Corrections from the review of a random 30-link sample (processed/review_claude_30.csv). Claude's extraction
# in links_accepted.csv stays as it was. Each fix says why, and a fix that rests on a fact names the filing and
# the exact sentence, which is checked like any other quote. A "repaid" link is kept in the evidence but no
# longer counts as an exposure.
REPAID_MAY_2026 = ("0001839341-26-000030", "On May 6, 2026, we repaid in full all outstanding borrowings under the "
                   "Term Loan Facility")
AMD_CLOUD_ROW = ("0000002488-26-000191", "Cloud compute | | $ | 96 | | | $ | 1,419 | | | $ | 1,557 | | | $ | 1,518 | | | "
                 "$ | 943 | | | $ | 642 | | | $ | 6,175")
REVIEW_FIXES = {
    "0001628280-26-015622-c1-1": {"status": "repaid", "why": "Repaid in full on 6 May 2026, so no longer an exposure",
                                  "evidence": REPAID_MAY_2026},
    "0001628280-26-020327-c1-1": {"status": "repaid", "why": "Repaid in full on 6 May 2026, so no longer an exposure",
                                  "evidence": REPAID_MAY_2026},
    "0001193125-26-438017-c1-1": {"amount_usd_bn": 12.5, "why": "Amount worked out: 250m depositary shares x 1/20 "
                                  "share x $1,000 liquidation preference = $12.5bn",
                                  "evidence": ("0001193125-26-438017", "each representing a 1/20th interest in a share "
                                               "of 6.50% Series A Mandatory Convertible Preferred Stock, liquidation "
                                               "preference $1,000.00 per share")},
    "0000002488-26-000191-c1-2": {"exposed_party": "both", "why": "The landlords lose if AMD cannot pay; AMD loses if "
                                  "the partners it sublets to cannot pay"},
    # Found while reviewing the dashboard, not in the 30-link sample: the quote began mid-row and ran into the
    # next heading, so it read as if the $6.175bn were leases. The amount was right; the quote is now the whole row.
    "0000002488-26-000191-c1-3": {"quote": AMD_CLOUD_ROW[1], "why": "Quote widened to the whole table row: AMD's "
                                  "cloud compute commitments by year, in $ millions, totalling $6,175m",
                                  "evidence": AMD_CLOUD_ROW},
}


def apply_review_fixes(links):
    links = links.copy()
    links["status"], links["review_fix"] = "live", ""
    for link_id, fix in REVIEW_FIXES.items():
        i = links.index[links.link_id == link_id]
        if len(i) != 1:
            raise SystemExit(f"Review fix names a link that is not in the data: {link_id}")
        if "evidence" in fix:
            acc, sentence = fix["evidence"]
            if not quote_in_source(sentence, (TEXT_DIR / f"{acc}.txt").read_text(encoding="utf-8")):
                raise SystemExit(f"Evidence for the fix to {link_id} is not in filing {acc}")
        for field, value in fix.items():
            if field not in ("why", "evidence"):
                links.loc[i, field] = value
        links.loc[i, "review_fix"] = fix["why"]
    return links


FILER_KIND = {"Big tech": "Big tech", "Chipmaker": "Chipmaker", "Data centre": "Data centre"}
LANDLORD_FILERS = {"APLD", "CORZ"}
AGGREGATE = re.compile(r"remaining performance obligations|unsatisfied RPO|commitments not yet recognized|"
                       r"\$683 billion as of September|top five|three direct customers|Customer A", re.I)


def node_for(text):
    # Match on the name only: text in brackets is our own explanation (e.g. "OpenAI's share not stated").
    text = re.sub(r"\s*\([^)]*\)", "", text).strip()
    for pattern, name, kind in NODE_RULES:
        if re.search(pattern, text):
            return name, kind
    return f"Other: {text[:40]}", "Other"


def amount_bn(row):
    if pd.notna(row.amount_usd_bn):
        return float(row.amount_usd_bn)
    if isinstance(row.amount_text, str) and row.amount_text.startswith("€"):
        return float(re.sub(r"[^\d.]", "", row.amount_text)) / 1000 * EUR_USD
    return None


def edge_for(row, filer, cp):
    """(exposed party, party whose failure causes the loss) or None."""
    t = row.link_type
    if t in ("customer_commitment", "revenue_concentration", "lending", "equity_investment_made", "guarantee_given"):
        return filer, cp
    if t in ("borrowing", "purchase_commitment", "equity_investment_received"):
        return cp, filer
    if t == "lease":
        return (filer, cp) if row.ticker in LANDLORD_FILERS else (cp, filer)
    if t == "other":
        return {"filer": (filer, cp), "counterparty": (cp, filer)}.get(row.exposed_party)
    return None  # guarantee_received: protection, not a new exposure


def main():
    links = apply_review_fixes(pd.read_csv(PROCESSED_DIR / "links_accepted.csv"))
    names = {t: c["name"] for t, c in COMPANIES.items()}
    kinds = {c["name"]: FILER_KIND[c["group"]] for c in COMPANIES.values()}

    rows = []
    for r in links.itertuples():
        filer = names[r.ticker]
        cp, cp_kind = node_for(r.counterparty)
        for key, (risk, risk_kind) in RISK_OVERRIDES.items():
            if key in r.quote:
                cp, cp_kind = risk, risk_kind
        if cp in kinds:
            cp_kind = kinds[cp]
        edge = edge_for(r, filer, cp) if r.status == "live" else None
        rows.append({"link_id": r.link_id, "ticker": r.ticker, "filer": filer, "counterparty_node": cp,
                     "counterparty_kind": cp_kind, "named": bool(r.counterparty_named) and cp_kind != "Unnamed",
                     "link_type": r.link_type, "amount_bn": amount_bn(r), "is_aggregate": bool(AGGREGATE.search(r.quote)),
                     "exposed": edge[0] if edge else None, "risk_source": edge[1] if edge else None,
                     "filed": r.filed, "quote": r.quote, "url": r.url, "status": r.status, "review_fix": r.review_fix})
    e = pd.DataFrame(rows)

    # Nodes: every filer and counterparty, with its kind.
    node_kind = {**kinds, **dict(zip(e.counterparty_node, e.counterparty_kind))}
    nodes = pd.DataFrame(sorted(node_kind.items()), columns=["node", "kind"])

    # Network of exposures (aggregates left out: they double count the named links inside them).
    g = nx.DiGraph()
    for x in e[e.exposed.notna() & ~e.is_aggregate & (e.exposed != e.risk_source)].itertuples():
        w = 0.0 if pd.isna(x.amount_bn) or x.link_type == "revenue_concentration" else float(x.amount_bn)
        if g.has_edge(x.exposed, x.risk_source):
            g[x.exposed][x.risk_source]["amount_bn"] += w
            g[x.exposed][x.risk_source]["links"] += 1
        else:
            g.add_edge(x.exposed, x.risk_source, amount_bn=w, links=1)
    nodes["exposure_out_bn"] = nodes.node.map(lambda n: sum(d["amount_bn"] for *_, d in g.out_edges(n, data=True)) if n in g else 0)
    nodes["exposure_in_bn"] = nodes.node.map(lambda n: sum(d["amount_bn"] for *_, d in g.in_edges(n, data=True)) if n in g else 0)
    nodes["connections"] = nodes.node.map(lambda n: g.degree(n) if n in g else 0)
    btw = nx.betweenness_centrality(g.to_undirected())
    nodes["betweenness"] = nodes.node.map(lambda n: round(btw.get(n, 0.0), 3))
    edges = pd.DataFrame([{"exposed": a, "risk_source": b, **d} for a, b, d in g.edges(data=True)])

    coverage = build_coverage(e)
    with duckdb.connect(str(DB_PATH)) as con:
        for name, df in [("network_links", e), ("network_nodes", nodes), ("network_edges", edges), ("coverage", coverage)]:
            con.register("df", df)
            con.execute(f"CREATE OR REPLACE TABLE {name} AS SELECT * FROM df")
            con.unregister("df")
    e.to_csv(PROCESSED_DIR / "network_links.csv", index=False)
    nodes.to_csv(PROCESSED_DIR / "network_nodes.csv", index=False)
    edges.to_csv(PROCESSED_DIR / "network_edges.csv", index=False)
    coverage.to_csv(PROCESSED_DIR / "coverage.csv", index=False)

    print(f"{len(nodes)} nodes, {g.number_of_edges()} exposure edges from {len(e)} links\n")
    print("Most connected:", ", ".join(nodes.sort_values("betweenness", ascending=False).node.head(6)))
    print("\nHow much has a named counterparty ($bn):")
    print(coverage.to_string(index=False))


def build_coverage(e):
    """For each kind of commitment: the total found, and the part whose counterparty is named."""
    out = []
    e = e[e.status == "live"]
    # Customer backlogs: named customer commitments as a share of each company's reported total.
    for ticker, g in e[e.link_type == "customer_commitment"].groupby("ticker"):
        total = g[g.is_aggregate].amount_bn.sum()
        if total:
            named = g[~g.is_aggregate & g.named].amount_bn.sum()
            out.append({"measure": "Customer backlog", "company": g.filer.iloc[0], "total_bn": total,
                        "named_bn": min(named, total)})
    # Leases signed by tenants, not yet started (landlords' own filings excluded: those are the other side).
    for ticker, g in e[(e.link_type == "lease") & ~e.ticker.isin(LANDLORD_FILERS)].groupby("ticker"):
        out.append({"measure": "Leases not yet started", "company": g.filer.iloc[0],
                    "total_bn": g.amount_bn.sum(), "named_bn": g[g.named].amount_bn.sum()})
    # Guarantees and backstops: is the party whose default triggers payment named?
    for ticker, g in e[e.link_type == "guarantee_given"].groupby("ticker"):
        out.append({"measure": "Guarantees and backstops", "company": g.filer.iloc[0],
                    "total_bn": g.amount_bn.sum(), "named_bn": g[g.named].amount_bn.sum()})
    # Borrowing: is the lender named? (A bank agent counts as named; bondholders never are.)
    for ticker, g in e[e.link_type == "borrowing"].groupby("ticker"):
        out.append({"measure": "Borrowing", "company": g.filer.iloc[0],
                    "total_bn": g.amount_bn.sum(), "named_bn": g[g.named].amount_bn.sum()})
    c = pd.DataFrame(out)
    c = c[c.total_bn > 0]
    c["named_pct"] = (100 * c.named_bn / c.total_bn).round(1)
    tot = c.groupby("measure", as_index=False)[["total_bn", "named_bn"]].sum()
    tot["company"] = "ALL"
    tot["named_pct"] = (100 * tot.named_bn / tot.total_bn).round(1)
    c = pd.concat([c, tot], ignore_index=True)
    c[["total_bn", "named_bn"]] = c[["total_bn", "named_bn"]].round(1)
    return c.sort_values(["measure", "company"]).reset_index(drop=True)


if __name__ == "__main__":
    main()
