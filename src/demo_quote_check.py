"""Lesson 3 demo: watch the quote check accept a real link from Claude and catch four kinds of mistake.

It takes the first link Claude found in CoreWeave's 8-K of 14 December 2026 (the $4.347 billion loan you read in
lesson 2), then breaks it on purpose in four ways and runs the same check the project uses on every link.

Run:  python src/demo_quote_check.py
"""
import json

from quotes import amount_check, check_link
from sections import TEXT_DIR
from config import PROCESSED_DIR

ACCESSION = "0001769628-26-000496"


def show(title, link, filing):
    problems = check_link(link, filing)
    verdict = "ACCEPTED" if not problems else "REJECTED: " + "; ".join(problems)
    print(f"\n{title}")
    print(f"  quote:  \"{link['quote']}\"")
    print(f"  amount: {link['amount_text']}  ->  {link['amount_usd_bn']} billion")
    print(f"  result: {verdict}")
    print(f"  amount check: {amount_check(link)}")


def main():
    filing = (TEXT_DIR / f"{ACCESSION}.txt").read_text(encoding="utf-8")
    answer = json.loads((PROCESSED_DIR / "extractions" / f"{ACCESSION}-c1.json").read_text(encoding="utf-8"))
    real = answer["links"][0]
    print(f"Filing: CoreWeave 8-K, {ACCESSION}, {len(filing):,} characters of text")
    print(f"Claude's link: {real['filer_entity']} borrows from {real['counterparty']}")

    show("1. Claude's real answer", real, filing)
    show("2. One digit changed in the quote (a made-up number)",
         {**real, "quote": real["quote"].replace("4.347", "5.347"), "amount_text": "$5.347 billion"}, filing)
    show("3. A paraphrase instead of an exact quote",
         {**real, "quote": "CoreWeave borrowed $4.347 billion from Morgan Stanley"}, filing)
    show("4. An amount that is not in the quote",
         {**real, "amount_text": "$4.5 billion", "amount_usd_bn": 4.5}, filing)
    show("5. Right quote, wrong figure in billions",
         {**real, "amount_usd_bn": 43.47}, filing)


if __name__ == "__main__":
    main()
