import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from quotes import check_link, quote_in_source  # noqa: E402
from sections import cut_passages, html_to_text  # noqa: E402

SOURCE = ("In September 2026, we entered into a cloud services agreement with OpenAI under which OpenAI "
          "committed to purchase approximately $30.0 billion of compute capacity over five years.")


def test_exact_quote_passes():
    assert quote_in_source("OpenAI committed to purchase approximately $30.0 billion of compute capacity", SOURCE)


def test_typography_and_line_breaks_are_forgiven():
    quote = "OpenAI committed to purchase\napproximately $30.0 billion of compute capacity"
    assert quote_in_source(quote.replace(" ", " ", 1), SOURCE)


def test_changed_number_fails():
    assert not quote_in_source("OpenAI committed to purchase approximately $3.0 billion of compute capacity", SOURCE)


def test_paraphrase_fails():
    assert not quote_in_source("OpenAI agreed to buy about $30 billion of compute capacity", SOURCE)


def test_short_quote_fails():
    assert not quote_in_source("OpenAI", SOURCE)


def test_amount_must_be_inside_quote():
    link = {"quote": "we entered into a cloud services agreement with OpenAI", "amount_text": "$30.0 billion"}
    assert check_link(link, SOURCE) == ["amount not inside the quote"]


def test_good_link_accepted():
    link = {"quote": "OpenAI committed to purchase approximately $30.0 billion of compute capacity",
            "amount_text": "$30.0 billion"}
    assert check_link(link, SOURCE) == []


HTML = b"""<html><body>
<div style="display:none"><ix:header>HIDDEN XBRL DATA</ix:header></div>
<p>Item 2. Management's discussion.</p>
<p>Revenue grew.</p><p>Costs grew.</p><p>Headcount grew.</p><p>Offices opened.</p>
<p>Note 12. Commitments</p>
<p>As of September 30, 2026, our purchase obligations were $45.8 billion.</p>
<table><tr><td>2027</td><td>$10.1</td></tr></table>
<p>Weather was mild.</p><p>Staff were happy.</p><p>The canteen improved.</p><p>Parking expanded.</p>
</body></html>"""


def test_hidden_xbrl_removed_and_tables_kept():
    text = html_to_text(HTML)
    assert "HIDDEN XBRL DATA" not in text
    assert "2027 | $10.1" in text


def test_only_relevant_passages_kept():
    passages = cut_passages(html_to_text(HTML))
    joined = "\n".join(p["text"] for p in passages)
    assert "purchase obligations were $45.8 billion" in joined
    assert "Management's discussion" not in joined and "Parking expanded" not in joined


# ---------- amounts, keywords and the extraction step ----------
import json  # noqa: E402

import pandas as pd  # noqa: E402

import extract_links  # noqa: E402
from quotes import amount_check, parse_amount_bn  # noqa: E402
from sections import cut_passages as cut  # noqa: E402


def test_parse_amounts():
    assert parse_amount_bn("$22.4 billion") == 22.4
    assert parse_amount_bn("$500 million") == 0.5
    assert parse_amount_bn("$1,250") is None  # table figure: scale is in the heading, can't be checked


def test_amount_check():
    assert amount_check({"amount_text": "$22.4 billion", "amount_usd_bn": 22.4}) == "ok"
    assert amount_check({"amount_text": "$22.4 billion", "amount_usd_bn": 2.24}) == "mismatch"
    assert amount_check({"amount_text": None, "amount_usd_bn": None}) == "not_checked"


def test_own_name_is_not_a_keyword():
    text = "\n".join(["Filler line."] * 5 + ["CoreWeave reported results."] + ["Filler line."] * 5
                     + ["We signed a contract with Microsoft."] + ["Filler line."] * 5)
    kept = "\n".join(p["text"] for p in cut(text, own_ticker="CRWV"))
    assert "Microsoft" in kept and "CoreWeave reported" not in kept


def _answer(links, stop="end_turn"):
    return {"custom_id": "0001-26-000001-c1", "stop_reason": stop, "text": json.dumps({"links": links})}


def test_answer_links_checked_against_filing():
    good = {"quote": "OpenAI committed to purchase approximately $30.0 billion of compute capacity",
            "amount_text": "$30.0 billion", "amount_usd_bn": 30.0}
    made_up = {"quote": "OpenAI committed to purchase approximately $40.0 billion of compute capacity",
               "amount_text": "$40.0 billion", "amount_usd_bn": 40.0}
    rows, problem = extract_links.check_answer_links(_answer([good, made_up]), SOURCE)
    assert problem is None
    assert [r["status"] for r in rows] == ["accepted", "rejected"]
    assert rows[0]["link_id"] == "0001-26-000001-c1-1"


def test_refused_or_cut_off_answer_gives_no_links():
    rows, problem = extract_links.check_answer_links(_answer([], stop="max_tokens"), SOURCE)
    assert rows == [] and "max_tokens" in problem


def test_requests_split_long_filings(tmp_path, monkeypatch):
    monkeypatch.setattr(extract_links, "SECTIONS_DIR", tmp_path)
    passages = [{"first_line": i, "last_line": i, "text": "x" * 15_000} for i in range(5)]
    (tmp_path / "0001-26-000001.json").write_text(json.dumps({"passages": passages}))
    filings = pd.DataFrame([{"accession": "0001-26-000001", "ticker": "CRWV", "company": "CoreWeave",
                             "form": "10-Q", "period": "2026-09-30", "filed": "2026-11-10"}])
    reqs = extract_links.build_requests(filings)
    assert [r["custom_id"] for r in reqs] == ["0001-26-000001-c1", "0001-26-000001-c2", "0001-26-000001-c3"]
    assert all(len(r["user_text"]) < extract_links.CHUNK_CHARS + 2_000 for r in reqs)
    assert "[P5 | lines 4-4]" in reqs[-1]["user_text"]


def test_schema_is_strict():
    item = extract_links.SCHEMA["properties"]["links"]["items"]
    assert item["additionalProperties"] is False and set(item["required"]) == set(item["properties"])
