"""Tests for the 8-K item reader, the free-route answer format, and the network rules."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from build_network import edge_for, node_for  # noqa: E402
from extract_links import eight_k_items, full_link  # noqa: E402
from make_dashboard import nice_max  # noqa: E402

EIGHT_K = """FORM 8-K
Item 1.01 Entry into a Material Definitive Agreement
Item 2.03 Creation of a Direct Financial Obligation
Signatures
Item 1.01 Entry into a Material Definitive Agreement.
On December 11, 2026, the Borrower entered into a credit agreement providing for a $4.347 billion
delayed draw term loan facility with Morgan Stanley Senior Funding, Inc. as administrative agent.
Item 2.03 Creation of a Direct Financial Obligation.
The information in Item 1.01 is incorporated by reference.
Item 9.01 Financial Statements and Exhibits.
Exhibit 10.1
SIGNATURE
Pursuant to the requirements of the Securities Exchange Act of 1934 ...
"""


def test_8k_items_skip_contents_page_and_keep_whole_item():
    items = {p["id"]: p["text"] for p in eight_k_items(EIGHT_K)}
    assert set(items) == {"Item 1.01", "Item 2.03"}          # 9.01 is not a deal item
    assert "$4.347 billion" in items["Item 1.01"]              # the real item, not the contents line
    assert "Exhibit" not in items["Item 2.03"]                 # stops at the next item


def test_short_answer_expands_with_defaults():
    link = full_link({"p": "Item 1.01", "q": "a quote", "cp": "Morgan Stanley", "type": "borrowing",
                      "exp": "counterparty", "amt": "$4.347 billion", "bn": 4.347})
    assert link["counterparty"] == "Morgan Stanley"
    assert link["amount_basis"] == "total_commitment"
    assert link["counterparty_named"] is True and link["confidence"] == "stated"


def test_short_answer_rejects_unknown_type():
    with pytest.raises(ValueError):
        full_link({"q": "a quote", "cp": "X", "type": "loan", "exp": "filer"})


@pytest.mark.parametrize("text, node", [
    ("OpenAI (OpenAI's share not stated)", "OpenAI"),
    ("Google Cloud and other customers (not named; the report does not name Anthropic or OpenAI)", "Unnamed customers"),
    ("Lenders to CoreWeave's special-purpose borrower (not named)", "Unnamed lenders"),
    ("CoreWeave, Inc.", "CoreWeave"),
    ("Bondholders (trustee: U.S. Bank Trust Company)", "Bond and note investors (unnamed)"),
])
def test_counterparty_names_map_to_nodes(text, node):
    assert node_for(text)[0] == node


def _row(link_type, ticker="MSFT", exposed_party="filer"):
    return SimpleNamespace(link_type=link_type, ticker=ticker, exposed_party=exposed_party)


def test_exposure_direction():
    assert edge_for(_row("customer_commitment"), "Microsoft", "OpenAI") == ("Microsoft", "OpenAI")
    assert edge_for(_row("borrowing"), "Oracle", "Bondholders") == ("Bondholders", "Oracle")
    # A lease puts the landlord at risk: the filer is the landlord for data centre owners, the tenant otherwise.
    assert edge_for(_row("lease", "APLD"), "Applied Digital", "CoreWeave") == ("Applied Digital", "CoreWeave")
    assert edge_for(_row("lease", "META"), "Meta", "Landlords") == ("Landlords", "Meta")
    assert edge_for(_row("guarantee_received"), "CoreWeave", "Bank") is None


def test_axis_tops_are_round():
    assert nice_max(46.9) == (50, [0, 10, 20, 30, 40, 50])
    assert nice_max(24)[0] == 25


def test_review_fixes_are_explained_and_their_evidence_is_in_the_filing():
    from build_network import REVIEW_FIXES
    from quotes import quote_in_source
    from sections import TEXT_DIR
    for link_id, fix in REVIEW_FIXES.items():
        assert fix["why"], link_id
        if "evidence" in fix:
            acc, sentence = fix["evidence"]
            path = TEXT_DIR / f"{acc}.txt"
            if path.exists():  # the filings are local data, not part of the repository
                assert quote_in_source(sentence, path.read_text(encoding="utf-8")), link_id


def test_apply_review_fixes_marks_repaid_and_refuses_unknown_links(monkeypatch):
    import pandas as pd
    import build_network as bn
    monkeypatch.setattr(bn, "REVIEW_FIXES", {"a": {"status": "repaid", "why": "repaid in May"}})
    out = bn.apply_review_fixes(pd.DataFrame({"link_id": ["a", "b"]}))
    assert list(out.status) == ["repaid", "live"] and out.review_fix.iloc[0] == "repaid in May"
    monkeypatch.setattr(bn, "REVIEW_FIXES", {"missing": {"status": "repaid", "why": "x"}})
    with pytest.raises(SystemExit):
        bn.apply_review_fixes(pd.DataFrame({"link_id": ["a"]}))
