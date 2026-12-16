"""Turn filing HTML into plain text, and cut out only the passages about commitments, debt and counterparties.

The AI reads these passages, not whole filings: that keeps cost down and keeps every quote checkable
against the full text saved next to them.

Run:  <venv python> src/sections.py
"""
import json
import re

import duckdb
from lxml import html as lxml_html

from config import DB_PATH, PROCESSED_DIR, RAW_DIR
from download_filings import local_path

TEXT_DIR = RAW_DIR / "text"
SECTIONS_DIR = PROCESSED_DIR / "sections"

BLOCK_TAGS = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table", "section"}
CELL_TAGS = {"td", "th"}

# A passage is kept if any line in it matches one of these.
GENERIC_KEYWORDS = [
    r"remaining performance obligation", r"purchase (commitment|obligation)", r"non-?cancel+able",
    r"not yet commenced", r"have not commenced", r"guarantee", r"backstop", r"take-or-pay",
    r"credit (agreement|facility)", r"term loan", r"delayed draw", r"revolving", r"senior (secured |unsecured )?notes",
    r"administrative agent", r"collateral agent", r"lenders?\b", r"special purpose", r"variable interest entit",
    r"joint venture", r"significant customer", r"concentration", r"accounted for (approximately )?\d+%",
    r"related part", r"equity (investment|method)", r"strategic (partnership|investment|agreement)",
    r"master services agreement", r"compute capacity", r"data cent(er|re) lease",
    r"OpenAI", r"Anthropic", r"\bxAI\b", r"Blue Owl", r"Blackstone", r"SoftBank", r"Stargate",
]
# Names of the companies in scope. A filing's own name appears on almost every page, so it is not a keyword there.
COMPANY_NAMES = {
    "MSFT": r"Microsoft", "AMZN": r"Amazon|\bAWS\b", "GOOGL": r"Google|Alphabet", "META": r"Meta Platforms",
    "ORCL": r"Oracle", "NVDA": r"Nvidia", "AMD": r"\bAMD\b|Advanced Micro Devices", "AVGO": r"Broadcom",
    "CRWV": r"CoreWeave", "APLD": r"Applied Digital", "CORZ": r"Core Scientific",
}


def keywords_for(own_ticker=None):
    names = [p for t, p in COMPANY_NAMES.items() if t != own_ticker]
    return re.compile("|".join(GENERIC_KEYWORDS + names), re.IGNORECASE)
WINDOW = 2          # lines of context kept either side of a match
MAX_PASSAGE = 6000  # characters; very long passages are split


def html_to_text(raw: bytes) -> str:
    doc = lxml_html.fromstring(raw)
    for el in list(doc.iter()):
        tag = el.tag.lower() if isinstance(el.tag, str) else ""
        style = (el.get("style") or "").replace(" ", "").lower()
        if tag in ("script", "style") or tag.endswith("header") and "ix" in tag or "display:none" in style:
            el.drop_tree()  # hidden inline-XBRL data and scripts are not part of the readable filing
    for el in doc.iter():
        tag = el.tag.lower() if isinstance(el.tag, str) else ""
        if tag in BLOCK_TAGS:
            el.tail = "\n" + (el.tail or "")
        elif tag in CELL_TAGS:
            el.tail = " | " + (el.tail or "")
    text = doc.text_content().replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", ln).strip(" |") for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def cut_passages(text: str, own_ticker=None):
    keywords = keywords_for(own_ticker)
    lines = text.splitlines()
    hits = [i for i, ln in enumerate(lines) if keywords.search(ln)]
    spans = []
    for i in hits:
        lo, hi = max(0, i - WINDOW), min(len(lines) - 1, i + WINDOW)
        if spans and lo <= spans[-1][1] + 1:
            spans[-1][1] = max(spans[-1][1], hi)
        else:
            spans.append([lo, hi])
    passages = []
    for lo, hi in spans:
        body = "\n".join(lines[lo:hi + 1])
        for k in range(0, len(body), MAX_PASSAGE):
            passages.append({"first_line": lo + 1, "last_line": hi + 1, "text": body[k:k + MAX_PASSAGE]})
    return passages


def main():
    TEXT_DIR.mkdir(parents=True, exist_ok=True)
    SECTIONS_DIR.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(DB_PATH), read_only=True) as con:
        manifest = con.execute("SELECT ticker, accession, document, form FROM filings").df()
    stats, missing = [], 0
    for row in manifest.itertuples():
        src = local_path(row.ticker, row.accession, row.document)
        if not src.exists():
            missing += 1
            continue
        text = html_to_text(src.read_bytes())
        (TEXT_DIR / f"{row.accession}.txt").write_text(text, encoding="utf-8")
        passages = cut_passages(text, own_ticker=row.ticker)
        (SECTIONS_DIR / f"{row.accession}.json").write_text(json.dumps(
            {"ticker": row.ticker, "accession": row.accession, "form": row.form, "passages": passages}), encoding="utf-8")
        stats.append((row.ticker, row.form, len(text), sum(len(p["text"]) for p in passages), len(passages)))
    if missing:
        print(f"{missing} filings not downloaded yet; run download_filings.py first.")
    if stats:
        full = sum(s[2] for s in stats)
        kept = sum(s[3] for s in stats)
        print(f"{len(stats)} filings: {full / 1e6:.1f}M characters in total, {kept / 1e6:.1f}M kept "
              f"({kept / full:.0%}) in {sum(s[4] for s in stats):,} passages.")


if __name__ == "__main__":
    main()
