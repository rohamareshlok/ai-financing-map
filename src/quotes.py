"""Check that every quote the AI returns appears word for word in the filing it came from.

Only typography is forgiven (curly quotes, dashes, non-breaking spaces, line breaks). Changed words or
numbers fail. A link whose quote fails, or whose amount is not inside its quote, is rejected.
"""
import re

_TYPO = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-",
                       "−": "-", "\xa0": " ", " ": " ", " ": " "})


def normalise(s: str) -> str:
    s = s.translate(_TYPO)
    s = re.sub(r"\s*\|\s*", " ", s)  # table cell separators added when converting HTML to text
    return re.sub(r"\s+", " ", s).strip()


def quote_in_source(quote: str, source: str) -> bool:
    q = normalise(quote)
    return len(q) >= 20 and q in normalise(source)


def amount_in_quote(amount_text: str | None, quote: str) -> bool:
    """The amount as written (e.g. "$1.4 billion") must be inside the quote. No amount is allowed."""
    if not amount_text:
        return True
    return normalise(amount_text).lower() in normalise(quote).lower()


_AMOUNT = re.compile(r"\$\s?([\d,]+(?:\.\d+)?)\s*(trillion|billion|million|thousand)?", re.IGNORECASE)
_SCALE_BN = {"trillion": 1e3, "billion": 1.0, "million": 1e-3, "thousand": 1e-6}


def parse_amount_bn(amount_text: str | None):
    """'$22.4 billion' -> 22.4. Returns None when the text has no stated scale (e.g. a table figure
    whose units are in the table heading), because the scale can't be checked from the text alone."""
    if not amount_text:
        return None
    m = _AMOUNT.search(normalise(amount_text))
    if not m or not m.group(2):
        return None
    return float(m.group(1).replace(",", "")) * _SCALE_BN[m.group(2).lower()]


def amount_check(link: dict) -> str:
    """'ok', 'mismatch' (AI's $bn figure disagrees with the written amount) or 'not_checked'."""
    written, given = parse_amount_bn(link.get("amount_text")), link.get("amount_usd_bn")
    if written is None or given is None:
        return "not_checked"
    return "ok" if abs(written - given) <= 0.01 * max(abs(written), 1e-9) else "mismatch"


def check_link(link: dict, source: str) -> list[str]:
    """Return the reasons a link is rejected (empty list = accepted)."""
    problems = []
    if not quote_in_source(link.get("quote", ""), source):
        problems.append("quote not found word for word in the filing")
    if not amount_in_quote(link.get("amount_text"), link.get("quote", "")):
        problems.append("amount not inside the quote")
    return problems
