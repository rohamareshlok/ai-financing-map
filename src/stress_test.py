"""Three stress tests on the financing network. Every assumption is in stress_assumptions.json.

1. AI lab payment shock: OpenAI, Anthropic and Broadcom's unnamed AI lab customer pay only half of what
   they owe for two years, and their equity value halves. Who loses, and how much against their equity?
2. CoreWeave default: the most connected company stops paying. Who holds its debt and leases?
3. Demand shortfall: customers take only 70% of their contracted capacity over two years. Whose debt
   repayment depends most on that backlog?

These are scenarios to show where losses would land, not predictions that any company will fail.

Run:  python src/stress_test.py   (after build_network.py)
"""
import json
import re

import duckdb
import pandas as pd

from config import DB_PATH, PROCESSED_DIR, PROJECT_DIR

A = json.loads((PROJECT_DIR / "stress_assumptions.json").read_text(encoding="utf-8"))


def equity_and_cash():
    t = pd.read_csv(PROCESSED_DIR / "totals_latest.csv")
    wide = t.pivot_table(index="company", columns="measure", values="value_bn", aggfunc="first")
    return wide


def lab_shock(e):
    s = A["lab_shock"]
    rows = []
    for x in e[e.risk_source.isin(s["labs"]) & e.amount_bn.notna() & ~e.is_aggregate].itertuples():
        amt = x.amount_bn
        if x.link_type == "customer_commitment":
            years = next((y for k, y in s["contract_years"].items() if k in x.quote), s["default_contract_years"])
            yearly = amt / years
            loss = (1 - s["pay_share"]) * yearly * A["horizon_years"]
            how = f"lost revenue: {1 - s['pay_share']:.0%} of ${yearly:.1f}bn a year for {A['horizon_years']} years"
        elif x.link_type == "equity_investment_made":
            loss = s["equity_value_cut"] * amt
            how = f"equity stake marked down {s['equity_value_cut']:.0%}"
        elif x.link_type == "lending":
            loss = s["credit_line_drawn_share"] * amt * s["loss_given_default_on_loans"]
            how = f"credit line drawn, {s['loss_given_default_on_loans']:.0%} not repaid"
        elif x.link_type == "guarantee_given":
            loss = s["guarantee_draw_share"] * amt
            how = f"{s['guarantee_draw_share']:.0%} of the guarantee called"
            if "$105 billion" in x.quote:
                how += " (these leases start from 2028)"
        elif x.link_type == "other":
            loss = (1 - s["pay_share"]) * amt
            how = f"{1 - s['pay_share']:.0%} of money owed not paid"
        else:
            continue
        rows.append({"scenario": "AI lab payment shock", "party": x.exposed, "source": x.risk_source,
                     "channel": x.link_type, "exposure_bn": amt, "loss_bn": loss, "how": how, "link_id": x.link_id})
    return pd.DataFrame(rows)


def coreweave_default(e, lenders):
    lgd = A["coreweave_default"]["loss_given_default"]
    rows = []
    for x in e[(e.risk_source == "CoreWeave") & e.amount_bn.notna() & (e.exposed != "CoreWeave")].itertuples():
        q = x.quote
        if x.link_type == "lease":
            kind = "landlord_lease_income"
        elif re.search(r"delayed draw", q):
            kind = "secured_gpu_loan"
        elif re.search(r"Convertible", q):
            kind = "convertible_bond"
        elif re.search(r"outstanding balance of \$7\.4", q):
            kind = "equipment_financing"
        elif re.search(r"Revolving", q):
            kind = "revolving_credit"
        elif x.link_type == "borrowing":
            kind = "unsecured_bond"
        else:
            continue  # collateral totals and capped calls: not separate claims
        rows.append({"scenario": "CoreWeave default", "party": x.exposed, "source": "CoreWeave",
                     "channel": kind.replace("_", " "), "exposure_bn": x.amount_bn,
                     "loss_bn": x.amount_bn * lgd[kind], "how": f"{lgd[kind]:.0%} loss given default",
                     "link_id": x.link_id})
    # Second round: Applied Digital's 2030 notes are repaid from CoreWeave's rent.
    for x in e[e.quote.str.contains("2030 9.250% Senior Secured Notes", regex=False)].itertuples():
        rows.append({"scenario": "CoreWeave default", "party": "Bond and note investors (unnamed)",
                     "source": "Applied Digital (via CoreWeave rent)", "channel": "landlord's bonds",
                     "exposure_bn": x.amount_bn, "loss_bn": x.amount_bn * lgd["unsecured_bond"] * 0.5,
                     "how": "half of the unsecured loss rate: secured on data centres that can be re-let",
                     "link_id": x.link_id})
    df = pd.DataFrame(rows)
    funds = lenders[lenders.borrower == "CoreWeave"].fund.tolist()
    return df, funds


def demand_shortfall(e, wide):
    s = A["demand_shortfall"]
    rows = []
    for x in e[(e.link_type == "customer_commitment") & e.is_aggregate & e.amount_bn.notna()].itertuples():
        due = s["share_due_in_horizon"].get(x.filer, s["default_share_due_in_horizon"])
        lost = (1 - s["realised_share"]) * x.amount_bn * due
        rows.append({"scenario": "Demand shortfall", "party": x.filer, "source": "All customers",
                     "channel": "customer backlog", "exposure_bn": x.amount_bn * due, "loss_bn": lost,
                     "how": f"{1 - s['realised_share']:.0%} of the ${x.amount_bn * due:.0f}bn due in {A['horizon_years']} years not taken",
                     "link_id": x.link_id})
    return pd.DataFrame(rows)


def summarise(detail, wide):
    g = detail.groupby(["scenario", "party"], as_index=False).agg(loss_bn=("loss_bn", "sum"),
                                                                 exposure_bn=("exposure_bn", "sum"))
    g["equity_bn"] = g.party.map(wide.get("equity", pd.Series(dtype=float)))
    g["debt_bn"] = g.party.map(wide.get("debt", pd.Series(dtype=float)))
    g["op_cash_flow_bn"] = g.party.map(wide.get("operating_cash_flow_annual", pd.Series(dtype=float)))
    g["loss_pct_equity"] = (100 * g.loss_bn / g.equity_bn.where(g.equity_bn > 0)).round(1)
    g["loss_pct_2y_cash_flow"] = (100 * g.loss_bn / (A["horizon_years"] * g.op_cash_flow_bn)).round(1)
    limit = A["stressed_if_loss_over_pct_of_equity"]
    g["flag"] = ""
    g.loc[g.loss_pct_equity > limit, "flag"] = f"loss above {limit}% of equity"
    g.loc[g.equity_bn <= 0, "flag"] = "equity already negative"
    g.loc[g.equity_bn.isna(), "flag"] = "no public balance sheet"
    num = ["loss_bn", "exposure_bn", "equity_bn", "debt_bn", "op_cash_flow_bn"]
    g[num] = g[num].round(2)
    return g.sort_values(["scenario", "loss_bn"], ascending=[True, False]).reset_index(drop=True)


def main():
    e = pd.read_csv(PROCESSED_DIR / "network_links.csv")
    lenders = pd.read_csv(PROCESSED_DIR / "lender_mentions.csv")
    wide = equity_and_cash()
    cw, funds = coreweave_default(e, lenders)
    detail = pd.concat([lab_shock(e), cw, demand_shortfall(e, wide)], ignore_index=True)
    detail["loss_bn"] = detail.loss_bn.round(2)
    summary = summarise(detail, wide)

    with duckdb.connect(str(DB_PATH)) as con:
        for name, df in [("stress_detail", detail), ("stress_summary", summary)]:
            con.register("df", df)
            con.execute(f"CREATE OR REPLACE TABLE {name} AS SELECT * FROM df")
            con.unregister("df")
    detail.to_csv(PROCESSED_DIR / "stress_detail.csv", index=False)
    summary.to_csv(PROCESSED_DIR / "stress_summary.csv", index=False)

    pd.set_option("display.width", 200)
    for sc, g in summary.groupby("scenario", sort=False):
        print(f"\n== {sc}: total loss ${g.loss_bn.sum():.0f}bn ==")
        print(g[["party", "loss_bn", "equity_bn", "loss_pct_equity", "loss_pct_2y_cash_flow", "flag"]].to_string(index=False))
    print(f"\nAlso exposed to a CoreWeave default, amounts not yet extracted: {len(funds)} private credit funds")


if __name__ == "__main__":
    main()
