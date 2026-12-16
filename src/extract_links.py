"""AI step: Claude reads the cut passages and returns financing links, each with an exact quote.
Only links whose quote appears word for word in the filing are accepted.

Commands (run from the project folder with the project's Python):
  estimate               cost estimate for every filing. Free: it doesn't run the model.
  pilot [--yes]          run the latest report of CoreWeave, Oracle and Nvidia now, to check quality and cost
  batch-submit [--yes]   send all remaining filings as one batch at half price; results within 24 hours
  batch-collect          fetch the batch results once they are ready
  rebuild                recheck every saved answer and rebuild the tables (free)

Each answer is saved to its own file, so nothing is paid for twice.
"""
import argparse
import json
import random
import re
import sys

import anthropic
import duckdb
import pandas as pd
from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
from anthropic.types.messages.batch_create_params import Request

from config import DATA_DIR, DB_PATH, PROCESSED_DIR
from quotes import amount_check, check_link
from sections import COMPANY_NAMES, SECTIONS_DIR, TEXT_DIR

MODEL = "claude-opus-5-5"
EFFORT = "high"         # accuracy matters more than cost here; the pilot shows what it really costs
MAX_TOKENS = 16000
CHUNK_CHARS = 40_000    # passages per request, about 10,000 tokens
# US$ per million tokens for claude-opus-5-5 (Anthropic price list, November 2026). Batches cost half.
PRICE = {"input": 4.00, "cache_write": 5.00, "cache_read": 0.20, "output": 20.00}
BATCH_DISCOUNT = 0.5
ASSUMED_OUTPUT_TOKENS = 4000  # per request including thinking, until the pilot measures it
PILOT_TICKERS = ["CRWV", "ORCL", "NVDA"]
# Pinned so that a base URL set by another tool on this computer is never used by mistake.
API_BASE_URL = "https://api.anthropic.com"

ANSWERS_DIR = PROCESSED_DIR / "extractions"
BATCH_FILE = DATA_DIR / "batches.json"
HAND_CHECK_FILE = PROCESSED_DIR / "hand_check_30.csv"

SYSTEM_PROMPT = """You extract financing links from passages of one company's SEC filing. The links feed a research \
map of who would lose money, and how much, if the AI investment boom disappoints.

A financing link is a specific obligation or exposure between the filer (or its subsidiary or special purpose \
vehicle) and another party: a customer's committed spending or share of revenue, the filer's purchase, capacity or \
lease commitments, loans, credit facilities and notes (including named lenders and agents), guarantees, and equity \
investments in either direction.

Rules:
1. Use only the passages provided. Never add facts from your own knowledge, even about deals you know of.
2. quote: one continuous span copied character for character from a single passage, usually one sentence, long \
enough to show the link. It must contain the counterparty's name when the filing names it, and the amount when you \
report one. No ellipses, no joining of separate sentences, no corrections. Table cells appear separated by " | "; \
copy them as shown.
3. amount_text: the amount exactly as it appears inside the quote, or null. amount_usd_bn: that amount in US$ \
billions, applying any units stated in the passage (such as a table "in millions"), or null.
4. When the counterparty is not named (for example "a customer" or "Customer A"), set counterparty_named to false \
and describe it briefly in counterparty.
5. confidence is "stated" when the quote alone shows the link, and "implied" when you combined it with another \
passage; name that passage in note.
6. exposed_party is who loses if the other side fails to pay or perform: "filer" for customers' commitments, loans or \
guarantees the filer gave, and the filer's investments; "counterparty" for the filer's purchase commitments, leases \
and borrowings; otherwise "both" or "unclear".
7. Leave out generic risk wording, totals that combine unnamed counterparties (these are collected separately), and \
deals between other companies that do not involve the filer.
8. Report each link once, from its clearest passage. If there are no links, return an empty list."""

_NULL_STR = {"anyOf": [{"type": "string"}, {"type": "null"}]}
_NULL_NUM = {"anyOf": [{"type": "number"}, {"type": "null"}]}
LINK_FIELDS = {
    "passage_id": {"type": "string"},
    "quote": {"type": "string"},
    "counterparty": {"type": "string"},
    "counterparty_named": {"type": "boolean"},
    "filer_entity": _NULL_STR,
    "link_type": {"type": "string", "enum": [
        "customer_commitment", "revenue_concentration", "purchase_commitment", "lease", "borrowing", "lending",
        "guarantee_given", "guarantee_received", "equity_investment_made", "equity_investment_received", "other"]},
    "exposed_party": {"type": "string", "enum": ["filer", "counterparty", "both", "unclear"]},
    "amount_text": _NULL_STR,
    "amount_usd_bn": _NULL_NUM,
    "amount_basis": {"type": "string", "enum": [
        "total_commitment", "maximum", "outstanding_or_drawn", "annual", "other", "none"]},
    "share_text": _NULL_STR,
    "period_or_date": _NULL_STR,
    "confidence": {"type": "string", "enum": ["stated", "implied"]},
    "note": _NULL_STR,
}
SCHEMA = {
    "type": "object",
    "properties": {"links": {"type": "array", "items": {
        "type": "object", "properties": LINK_FIELDS, "required": list(LINK_FIELDS), "additionalProperties": False}}},
    "required": ["links"],
    "additionalProperties": False,
}


# ---------- building requests ----------

def load_filings():
    with duckdb.connect(str(DB_PATH), read_only=True) as con:
        return con.execute("SELECT * FROM filings").df()


def build_requests(filings):
    reqs = []
    for f in filings.itertuples():
        path = SECTIONS_DIR / f"{f.accession}.json"
        if not path.exists():
            continue
        passages = json.loads(path.read_text(encoding="utf-8"))["passages"]
        chunks, current, size = [], [], 0
        for i, p in enumerate(passages, 1):
            block = f"[P{i} | lines {p['first_line']}-{p['last_line']}]\n{p['text']}"
            if current and size + len(block) > CHUNK_CHARS:
                chunks.append(current)
                current, size = [], 0
            current.append(block)
            size += len(block)
        if current:
            chunks.append(current)
        for k, blocks in enumerate(chunks, 1):
            header = (f"Filer: {f.company} (ticker {f.ticker})\nForm: {f.form}, period {f.period or 'n/a'}, "
                      f"filed {f.filed}\nPart {k} of {len(chunks)}. Passages:\n\n")
            reqs.append({"custom_id": f"{f.accession}-c{k}", "accession": f.accession, "ticker": f.ticker,
                         "user_text": header + "\n\n".join(blocks)})
    return reqs


def request_params(user_text):
    return {
        "model": MODEL,
        "max_tokens": MAX_TOKENS,
        "system": [{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
        "messages": [{"role": "user", "content": user_text}],
        "output_config": {"effort": EFFORT, "format": {"type": "json_schema", "schema": SCHEMA}},
    }


def answered_ids():
    return {p.stem for p in ANSWERS_DIR.glob("*.json")} if ANSWERS_DIR.exists() else set()


# ---------- cost ----------

def measured_output_tokens():
    usage = [json.loads(p.read_text(encoding="utf-8"))["usage"] for p in ANSWERS_DIR.glob("*.json")] \
        if ANSWERS_DIR.exists() else []
    usage = [u for u in usage if u]
    if not usage:
        return ASSUMED_OUTPUT_TOKENS, "assumed"
    return sum(u["output_tokens"] for u in usage) / len(usage), f"measured on {len(usage)} answers"


def input_tokens(reqs, client):
    """Exact count on a sample with the free token counter if signed in; otherwise ~4 characters per token."""
    chars = sum(len(r["user_text"]) for r in reqs)
    overhead = len(SYSTEM_PROMPT) + len(json.dumps(SCHEMA))
    if client is not None:
        sample = reqs[:: max(1, len(reqs) // 10)][:10]
        try:
            counted = sum(client.messages.count_tokens(
                **{k: v for k, v in request_params(r["user_text"]).items() if k != "max_tokens"}).input_tokens
                for r in sample)
            per_char = counted / sum(len(r["user_text"]) + overhead for r in sample)
            return per_char * (chars + overhead * len(reqs)), f"counted on {len(sample)} requests"
        except anthropic.AuthenticationError:
            print("Sign-in was refused, so using a rough count.", file=sys.stderr)
        except TypeError:  # raised by the SDK before sending when no sign-in or key exists
            pass
    return (chars + overhead * len(reqs)) / 4, "rough, about 4 characters per token"


def cost_usd(tokens_in, tokens_out, batch):
    cost = (tokens_in * PRICE["input"] + tokens_out * PRICE["output"]) / 1e6
    return cost * (BATCH_DISCOUNT if batch else 1)


def usage_cost(usage, batch):
    cost = (usage.get("input_tokens", 0) * PRICE["input"]
            + (usage.get("cache_creation_input_tokens") or 0) * PRICE["cache_write"]
            + (usage.get("cache_read_input_tokens") or 0) * PRICE["cache_read"]
            + usage.get("output_tokens", 0) * PRICE["output"]) / 1e6
    return cost * (BATCH_DISCOUNT if batch else 1)


def print_estimate(reqs, client, label):
    tin, how_in = input_tokens(reqs, client)
    tout_each, how_out = measured_output_tokens()
    tout = tout_each * len(reqs)
    print(f"{label}: {len({r['accession'] for r in reqs})} filings in {len(reqs)} requests")
    print(f"  input  {tin:>12,.0f} tokens ({how_in})")
    print(f"  output {tout:>12,.0f} tokens ({tout_each:,.0f} each, {how_out}, includes the model's thinking)")
    print(f"  cost   ${cost_usd(tin, tout, False):,.2f} sent straight away, ${cost_usd(tin, tout, True):,.2f} as a batch")
    return cost_usd(tin, tout, False)


def make_client():
    """None when no sign-in exists, so the free estimate still works."""
    client = anthropic.Anthropic(base_url=API_BASE_URL)
    try:
        client.messages.count_tokens(model=MODEL, messages=[{"role": "user", "content": "test"}])
        return client
    except TypeError:
        return None
    except anthropic.AuthenticationError:
        print("Your Anthropic sign-in or key was refused.", file=sys.stderr)
        return None


def confirm(question, yes):
    if yes:
        return True
    return input(f"{question} [y/N] ").strip().lower() == "y"


# ---------- running ----------

def save_answer(req_or_id, message, mode):
    custom_id = req_or_id["custom_id"] if isinstance(req_or_id, dict) else req_or_id
    text = next((b.text for b in message.content if b.type == "text"), None)
    record = {"custom_id": custom_id, "mode": mode, "model": message.model, "stop_reason": message.stop_reason,
              "request_id": getattr(message, "_request_id", None), "text": text,
              "usage": message.usage.to_dict() if message.usage else None}
    ANSWERS_DIR.mkdir(parents=True, exist_ok=True)
    (ANSWERS_DIR / f"{custom_id}.json").write_text(json.dumps(record, indent=1), encoding="utf-8")
    return record


def cmd_estimate(args):
    reqs = build_requests(load_filings())
    if not reqs:
        sys.exit("No passages yet: run download_filings.py and then sections.py first.")
    print_estimate(reqs, make_client(), "All filings")
    print("Prompt caching of the instructions would lower this slightly; the estimate leaves it out.")


def cmd_pilot(args):
    filings = load_filings()
    reports = filings[filings.form.str.startswith(("10-Q", "10-K")) & filings.ticker.isin(PILOT_TICKERS)]
    latest = reports.sort_values("filed").groupby("ticker").tail(1)
    done = answered_ids()
    reqs = [r for r in build_requests(latest) if r["custom_id"] not in done]
    if not reqs:
        sys.exit("Nothing to run: the pilot filings are already answered, or not downloaded and cut yet.")
    client = make_client()
    if client is None:
        sys.exit("Sign in first (see README), then rerun.")
    print_estimate(reqs, client, "Pilot")
    if not confirm("Run the pilot now? This is charged to your Anthropic account.", args.yes):
        sys.exit("Stopped; nothing was sent.")
    for r in reqs:
        try:
            message = client.beta.messages.create(
                **request_params(r["user_text"]),
                betas=["server-side-fallback-2026-07-01"], fallbacks="default")  # retry a refusal on another model
        except anthropic.RateLimitError:
            sys.exit("Rate limited even after retries. Rerun later; finished requests are kept.")
        except anthropic.BadRequestError as e:
            sys.exit(f"The request was rejected, so stopping: {e.message}")
        except anthropic.APIStatusError as e:
            print(f"{r['custom_id']}: API error {e.status_code}, skipped; rerun to retry.")
            continue
        except anthropic.APIConnectionError:
            sys.exit("Network error. Rerun later; finished requests are kept.")
        rec = save_answer(r, message, "direct")
        print(f"{r['custom_id']}: {rec['stop_reason']}, {message.usage.output_tokens:,} output tokens, "
              f"${usage_cost(rec['usage'], False):.2f}")
    rebuild()


def cmd_batch_submit(args):
    done = answered_ids()
    reqs = [r for r in build_requests(load_filings()) if r["custom_id"] not in done]
    if not reqs:
        sys.exit("Nothing to send: every filing is answered, or none are downloaded and cut yet.")
    client = make_client()
    if client is None:
        sys.exit("Sign in first (see README), then rerun.")
    print_estimate(reqs, client, "Batch")
    if not confirm("Send this batch now? This is charged to your Anthropic account.", args.yes):
        sys.exit("Stopped; nothing was sent.")
    batch = client.messages.batches.create(requests=[
        Request(custom_id=r["custom_id"], params=MessageCreateParamsNonStreaming(**request_params(r["user_text"])))
        for r in reqs])
    batches = json.loads(BATCH_FILE.read_text()) if BATCH_FILE.exists() else []
    batches.append({"id": batch.id, "requests": len(reqs), "collected": False})
    BATCH_FILE.write_text(json.dumps(batches, indent=1))
    print(f"Sent batch {batch.id} with {len(reqs)} requests. Run batch-collect later (usually within an hour).")


def cmd_batch_collect(args):
    batches = json.loads(BATCH_FILE.read_text()) if BATCH_FILE.exists() else []
    pending = [b for b in batches if not b["collected"]]
    if not pending:
        sys.exit("No batches waiting.")
    client = anthropic.Anthropic(base_url=API_BASE_URL)
    for b in pending:
        status = client.messages.batches.retrieve(b["id"])
        if status.processing_status != "ended":
            print(f"{b['id']}: still {status.processing_status} ({status.request_counts.processing} in progress)")
            continue
        problems = 0
        for result in client.messages.batches.results(b["id"]):
            if result.result.type == "succeeded":
                save_answer(result.custom_id, result.result.message, "batch")
            else:
                problems += 1
                print(f"{result.custom_id}: {result.result.type}; it will be included in the next batch-submit")
        b["collected"] = True
        print(f"{b['id']}: collected, {problems} requests to resend")
    BATCH_FILE.write_text(json.dumps(batches, indent=1))
    rebuild()


# ---------- checking ----------

def check_answer_links(answer, source_text):
    """Turn one saved answer into link rows, each accepted or rejected with reasons."""
    if answer.get("links") is not None:  # recorded in Claude Code
        links = answer["links"]
    elif answer["stop_reason"] not in ("end_turn", "stop_sequence") or not answer["text"]:
        return [], f"no usable answer ({answer['stop_reason']})"
    else:
        try:
            links = json.loads(answer["text"])["links"]
        except (json.JSONDecodeError, KeyError, TypeError):
            return [], "answer was not valid JSON"
    rows = []
    for n, link in enumerate(links, 1):
        problems = check_link(link, source_text)
        rows.append({**link, "link_id": f"{answer['custom_id']}-{n}",
                     "status": "rejected" if problems else "accepted",
                     "reject_reasons": "; ".join(problems) or None, "amount_check": amount_check(link)})
    return rows, None


def rebuild():
    if not ANSWERS_DIR.exists():
        sys.exit("No answers saved yet.")
    filings = load_filings().set_index("accession")
    rows, usage_rows = [], []
    for path in sorted(ANSWERS_DIR.glob("*.json")):
        answer = json.loads(path.read_text(encoding="utf-8"))
        accession = answer["custom_id"].rsplit("-c", 1)[0]
        f = filings.loc[accession]
        source = (TEXT_DIR / f"{accession}.txt").read_text(encoding="utf-8")
        links, problem = check_answer_links(answer, source)
        rows += [{"ticker": f.ticker, "company": f.company, "form": f.form, "filed": f.filed,
                  "accession": accession, "url": f.url, **link} for link in links]
        u = answer["usage"] or {}
        usage_rows.append({"custom_id": answer["custom_id"], "mode": answer["mode"], "model": answer["model"],
                           "stop_reason": answer["stop_reason"], "problem": problem, "links": len(links),
                           "input_tokens": u.get("input_tokens"), "output_tokens": u.get("output_tokens"),
                           "cache_read_input_tokens": u.get("cache_read_input_tokens"),
                           "cost_usd": round(usage_cost(u, answer["mode"] == "batch"), 4)})
    links_df = pd.DataFrame(rows)
    usage_df = pd.DataFrame(usage_rows)
    with duckdb.connect(str(DB_PATH)) as con:
        con.execute("CREATE OR REPLACE TABLE extraction_usage AS SELECT * FROM usage_df")
        if not links_df.empty:
            con.execute("CREATE OR REPLACE TABLE links_all AS SELECT * FROM links_df")
    accepted = links_df[links_df.status == "accepted"] if not links_df.empty else links_df
    if not links_df.empty:
        accepted.to_csv(PROCESSED_DIR / "links_accepted.csv", index=False)
        links_df[links_df.status == "rejected"].to_csv(PROCESSED_DIR / "links_rejected.csv", index=False)

    print(f"\n{len(usage_df)} answers, ${usage_df.cost_usd.sum():.2f} spent in total.")
    if links_df.empty:
        print("No links found yet.")
        return
    print(f"{len(links_df)} links found: {len(accepted)} accepted, {len(links_df) - len(accepted)} rejected.")
    if len(links_df) > len(accepted):
        print(links_df.reject_reasons.value_counts().to_string())
    print(f"Amount checks: {links_df.amount_check.value_counts().to_dict()}")
    write_hand_check(accepted)


def write_hand_check(accepted):
    """30 random accepted links for the owner to check by hand. Never overwritten once created."""
    if HAND_CHECK_FILE.exists():
        print(f"Hand-check file already exists, left unchanged: {HAND_CHECK_FILE}")
        return
    if len(accepted) < 30:
        print(f"Hand-check sample waits for 30 accepted links (have {len(accepted)}).")
        return
    sample = accepted.loc[random.Random(42).sample(list(accepted.index), 30)]
    cols = ["link_id", "ticker", "form", "counterparty", "link_type", "exposed_party", "amount_text",
            "amount_usd_bn", "confidence", "quote", "url"]
    sample[cols].assign(your_verdict="", your_note="").to_csv(HAND_CHECK_FILE, index=False)
    print(f"Hand-check sample written: {HAND_CHECK_FILE}. Mark each row correct, partly or wrong.")


# ---------- free route: reading packs for Claude in Claude Code ----------
# Version 1 reads every 8-K, and from each company's latest 10-K or 10-Q only the passages that contain an
# amount and either a company or lender name or a financing term. Claude reads each pack in Claude Code and
# saves its answer in the same format as the API route, so the same quote checks apply.

READING_DIR = PROCESSED_DIR / "reading"
_AMOUNT_OR_SHARE = re.compile(r"\$\s?[\d,.]+|\d+(\.\d+)?%")
_FINANCING_TERMS = re.compile(
    r"credit agreement|credit facilit|term loan|delayed draw|senior (secured |unsecured )?notes|"
    r"purchase (commitment|obligation)|remaining performance obligation|accounted for (approximately )?\d+%|"
    r"significant customer|customer concentration|not yet commenced|guarantee|equity (investment|method)|"
    r"variable interest|special purpose|joint venture", re.IGNORECASE)
_NAMES = re.compile("|".join(list(COMPANY_NAMES.values()) + [
    r"OpenAI", r"Anthropic", r"\bxAI\b", r"Blue Owl", r"Blackstone", r"SoftBank", r"Stargate", r"Morgan Stanley",
    r"JPMorgan", r"Goldman", r"MUFG", r"Citi", r"Bank of America", r"Wells Fargo", r"Magnetar", r"BlackRock",
    r"Apollo", r"PIMCO", r"Brookfield", r"Crusoe", r"Mistral"]), re.IGNORECASE)


_ITEM_LINE = re.compile(r"^(?:Item\s*)?(\d\.\d{2})\.?(?:\s|$)", re.IGNORECASE)
_DEAL_ITEMS = {"1.01", "2.03", "2.04"}


def eight_k_items(text):
    """The full text of items 1.01, 2.03 and 2.04 of an 8-K, each as one passage.
    8-Ks are short and keyword cutting can miss their point, so these items are read whole."""
    lines = text.splitlines()
    starts = [(i, m.group(1)) for i, ln in enumerate(lines) if (m := _ITEM_LINE.match(ln.strip()))]
    # Some 8-Ks open with a table of contents that also lists the items and "Signatures", so the signature
    # block is the last such line, and each item keeps its longest occurrence.
    sig = max((i for i, ln in enumerate(lines) if ln.strip().upper().startswith("SIGNATURE")), default=len(lines))
    best = {}
    for n, (i, item) in enumerate(starts):
        if item not in _DEAL_ITEMS or i >= sig:
            continue
        end = min(starts[n + 1][0] if n + 1 < len(starts) else len(lines), sig)
        p = {"id": f"Item {item}", "first_line": i + 1, "last_line": end, "text": "\n".join(lines[i:end])}
        if len(p["text"]) > len(best.get(item, {"text": ""})["text"]):
            best[item] = p
    return sorted(best.values(), key=lambda p: p["first_line"])


def reading_scope(filings):
    reports = filings[filings.form.str.startswith(("10-K", "10-Q"))].sort_values("filed").groupby("ticker").tail(1)
    events = filings[filings.form.str.startswith("8-K")]
    return pd.concat([events, reports])


def cmd_pack(args):
    READING_DIR.mkdir(parents=True, exist_ok=True)
    scope = reading_scope(load_filings())
    total = 0
    for f in scope.sort_values(["ticker", "filed"]).itertuples():
        blocks = []
        if f.form.startswith("8-K"):
            for p in eight_k_items((TEXT_DIR / f"{f.accession}.txt").read_text(encoding="utf-8")):
                blocks.append(f"[{p['id']} | lines {p['first_line']}-{p['last_line']}]\n{p['text']}")
        else:
            passages = json.loads((SECTIONS_DIR / f"{f.accession}.json").read_text(encoding="utf-8"))["passages"]
            for i, p in enumerate(passages, 1):
                t = p["text"]
                if _AMOUNT_OR_SHARE.search(t) and (_NAMES.search(t) or _FINANCING_TERMS.search(t)):
                    blocks.append(f"[P{i} | lines {p['first_line']}-{p['last_line']}]\n{t}")
        header = f"Filer: {f.company} ({f.ticker}) | {f.form} filed {f.filed} | items {f.items or '-'} | {f.accession}\n\n"
        text = header + "\n\n".join(blocks)
        (READING_DIR / f"{f.accession}.txt").write_text(text, encoding="utf-8")
        total += len(text)
        print(f"{f.ticker:5} {f.form:6} {f.filed} {f.accession}  {len(text):>7,} chars")
    print(f"{len(scope)} packs, {total:,} characters, in {READING_DIR}")


_SHORT_KEYS = {"p": "passage_id", "q": "quote", "cp": "counterparty", "named": "counterparty_named",
               "fe": "filer_entity", "type": "link_type", "exp": "exposed_party", "amt": "amount_text",
               "bn": "amount_usd_bn", "basis": "amount_basis", "share": "share_text", "date": "period_or_date",
               "conf": "confidence", "note": "note"}


def full_link(short):
    """Expand Claude's compact notation into the same fields the API route returns, and validate it."""
    link = {_SHORT_KEYS.get(k, k): v for k, v in short.items()}
    link.setdefault("counterparty_named", True)
    link.setdefault("confidence", "stated")
    link.setdefault("amount_basis", "total_commitment" if link.get("amount_text") else "none")
    for field in LINK_FIELDS:
        link.setdefault(field, None)
    unknown = set(link) - set(LINK_FIELDS)
    if unknown:
        raise ValueError(f"unknown fields {unknown}")
    for field, spec in LINK_FIELDS.items():
        if "enum" in spec and link[field] not in spec["enum"]:
            raise ValueError(f"{field}={link[field]!r} not one of {spec['enum']}")
    return link


def cmd_record(args):
    """Save answers written by Claude in Claude Code: a JSON file mapping accession -> list of links."""
    answers = json.loads(open(args.file, encoding="utf-8").read())
    ANSWERS_DIR.mkdir(parents=True, exist_ok=True)
    for accession, links in answers.items():
        record = {"custom_id": f"{accession}-c1", "mode": "claude-code", "model": f"{MODEL} in Claude Code",
                  "stop_reason": "end_turn", "request_id": None, "usage": None, "text": None,
                  "links": [full_link(s) for s in links]}
        (ANSWERS_DIR / f"{accession}-c1.json").write_text(json.dumps(record, indent=1), encoding="utf-8")
    print(f"Recorded answers for {len(answers)} filings.")
    rebuild()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["estimate", "pilot", "batch-submit", "batch-collect", "rebuild", "pack",
                                            "record"])
    parser.add_argument("file", nargs="?", help="for record: JSON file of answers")
    parser.add_argument("--yes", action="store_true", help="don't ask before spending")
    args = parser.parse_args()
    {"estimate": cmd_estimate, "pilot": cmd_pilot, "batch-submit": cmd_batch_submit,
     "batch-collect": cmd_batch_collect, "rebuild": lambda a: rebuild(), "pack": cmd_pack,
     "record": cmd_record}[args.command](args)


if __name__ == "__main__":
    main()
