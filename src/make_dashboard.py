"""Build the dashboard: one self-contained HTML page that opens in any browser, with no internet, paid
tools or Power BI needed. It shows the disclosure gap, the exposure network, the stress tests, the private
credit lenders, and every link with the quote it came from. It also copies the result tables to results/.

Run:  python src/make_dashboard.py   (after build_network.py, find_lenders.py and stress_test.py)
Open: dashboard/index.html
"""
import html
import json
import math
import shutil
from datetime import date

import pandas as pd

from config import COMPANIES, PROCESSED_DIR, PROJECT_DIR

OUT = PROJECT_DIR / "dashboard" / "index.html"
RESULTS = PROJECT_DIR / "results"
A = json.loads((PROJECT_DIR / "stress_assumptions.json").read_text(encoding="utf-8"))

TYPE_LABEL = {
    "customer_commitment": "Customer contract", "revenue_concentration": "Revenue share",
    "purchase_commitment": "Purchase commitment", "lease": "Lease", "borrowing": "Borrowing",
    "lending": "Loan made", "guarantee_given": "Guarantee given", "guarantee_received": "Guarantee received",
    "equity_investment_made": "Equity stake held", "equity_investment_received": "Equity raised", "other": "Other",
}
FUNDER_KINDS = {"Bank", "Bond market", "Equity market", "Private capital"}
LAB_KINDS = {"AI lab", "AI venture"}
COL1 = {"Applied Digital", "Core Scientific", "Unnamed data centre landlords", "Unnamed suppliers",
        "Unnamed cloud and neocloud providers"}
COLUMNS = ["Lenders and investors", "Landlords and suppliers", "Cloud providers and chipmakers",
           "Who they depend on"]
X = [240, 480, 745, 930]           # column positions in the network drawing
NET_W, TOP, GAP = 1140, 44, 31
# Shorter names for the drawing only (the hollow ring already says "not named"); tables keep the full names.
SHORT = {
    "Unnamed financial partner (Broadcom racks)": "Unnamed partner (Broadcom racks)",
    "Meta data centre ventures (80% partners unnamed)": "Meta data centre ventures",
    "Crux AI (Alphabet-Blackstone venture)": "Crux AI (Alphabet and Blackstone)",
    "Unnamed AI lab customer (Broadcom)": "Unnamed AI lab (Broadcom)",
    "Bond and note investors (unnamed)": "Bond and note investors",
    "Preferred equity investors (unnamed)": "Preferred equity investors",
    "Banks (capped call counterparties)": "Banks (capped calls)",
    "Unnamed cloud and neocloud providers": "Unnamed cloud providers",
    "Unnamed data centre landlords": "Unnamed landlords",
}


def esc(s):
    return html.escape(str(s), quote=True)


def bn(v):
    if v is None or pd.isna(v):
        return "not stated"
    a = abs(v)
    if a >= 1000:
        return f"${v / 1000:.2f}tn"
    if a >= 100:
        return f"${v:,.0f}bn"
    if a >= 10:
        return f"${v:.1f}bn"
    if a >= 1:
        return f"${v:.2f}bn"
    return f"${v * 1000:,.0f}m"


def pct(v):
    return f"{v:.0f}%" if v >= 100 else f"{v:.1f}%"


def nice_max(v):
    for step in (1, 2, 2.5, 5, 10, 20, 25, 50, 100, 250, 500):
        if v / step <= 5:
            top = math.ceil(v / step) * step
            return top, [round(i * step, 2) for i in range(int(round(top / step)) + 1)]
    raise ValueError(v)


def role(node, kind, filers):
    if node in filers:
        return "filer"
    if kind in LAB_KINDS:
        return "lab"
    if kind in FUNDER_KINDS or node == "Unnamed lenders":
        return "funder"
    return "other"


def is_named(node):
    return not (node.startswith("Unnamed") or "(unnamed)" in node or node == "Public equity investors")


def network(nodes_df, edges_df, filers):
    nodes = {}
    for r in nodes_df[nodes_df.connections > 0].itertuples():
        ro = role(r.node, r.kind, filers)
        col = 0 if ro == "funder" else 1 if r.node in COL1 else 2 if ro == "filer" else 3
        nodes[r.node] = {"id": r.node, "label": SHORT.get(r.node, r.node), "role": ro, "named": is_named(r.node), "col": col,
                         "out_bn": round(float(r.exposure_out_bn or 0), 2), "in_bn": round(float(r.exposure_in_bn or 0), 2)}
    edges = [{"s": e.exposed, "t": e.risk_source, "bn": round(float(e.amount_bn), 2), "n": int(e.links)}
             for e in edges_df.itertuples()]
    for n in nodes.values():
        n["out_n"] = sum(e["n"] for e in edges if e["s"] == n["id"])
        n["in_n"] = sum(e["n"] for e in edges if e["t"] == n["id"])

    # Order each column so that lines cross as little as possible: each node moves towards the average
    # position of the nodes it is linked to (the "barycentre" method), repeated a few times.
    cols = {c: sorted([n for n in nodes if nodes[n]["col"] == c],
                      key=lambda n: -(nodes[n]["in_bn"] + nodes[n]["out_bn"])) for c in range(4)}
    nbrs = {n: set() for n in nodes}
    for e in edges:
        nbrs[e["s"]].add(e["t"])
        nbrs[e["t"]].add(e["s"])
    for it in range(20):
        for c in ([1, 2, 3, 0] if it % 2 == 0 else [2, 1, 0, 3]):
            cur = {n: cols[nodes[n]["col"]].index(n) / max(1, len(cols[nodes[n]["col"]]) - 1) for n in nodes}
            def key(n, c=c, cur=cur):
                other = [cur[m] for m in nbrs[n] if nodes[m]["col"] != c]
                return sum(other) / len(other) if other else cur[n]
            cols[c].sort(key=key)
    tallest = max(len(v) for v in cols.values())
    big = max(n["in_bn"] + n["out_bn"] for n in nodes.values())
    for c, members in cols.items():
        y0 = TOP + 14 + (tallest - len(members)) * GAP / 2
        for i, n in enumerate(members):
            nodes[n].update(x=X[c], y=round(y0 + i * GAP, 1),
                            r=round(4 + 12 * math.sqrt((nodes[n]["in_bn"] + nodes[n]["out_bn"]) / big), 1))
    top_edge = max(e["bn"] for e in edges)
    for e in edges:
        e["w"] = round(1 + 7 * math.sqrt(e["bn"] / top_edge), 2)
    return {"width": NET_W, "height": round(TOP + 14 + tallest * GAP + 10), "columns": COLUMNS, "colx": X,
            "nodes": list(nodes.values()), "edges": edges}


def stress_rows(summary, detail, scenario, value):
    s = summary[summary.scenario == scenario]
    if value == "pct":
        s = s[s.loss_pct_equity.notna()].sort_values("loss_pct_equity", ascending=False)
    rows = []
    for r in s.itertuples():
        d = detail[(detail.scenario == scenario) & (detail.party == r.party)].sort_values("loss_bn", ascending=False)
        parts = "".join(f"<li>{esc(x.source)}: {esc(x.how)} &rarr; {bn(x.loss_bn)}</li>" for x in d.itertuples())
        lines = [f"<b>{esc(r.party)}</b>", f"Loss in this scenario: {bn(r.loss_bn)}"]
        if pd.notna(r.equity_bn):
            lines.append(f"Shareholders' equity: {bn(r.equity_bn)}"
                         + (f" (loss = {pct(r.loss_pct_equity)})" if pd.notna(r.loss_pct_equity) else ""))
        if pd.notna(r.loss_pct_2y_cash_flow):
            lines.append(f"Loss = {pct(r.loss_pct_2y_cash_flow)} of two years' operating cash flow")
        if isinstance(r.flag, str) and r.flag and value != "pct":
            lines.append(esc(r.flag.capitalize()))
        tip = "<br>".join(lines) + f"<ul>{parts}</ul>"
        v = float(r.loss_pct_equity if value == "pct" else r.loss_bn)
        rows.append({"label": r.party, "value": round(v, 2), "display": pct(v) if value == "pct" else bn(v),
                     "emph": bool(value != "pct" or v > A["stressed_if_loss_over_pct_of_equity"]), "tip": tip})
    return rows


def chart(rows, cap=None, ref=None, fmt="pct"):
    top = max(r["value"] for r in rows)
    if cap:
        top = min(top, cap)
    mx, ticks = nice_max(top)
    return {"rows": rows, "max": mx, "ticks": ticks, "ref": ref, "fmt": fmt}


def main():
    P = PROCESSED_DIR
    links = pd.read_csv(P / "network_links.csv")
    raw = pd.read_csv(P / "links_accepted.csv")[["link_id", "form", "counterparty", "amount_text", "note"]]
    links = links.merge(raw, on="link_id", how="left")
    nodes_df, edges_df = pd.read_csv(P / "network_nodes.csv"), pd.read_csv(P / "network_edges.csv")
    coverage = pd.read_csv(P / "coverage.csv")
    summary, detail = pd.read_csv(P / "stress_summary.csv"), pd.read_csv(P / "stress_detail.csv")
    lenders = pd.read_csv(P / "lender_mentions.csv")
    filers = {c["name"] for c in COMPANIES.values()}
    try:
        rejected = len(pd.read_csv(P / "links_rejected.csv"))
    except pd.errors.EmptyDataError:
        rejected = 0
    filings_read = len(list((P / "extractions").glob("*.json")))

    allc = coverage[coverage.company == "ALL"]
    total, named = allc.total_bn.sum(), allc.named_bn.sum()
    cw_funds = lenders[lenders.borrower == "CoreWeave"]

    lab, dem, cw = "AI lab payment shock", "Demand shortfall", "CoreWeave default"
    lim = A["stressed_if_loss_over_pct_of_equity"]
    ref = {"value": lim, "label": f"{lim}% of equity"}
    ls, ds = A["lab_shock"], A["demand_shortfall"]
    stress = [
        {"id": "lab", "title": "AI labs can pay only half of what they owe",
         "what": f"OpenAI, Anthropic and Broadcom's unnamed AI lab customer pay {ls['pay_share']:.0%} of what they owe "
                 f"for {A['horizon_years']} years. Stakes in them lose {ls['equity_value_cut']:.0%} of their value, "
                 f"{ls['guarantee_draw_share']:.0%} of guarantees are called and {ls['loss_given_default_on_loans']:.0%} "
                 f"of loans are lost. Bars show the loss as a share of each company's equity.",
         **chart(stress_rows(summary, detail, lab, "pct"), ref=ref)},
        {"id": "demand", "title": "Customers take only 70% of contracted capacity",
         "what": f"Over {A['horizon_years']} years, customers take {ds['realised_share']:.0%} of the contracted "
                 "revenue that falls due in that time. Bars show the lost revenue as a share of each company's equity. "
                 "CoreWeave's bar is cut at 100%.",
         **chart(stress_rows(summary, detail, dem, "pct"), cap=100, ref=ref)},
        {"id": "cw", "title": "CoreWeave stops paying",
         "what": "The most connected company in the map defaults on its loans, bonds and leases. Bars show the "
                 "loss to each group of holders in $bn, as most of them publish no balance sheet. "
                 f"Not included: the {len(cw_funds)} private credit funds that mention CoreWeave in their reports, "
                 "whose amounts are not yet extracted.",
         **chart(stress_rows(summary, detail, cw, "bn"), fmt="bn")},
    ]
    counts = lenders.groupby("borrower").fund_cik.nunique().sort_values(ascending=False)
    lender_chart = chart([{"label": b, "value": int(n), "display": str(int(n)), "emph": True,
                           "tip": f"<b>{esc(b)}</b><br>{int(n)} private credit funds (BDCs) mention it in their "
                                  "2026 reports"} for b, n in counts.items()], fmt="n")

    ev = links.sort_values(["filer", "filed", "link_id"])
    data = {
        "generated": date.today().isoformat(),
        "tiles": {"total_bn": round(total, 1), "named_bn": round(named, 1), "named_pct": round(100 * named / total, 1),
                  "filings_read": filings_read, "links": len(links), "rejected": rejected,
                  "cw_funds": len(cw_funds), "funds": int(lenders.fund_cik.nunique())},
        "coverage": coverage.where(coverage.notna(), None).to_dict("records"),
        "net": network(nodes_df, edges_df, filers),
        "stress": stress,
        "lenders": {"chart": lender_chart,
                    "list": lenders[["borrower", "fund", "form", "filed", "url"]].to_dict("records")},
        "links": [{"company": r.filer, "party": r.counterparty, "node": r.counterparty_node,
                   "type": TYPE_LABEL.get(r.link_type, r.link_type),
                   "amount": bn(r.amount_bn) if pd.notna(r.amount_bn) else (r.amount_text if isinstance(r.amount_text, str) else ""),
                   "bn": None if pd.isna(r.amount_bn) else float(r.amount_bn), "exposed": r.exposed if isinstance(r.exposed, str) else None,
                   "risk": r.risk_source if isinstance(r.risk_source, str) else None, "agg": bool(r.is_aggregate),
                   "quote": r.quote, "url": r.url, "form": r.form, "filed": r.filed,
                   "review": r.review_fix if isinstance(r.review_fix, str) else ""} for r in ev.itertuples()],
    }
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(TEMPLATE.replace("__DATA__", blob), encoding="utf-8")

    RESULTS.mkdir(exist_ok=True)
    for name in ["links_accepted", "coverage", "network_nodes", "network_edges", "stress_summary", "stress_detail",
                 "lender_mentions", "totals_latest"]:
        shutil.copy(P / f"{name}.csv", RESULTS / f"{name}.csv")
    print(f"Dashboard written: {OUT}")
    print(f"{filings_read} filings read, {len(links)} links, {len(data['net']['nodes'])} nodes in the drawing, "
          f"{total:,.0f}bn of commitments, {100 * named / total:.1f}% with a named counterparty.")
    print(f"Result tables copied to {RESULTS}")


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AI financing map: who is exposed if AI demand disappoints?</title>
<meta name="claude:search" content="An interactive financial stability dashboard that maps the financing behind the AI boom from 2026 SEC filings. It shows how much of the disclosed commitments name the other party, a network of who loses money if whom cannot pay, three stress tests, and every financing link with the quote it came from.">
<style>
.viz-root{color-scheme:light;--surface-1:#ffffff;--page:#f9f9f9;--text-primary:#191919;--text-secondary:#666666;
 --grid:#e7e7e7;--axis:#c2c2c2;--border:rgba(11,11,11,.10);--s1:#257de0;--s2:#f47230;--s3:#00b894;--other:#9c9c9c;
 --track:#cce3fd;--rest:#c2c2c2;--edge:#666666;--link:#1757ac}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .viz-root{color-scheme:dark;--surface-1:#191919;
 --page:#0b0b0b;--text-primary:#efefef;--text-secondary:#9c9c9c;--grid:#303030;--axis:#474747;--border:rgba(255,255,255,.10);
 --s1:#338ced;--s2:#e76624;--s3:#00a888;--other:#6f6f6f;--track:#0e3d7e;--rest:#474747;--edge:#9c9c9c;--link:#84b9f3}}
:root[data-theme="dark"] .viz-root{color-scheme:dark;--surface-1:#191919;--page:#0b0b0b;--text-primary:#efefef;
 --text-secondary:#9c9c9c;--grid:#303030;--axis:#474747;--border:rgba(255,255,255,.10);--s1:#338ced;--s2:#e76624;
 --s3:#00a888;--other:#6f6f6f;--track:#0e3d7e;--rest:#474747;--edge:#9c9c9c;--link:#84b9f3}
*{box-sizing:border-box}
body{margin:0}
.viz-root{background:var(--page);color:var(--text-primary);min-height:100vh;
 font:14px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
.wrap{max-width:1180px;margin:0 auto;padding:32px 20px 56px}
a{color:var(--link)}
h1{font-size:27px;line-height:1.25;margin:0 0 6px;font-weight:650}
h2{font-size:18px;line-height:1.3;margin:0 0 4px;font-weight:600}
h3{font-size:15px;margin:0 0 4px;font-weight:600}
.sub{color:var(--text-secondary);margin:0 0 14px;max-width:860px}
.muted{color:var(--text-secondary)}
.card{background:var(--surface-1);border:1px solid var(--border);border-radius:12px;padding:20px 22px;margin:16px 0}
.tiles{display:grid;grid-template-columns:1.6fr 1fr 1fr 1fr;gap:16px;margin:20px 0}
@media (max-width:900px){.tiles{grid-template-columns:1fr 1fr}}
.tile{margin:0}
.tile .label{color:var(--text-secondary);font-size:13px}
.tile .value{font-size:32px;font-weight:600;line-height:1.15;margin:6px 0 4px}
.tile.hero .value{font-size:56px}
.tile .note{font-size:12.5px;color:var(--text-secondary)}
.meter-row{display:grid;grid-template-columns:250px 1fr 120px;gap:14px;align-items:center;padding:9px 0;outline:none}
.meter-row:focus-visible{box-shadow:0 0 0 2px var(--s1);border-radius:4px}
.meter-label{display:flex;justify-content:space-between;gap:8px}
.meter{height:12px;border-radius:6px;background:var(--track);overflow:hidden}
.meter-fill{height:100%;background:var(--s1);border-radius:6px}
.meter-value{font-variant-numeric:tabular-nums}
@media (max-width:700px){.meter-row{grid-template-columns:1fr 104px}.meter{grid-column:1 / -1;grid-row:2}.meter-value{white-space:nowrap}}
.byline{font-size:13px;color:var(--text-secondary);margin:0 0 10px;font-weight:600}
.hint{display:none;font-size:12.5px;color:var(--text-secondary);margin:6px 0 0}
@media (max-width:900px){.hint{display:block}}
.legend{display:flex;flex-wrap:wrap;gap:6px 18px;font-size:12.5px;color:var(--text-secondary);margin:10px 0 4px}
.legend span{display:inline-flex;align-items:center;gap:6px}
.sw{width:10px;height:10px;border-radius:50%;display:inline-block}
.sw.hollow{background:transparent!important;border:2px solid var(--text-secondary)}
.netbox{overflow-x:auto}
#net{display:block;min-width:900px;width:100%;height:auto}
.edge{fill:none;stroke:var(--edge);stroke-opacity:.30}
.edge-hit{fill:none;stroke:transparent;cursor:pointer}
.edge.on{stroke:var(--text-primary);stroke-opacity:.85}
.dim .edge:not(.on){stroke-opacity:.06}
.dim .node:not(.on){opacity:.28}
.ah{fill:var(--edge);fill-opacity:.6}
.node{cursor:pointer;outline:none}
.node .hit{fill:transparent}
.node .dot{stroke:var(--surface-1);stroke-width:2}
.role-filer .dot{fill:var(--s1)}.role-lab .dot{fill:var(--s2)}.role-funder .dot{fill:var(--s3)}.role-other .dot{fill:var(--other)}
.node.hollow .dot{fill:var(--surface-1);stroke-width:2.5}
.role-filer.hollow .dot{stroke:var(--s1)}.role-lab.hollow .dot{stroke:var(--s2)}
.role-funder.hollow .dot{stroke:var(--s3)}.role-other.hollow .dot{stroke:var(--other)}
.node text{font-size:12px;fill:var(--text-primary);paint-order:stroke;stroke:var(--surface-1);stroke-width:4px;stroke-linejoin:round}
.node.sel text{font-weight:700}
.node:focus-visible .hit{stroke:var(--s1);stroke-width:2}
.colhead{font-size:12px;fill:var(--text-secondary);font-weight:600}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px}
@media (max-width:900px){.grid2{grid-template-columns:1fr}}
.chart{width:100%}
.chart svg{display:block}
.chart .grid{stroke:var(--grid);stroke-width:1}
.chart .axis{stroke:var(--axis);stroke-width:1}
.chart .tick{font-size:11px;fill:var(--text-secondary);font-variant-numeric:tabular-nums}
.chart .rowlabel{font-size:12px;fill:var(--text-primary)}
.chart .val{font-size:12px;fill:var(--text-primary);font-variant-numeric:tabular-nums}
.chart .rowlabel,.chart .val{paint-order:stroke;stroke:var(--surface-1);stroke-width:3px;stroke-linejoin:round}
.chart .bar{fill:var(--rest)}
.chart .bar.emph{fill:var(--s1)}
.chart .brk{stroke:var(--surface-1);stroke-width:2.5}
.chart .ref{stroke:var(--text-secondary);stroke-width:1.5;stroke-dasharray:6 4}
.chart .reflabel{font-size:11px;fill:var(--text-secondary)}
.chart .hit{fill:transparent}
.chart .row{outline:none;cursor:default}
.chart .row:focus-visible .hit{stroke:var(--s1);stroke-width:2}
.what{font-size:12.5px;color:var(--text-secondary);margin:2px 0 8px;min-height:3.2em}
#tip{position:fixed;pointer-events:none;z-index:10;max-width:360px;background:var(--surface-1);color:var(--text-primary);
 border:1px solid var(--border);border-radius:8px;padding:8px 11px;font-size:12.5px;line-height:1.45;
 box-shadow:0 6px 20px rgba(0,0,0,.14);opacity:0;transition:opacity .08s}
#tip ul{margin:4px 0 0;padding-left:16px}
table{border-collapse:collapse;width:100%;font-size:12.5px}
th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--grid);vertical-align:top}
th{position:sticky;top:0;background:var(--surface-1);color:var(--text-secondary);font-weight:600;z-index:1}
.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.q{max-width:560px;color:var(--text-primary)}
.nowrap{white-space:nowrap}
details summary{cursor:pointer;color:var(--text-secondary);font-size:13px;margin-top:12px}
.scroll{max-height:560px;overflow:auto;margin-top:8px;border-top:1px solid var(--grid)}
.filters{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:8px 0}
.filters select,.filters input{font:inherit;font-size:13px;padding:6px 8px;border:1px solid var(--axis);border-radius:6px;
 background:var(--surface-1);color:var(--text-primary)}
.filters input{min-width:240px}
#netdetail{margin-top:10px}
.pill{display:inline-block;font-size:11.5px;padding:1px 7px;border-radius:10px;border:1px solid var(--axis);color:var(--text-secondary)}
@media (max-width:700px){
 .scroll thead{display:none}
 .scroll tr{display:block;padding:8px 0;border-bottom:1px solid var(--grid)}
 .scroll td{display:grid;grid-template-columns:92px 1fr;gap:8px;border:0;padding:3px 0;text-align:left;white-space:normal}
 .scroll td::before{content:attr(data-label);color:var(--text-secondary);font-weight:600}
 .scroll td:empty{display:none}
 .q{max-width:none}
}
ul.tight{margin:6px 0;padding-left:20px}
ul.tight li{margin:3px 0}
footer{color:var(--text-secondary);font-size:12.5px;margin-top:24px}
</style>
</head>
<body>
<div class="viz-root">
<div class="wrap">
<header>
  <h1>Who is exposed if AI demand disappoints?</h1>
  <p class="byline">By Shlok Rohamare · MSc Finance Analytics, King’s College London · December 2026</p>
  <p class="sub">A map of the financing behind the AI boom, built from what 11 AI-linked US companies told the
  SEC (U.S. Securities and Exchange Commission) in 2026. Claude read each filing and pulled out every financing link
  with an exact quote, and code checked every quote word for word against the filing. Scenarios, not predictions.</p>
</header>

<section class="tiles" aria-label="Headline figures">
  <div class="card tile hero"><div class="label">Share of disclosed commitments that name the other party</div>
    <div class="value" id="t-hero"></div><div class="note" id="t-hero-note"></div></div>
  <div class="card tile"><div class="label">Filings read by Claude</div><div class="value" id="t-filings"></div>
    <div class="note">Every 8-K deal notice in 2026, plus each company's latest annual or quarterly report</div></div>
  <div class="card tile"><div class="label">Financing links found</div><div class="value" id="t-links"></div>
    <div class="note" id="t-links-note"></div></div>
  <div class="card tile"><div class="label">Private credit funds that mention CoreWeave</div><div class="value" id="t-funds"></div>
    <div class="note">In their 2026 reports, which for these funds usually means a loan</div></div>
</section>

<section class="card" aria-labelledby="h-gap">
  <h2 id="h-gap">The disclosure gap: most commitments don't say who is on the other side</h2>
  <p class="sub">The blue part of each bar is the money whose counterparty the filings name. Leases for data centres that
  have not opened yet total over a trillion dollars, and none of the landlords are named.</p>
  <div id="coverage"></div>
  <details><summary>Show as a table, by company</summary><div class="scroll" id="coverage-table"></div></details>
</section>

<section class="card" aria-labelledby="h-net">
  <h2 id="h-net">The exposure network</h2>
  <p class="sub">Each line is a financial link. Losses travel along the arrows: if the party on the right cannot pay, the
  party the arrow points to loses money. Thicker lines carry more money. Hover over a company or a line for the amounts,
  or select a company to list its links with the quotes behind them.</p>
  <div class="legend" id="net-legend"></div>
  <p class="hint">Scroll sideways to see the whole network.</p>
  <div class="netbox"><svg id="net"></svg></div>
  <div id="netdetail" class="muted">Select a company or group to list its links.</div>
  <details><summary>Show the network as a table</summary><div class="scroll" id="net-table"></div></details>
</section>

<section class="card" aria-labelledby="h-stress">
  <h2 id="h-stress">Stress tests: where would the losses land?</h2>
  <p class="sub">Three scenarios run on the network. Every assumption is in <code>stress_assumptions.json</code> and can be
  changed. Blue bars are above the line, where the loss would be more than a quarter of the company's equity.</p>
  <div class="grid2">
    <div><h3 id="h-lab"></h3><p class="what" id="w-lab"></p><div class="chart" id="c-lab"></div>
      <details><summary>Show as a table</summary><div class="scroll" id="tb-lab"></div></details></div>
    <div><h3 id="h-demand"></h3><p class="what" id="w-demand"></p><div class="chart" id="c-demand"></div>
      <details><summary>Show as a table</summary><div class="scroll" id="tb-demand"></div></details></div>
  </div>
  <div style="margin-top:18px"><h3 id="h-cw"></h3><p class="what" id="w-cw"></p><div class="chart" id="c-cw"></div>
    <details><summary>Show as a table</summary><div class="scroll" id="tb-cw"></div></details></div>
</section>

<section class="card" aria-labelledby="h-lenders">
  <h2 id="h-lenders">Private credit funds behind the data centre companies</h2>
  <p class="sub">Business development companies (BDCs) are US private credit funds that must list every loan they hold.
  The SEC's free full-text search shows which of them mention each borrower in their 2026 reports. For these funds a mention usually means a loan; the amounts are not yet extracted.</p>
  <div class="chart" id="c-lenders"></div>
  <details><summary>Show the funds</summary><div class="scroll" id="lenders-table"></div></details>
</section>

<section class="card" aria-labelledby="h-ev">
  <h2 id="h-ev">The evidence: every link and its quote</h2>
  <p class="sub">Each row links to the filing on sec.gov, so any figure can be checked at its source.</p>
  <div class="filters">
    <label>Company <select id="f-company"><option value="">All</option></select></label>
    <label>Type <select id="f-type"><option value="">All</option></select></label>
    <input id="f-q" type="search" placeholder="Search quotes and parties" aria-label="Search quotes and parties">
    <span class="muted" id="f-count"></span>
  </div>
  <div class="scroll" id="evidence"></div>
</section>

<section class="card" aria-labelledby="h-method">
  <h2 id="h-method">How it was built, and its limits</h2>
  <ul class="tight">
    <li><b>Data:</b> SEC EDGAR filings filed between 1 January and 15 December 2026, and the SEC's tagged XBRL (eXtensible
      Business Reporting Language) figures. All free and public.</li>
    <li><b>AI step:</b> Claude read every 8-K deal notice and the relevant passages of each company's latest 10-K or 10-Q.
      It returned each financing link as structured data with an exact quote. Python rejected any link whose quote was not
      in the filing, and flagged amounts that did not match the quote.</li>
    <li><b>Network and stress tests:</b> Python (pandas, NetworkX, DuckDB) turned the links into a network of who loses if
      whom fails, then applied three scenarios.</li>
    <li><b>Limits:</b> the biggest AI labs are private, so their side is seen only through their partners' filings.
      Contracted revenue includes non-AI contracts. Some landlord figures in CoreWeave's filings may overlap with Core
      Scientific's and Applied Digital's own. Private credit fund mentions are not yet confirmed as loans, and their amounts are not included. A hand-check of 30 random links
      found 28 fully right, 2 partly right and none wrong. A separate review by Claude found 26 and 4; its fixes are applied,
      and two Core Scientific loans repaid in May 2026 no longer count. Assumptions are first-pass and for illustration.</li>
  </ul>
</section>
<footer>Built with Python, DuckDB, NetworkX and Claude. Data generated <span id="gen"></span>. Not investment advice.
No company named here is predicted to fail.
<nav aria-label="More from this author" style="display:flex;flex-wrap:wrap;gap:6px 18px;margin-top:12px">
<a href="https://github.com/rohamareshlok/ai-financing-map">Code, data and method on GitHub</a>
<b>More projects:</b>
<a href="https://rohamareshlok.github.io/esg-rating-divergence/">ESG rating disagreements</a>
<a href="https://rohamareshlok.github.io/kings-investment-fund/">King's Investment Fund</a>
<a href="https://rohamareshlok.github.io/celsius-vita-coco-merger/">Celsius and Vita Coco</a>
</nav></footer>
</div>
<div id="tip" role="tooltip"></div>
</div>
<script>
const D = __DATA__;
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
function bn(v){ if(v==null||isNaN(v)) return "not stated"; const a=Math.abs(v);
  if(a>=1000) return "$"+(v/1000).toFixed(2)+"tn"; if(a>=100) return "$"+Math.round(v).toLocaleString()+"bn";
  if(a>=10) return "$"+v.toFixed(1)+"bn"; if(a>=1) return "$"+v.toFixed(2)+"bn"; return "$"+Math.round(v*1000)+"m"; }
// Quotes from tables keep the column bars the filing text used; show them as plain spaces.
// Quotes from tables arrive as cells joined by "|": show them as one readable row ("$ | 642" becomes "$642").
const tidy = q => String(q ?? "").replace(/(\s*\|\s*)+/g, " ").replace(/\$\s+(?=[\d—–-])/g, "$").replace(/\s+/g, " ").trim();
const quoteText = q => (/\|/.test(String(q ?? "")) ? "Table row: " : "") + tidy(q);
const pct = v => v==null||isNaN(v) ? "–" : (v>=100 ? Math.round(v) : v.toFixed(1)) + "%";

/* ---- tooltip: enhances, never gates (every value is also in a table) ---- */
const tip = $("#tip");
function showTip(html, x, y){ tip.innerHTML = html; tip.style.opacity = 1; const r = tip.getBoundingClientRect();
  let l = x + 14, t = y + 14; if (l + r.width > innerWidth - 8) l = x - r.width - 14; if (t + r.height > innerHeight - 8) t = y - r.height - 14;
  tip.style.left = Math.max(8,l) + "px"; tip.style.top = Math.max(8,t) + "px"; }
function tipAtEl(el, html){ const b = el.getBoundingClientRect(); showTip(html, b.left + b.width/2, b.top + b.height/2); }
function hideTip(){ tip.style.opacity = 0; }
function hover(el, html){ el.addEventListener("mousemove", e => showTip(typeof html==="function"?html():html, e.clientX, e.clientY));
  el.addEventListener("mouseleave", hideTip); el.addEventListener("focus", () => tipAtEl(el, typeof html==="function"?html():html));
  el.addEventListener("blur", hideTip); }
function table(cols, rows){ return `<table><thead><tr>${cols.map(c=>`<th class="${c.num?'num':''}">${esc(c.h)}</th>`).join("")}</tr></thead><tbody>${
  rows.map(r=>`<tr>${cols.map(c=>`<td data-label="${esc(c.h)}" class="${c.num?'num':''}${c.cls?' '+c.cls:''}">${c.html?c.f(r):esc(c.f(r))}</td>`).join("")}</tr>`).join("")}</tbody></table>`; }

/* ---- tiles ---- */
const T = D.tiles;
$("#t-hero").textContent = Math.round(T.named_pct) + "%";
$("#t-hero-note").textContent = `${bn(T.named_bn)} of ${bn(T.total_bn)} in contracts, leases, guarantees and debt names who is on the other side`;
$("#t-filings").textContent = T.filings_read;
$("#t-links").textContent = T.links;
$("#t-links-note").textContent = `Every quote found word for word in its filing (${T.rejected} rejected)`;
$("#t-funds").textContent = T.cw_funds;
$("#gen").textContent = D.generated;

/* ---- disclosure gap ---- */
(function(){
  const rows = D.coverage.filter(r => r.company === "ALL").sort((a,b) => b.total_bn - a.total_bn);
  const box = $("#coverage");
  box.innerHTML = rows.map((r,i) => `<div class="meter-row" tabindex="0" data-i="${i}" aria-label="${esc(r.measure)}: ${pct(r.named_pct)} of ${bn(r.total_bn)} named">
    <div class="meter-label"><span>${esc(r.measure)}</span><span class="muted">${bn(r.total_bn)}</span></div>
    <div class="meter"><div class="meter-fill" style="width:${Math.min(100, r.named_pct||0)}%"></div></div>
    <div class="meter-value">${pct(r.named_pct)} named</div></div>`).join("");
  box.querySelectorAll(".meter-row").forEach(el => { const r = rows[+el.dataset.i];
    const by = D.coverage.filter(c => c.measure === r.measure && c.company !== "ALL").sort((a,b)=>b.total_bn-a.total_bn);
    hover(el, `<b>${esc(r.measure)}</b><br>${bn(r.named_bn)} of ${bn(r.total_bn)} names the counterparty<ul>${
      by.map(c=>`<li>${esc(c.company)}: ${bn(c.total_bn)}, ${pct(c.named_pct)} named</li>`).join("")}</ul>`); });
  const all = D.coverage.slice().sort((a,b) => a.measure.localeCompare(b.measure) || (a.company==="ALL") - (b.company==="ALL") || b.total_bn - a.total_bn);
  $("#coverage-table").innerHTML = table([{h:"Measure",f:r=>r.measure},{h:"Company",f:r=>r.company==="ALL"?"All companies":r.company},
    {h:"Total",num:1,f:r=>bn(r.total_bn)},{h:"Counterparty named",num:1,f:r=>bn(r.named_bn)},{h:"Share named",num:1,f:r=>pct(r.named_pct)}], all);
})();

/* ---- network ---- */
const NET = D.net, N = Object.fromEntries(NET.nodes.map(n => [n.id, n]));
const ROLE = {filer:"Companies whose filings we read", lab:"AI labs", funder:"Lenders and investors", other:"Other parties"};
$("#net-legend").innerHTML = Object.entries(ROLE).map(([k,v]) => `<span><i class="sw" style="background:var(--${k==="filer"?"s1":k==="lab"?"s2":k==="funder"?"s3":"other"})"></i>${v}</span>`).join("")
  + `<span><i class="sw hollow"></i>Hollow: not named in the filings</span>`;
let selected = null;
const side = (v, n) => n ? `${v ? bn(v) : "amount not stated"} (${n} link${n>1?"s":""})` : "none found in these filings";
function drawNet(){
  const s = [];
  s.push(`<defs><marker id="ah" viewBox="0 0 8 8" refX="7" refY="4" markerUnits="userSpaceOnUse" markerWidth="7" markerHeight="7" orient="auto"><path class="ah" d="M0,0 L8,4 L0,8 z"/></marker></defs>`);
  NET.columns.forEach((c,i) => s.push(`<text class="colhead" x="${NET.colx[i]}" y="18" text-anchor="middle">${esc(c)}</text>`));
  const paths = NET.edges.map(e => { const a = N[e.t], b = N[e.s];   // from the party that fails to the party that loses
    if (a.col > b.col) { const x1=a.x-a.r, x2=b.x+b.r+4, m=(x1+x2)/2; return `M${x1},${a.y} C${m},${a.y} ${m},${b.y} ${x2},${b.y}`; }
    if (a.col < b.col) { const x1=a.x+a.r, x2=b.x-b.r-4, m=(x1+x2)/2; return `M${x1},${a.y} C${m},${a.y} ${m},${b.y} ${x2},${b.y}`; }
    const x1=a.x+a.r, x2=b.x+b.r+4, k=36+Math.abs(a.y-b.y)*.35; return `M${x1},${a.y} C${x1+k},${a.y} ${x2+k},${b.y} ${x2},${b.y}`; });
  paths.forEach((d,i) => s.push(`<path class="edge" data-i="${i}" d="${d}" style="stroke-width:${NET.edges[i].w}px" marker-end="url(#ah)"/>`));
  paths.forEach((d,i) => s.push(`<path class="edge-hit" data-i="${i}" d="${d}" style="stroke-width:${Math.max(10, NET.edges[i].w+6)}px"/>`));
  NET.nodes.forEach(n => { const left = n.col === 0, lx = left ? n.x-n.r-6 : n.x+n.r+6;
    s.push(`<g class="node role-${n.role}${n.named?"":" hollow"}" data-id="${esc(n.id)}" tabindex="0" role="button" aria-label="${esc(n.id)}">
      <circle class="hit" cx="${n.x}" cy="${n.y}" r="${Math.max(n.r+4, 12)}"/><circle class="dot" cx="${n.x}" cy="${n.y}" r="${n.r}"/>
      <text x="${lx}" y="${n.y}" dy="0.35em" text-anchor="${left?"end":"start"}">${esc(n.label)}</text></g>`); });
  const svg = $("#net");
  svg.setAttribute("viewBox", `0 0 ${NET.width} ${NET.height}`);
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", "Network of financial exposures between AI labs, cloud providers, chipmakers, landlords and lenders");
  svg.innerHTML = s.join("");
  svg.querySelectorAll(".node").forEach(g => { const n = N[g.dataset.id];
    hover(g, () => `<b>${esc(n.id)}</b> <span class="pill">${esc(ROLE[n.role])}</span><br>Could lose if others cannot pay: ${side(n.out_bn, n.out_n)}<br>Others could lose if it cannot pay: ${side(n.in_bn, n.in_n)}`);
    g.addEventListener("mouseenter", () => highlight(n.id)); g.addEventListener("mouseleave", () => highlight(selected));
    g.addEventListener("focus", () => highlight(n.id)); g.addEventListener("blur", () => highlight(selected));
    g.addEventListener("click", ev => { ev.stopPropagation(); select(n.id); });
    g.addEventListener("keydown", ev => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); select(n.id); } }); });
  svg.querySelectorAll(".edge-hit").forEach(p => { const e = NET.edges[+p.dataset.i];
    hover(p, `<b>${esc(e.s)}</b> could lose if <b>${esc(e.t)}</b> cannot pay<br>Amount at stake: ${bn(e.bn)} across ${e.n} link${e.n>1?"s":""}`);
    p.addEventListener("mouseenter", () => highlightEdge(+p.dataset.i)); p.addEventListener("mouseleave", () => highlight(selected)); });
  svg.addEventListener("click", () => select(null));
}
function highlight(id){ const svg = $("#net");
  svg.querySelectorAll(".on").forEach(el => el.classList.remove("on"));
  if (!id) { svg.classList.remove("dim"); return; }
  svg.classList.add("dim");
  const keep = new Set([id]);
  NET.edges.forEach((e,i) => { if (e.s === id || e.t === id) { keep.add(e.s); keep.add(e.t);
    svg.querySelector(`.edge[data-i="${i}"]`).classList.add("on"); } });
  svg.querySelectorAll(".node").forEach(g => { if (keep.has(g.dataset.id)) g.classList.add("on"); }); }
function highlightEdge(i){ const svg = $("#net"), e = NET.edges[i];
  svg.querySelectorAll(".on").forEach(el => el.classList.remove("on")); svg.classList.add("dim");
  svg.querySelector(`.edge[data-i="${i}"]`).classList.add("on");
  svg.querySelectorAll(".node").forEach(g => { if (g.dataset.id === e.s || g.dataset.id === e.t) g.classList.add("on"); }); }
function select(id){ selected = id; const svg = $("#net");
  svg.querySelectorAll(".node.sel").forEach(g => g.classList.remove("sel"));
  highlight(id); const box = $("#netdetail");
  if (!id) { box.className = "muted"; box.textContent = "Select a company or group to list its links."; return; }
  svg.querySelector(`.node[data-id="${CSS.escape(id)}"]`).classList.add("sel");
  const rows = D.links.filter(l => !l.agg && l.exposed && (l.exposed === id || l.risk === id) && l.exposed !== l.risk);
  box.className = "";
  box.innerHTML = `<h3>${esc(id)}: ${rows.length} links</h3>` + table([
    {h:"Who could lose", f:r=>r.exposed}, {h:"If this party cannot pay", f:r=>r.risk}, {h:"Type", f:r=>r.type},
    {h:"Amount", num:1, f:r=>r.amount}, {h:"Quote from the filing", cls:"q", f:r=>tidy(r.quote)},
    {h:"Source", html:1, cls:"nowrap", f:r=>`<a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.company)} ${esc(r.form)}, ${esc(r.filed)}</a>`}], rows); }
drawNet();
$("#net-table").innerHTML = table([{h:"Who could lose", f:e=>e.s}, {h:"If this party cannot pay", f:e=>e.t},
  {h:"Amount at stake", num:1, f:e=>bn(e.bn)}, {h:"Links", num:1, f:e=>e.n}], NET.edges.slice().sort((a,b)=>b.bn-a.bn));

/* ---- bar charts (stress tests, lenders) ---- */
function barPath(x,y,w,h){ const r = Math.min(4, w/2, h/2);
  return `M${x},${y} H${x+w-r} Q${x+w},${y} ${x+w},${y+r} V${y+h-r} Q${x+w},${y+h} ${x+w-r},${y+h} H${x} Z`; }
function tickFmt(fmt, t){ return fmt==="pct" ? t+"%" : fmt==="bn" ? "$"+t+"bn" : String(t); }
function hbar(el, c, aria){
  // On a narrow screen the labels go above the bars, so the bars keep most of the width.
  const W = Math.max(260, el.clientWidth), want = Math.min(250, Math.max(120, ...c.rows.map(r => r.label.length*6.6+14)));
  const stacked = W - want - 58 < 200, L = stacked ? 2 : want, R = 58;
  const rowH = stacked ? 44 : 30, barH = 16, top = c.ref ? 22 : 6, plotH = c.rows.length*rowH, H = top + plotH + 26;
  const x = v => L + (W-L-R) * Math.min(v, c.max) / c.max;
  let s = `<svg width="${W}" height="${H}" role="img" aria-label="${esc(aria)}">`;
  c.ticks.forEach(t => { s += `<line class="grid" x1="${x(t)}" x2="${x(t)}" y1="${top}" y2="${top+plotH}"/><text class="tick" x="${x(t)}" y="${top+plotH+17}" text-anchor="${stacked && t === c.ticks[0] ? "start" : "middle"}">${tickFmt(c.fmt,t)}</text>`; });
  c.rows.forEach((r,i) => { const y = top + i*rowH + (stacked ? 22 : (rowH-barH)/2), w = Math.max(0, x(r.value) - L), cut = r.value > c.max;
    s += `<g class="row" tabindex="0" data-i="${i}" aria-label="${esc(r.label)}: ${esc(r.display)}"><rect class="hit" x="0" y="${top+i*rowH}" width="${W}" height="${rowH}"/>`
      + (stacked ? `<text class="rowlabel" x="${L}" y="${top+i*rowH+12}" dy="0.35em">${esc(r.label)}</text>`
                 : `<text class="rowlabel" x="${L-8}" y="${y+barH/2}" dy="0.35em" text-anchor="end">${esc(r.label)}</text>`);
    if (w > 0) s += `<path class="bar${r.emph?" emph":""}" d="${barPath(L, y, w, barH)}"/>`;
    if (cut) s += `<line class="brk" x1="${L+w-14}" y1="${y+barH+2}" x2="${L+w-8}" y2="${y-2}"/><line class="brk" x1="${L+w-20}" y1="${y+barH+2}" x2="${L+w-14}" y2="${y-2}"/>`;
    s += `<text class="val" x="${L+w+6}" y="${y+barH/2}" dy="0.35em">${esc(r.display)}</text></g>`; });
  s += `<line class="axis" x1="${L}" x2="${L}" y1="${top}" y2="${top+plotH}"/>`;
  if (c.ref) { const rx = x(c.ref.value); s += `<line class="ref" x1="${rx}" x2="${rx}" y1="${top-4}" y2="${top+plotH}"/><text class="reflabel" x="${rx+4}" y="${top-8}">${esc(c.ref.label)}</text>`; }
  el.innerHTML = s + "</svg>";
  el.querySelectorAll(".row").forEach(g => hover(g, c.rows[+g.dataset.i].tip)); }
function drawCharts(){
  D.stress.forEach(sc => hbar($("#c-"+sc.id), sc, sc.title));
  hbar($("#c-lenders"), D.lenders.chart, "Number of private credit funds lending to each borrower"); }
D.stress.forEach(sc => { $("#h-"+sc.id).textContent = sc.title; $("#w-"+sc.id).textContent = sc.what;
  $("#tb-"+sc.id).innerHTML = table([{h:"Who loses", f:r=>r.label}, {h: sc.fmt==="pct" ? "Loss as share of equity" : "Loss", num:1, f:r=>r.display},
    {h:"How", html:1, f:r=>r.tip}], sc.rows); });
$("#lenders-table").innerHTML = table([{h:"Borrower", f:r=>r.borrower}, {h:"Fund", f:r=>r.fund},
  {h:"Latest filing", html:1, f:r=>`<a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.form)}, ${esc(r.filed)}</a>`}], D.lenders.list);
drawCharts();
let rt; addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(drawCharts, 120); });

/* ---- evidence table ---- */
(function(){
  const fc = $("#f-company"), ft = $("#f-type"), fq = $("#f-q");
  [...new Set(D.links.map(l => l.company))].sort().forEach(c => fc.insertAdjacentHTML("beforeend", `<option>${esc(c)}</option>`));
  [...new Set(D.links.map(l => l.type))].sort().forEach(c => ft.insertAdjacentHTML("beforeend", `<option>${esc(c)}</option>`));
  function render(){ const q = fq.value.trim().toLowerCase();
    const rows = D.links.filter(l => (!fc.value || l.company === fc.value) && (!ft.value || l.type === ft.value)
      && (!q || (l.quote + " " + l.party + " " + l.node).toLowerCase().includes(q)));
    $("#f-count").textContent = `${rows.length} of ${D.links.length} links`;
    $("#evidence").innerHTML = table([{h:"Company", f:r=>r.company}, {h:"Other party", f:r=>r.party}, {h:"Type", f:r=>r.type},
      {h:"Amount", num:1, f:r=>r.amount}, {h:"Quote from the filing", cls:"q", f:r=>quoteText(r.quote) + (r.review ? `  [Review: ${r.review}]` : "")},
      {h:"Source", html:1, cls:"nowrap", f:r=>`<a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.form)}, ${esc(r.filed)}</a>`}], rows); }
  [fc, ft].forEach(el => el.addEventListener("change", render)); fq.addEventListener("input", render); render();
})();
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
