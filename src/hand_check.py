"""The hand-check: a person marks 30 random links, to test what the automatic quote check cannot see (meaning).

  python src/hand_check.py page            writes study/hand_check.html, a page for marking the 30 links
  python src/hand_check.py import [file]   reads the results the page saved (newest in Downloads by default),
                                           fills in hand_check_30.csv and prints the score

For each link the page shows what Claude claimed in plain words, and the quote highlighted inside its
paragraph from the filing. The person decides: correct, partly right, or wrong.
"""
import argparse
import json
import sys
from pathlib import Path

import pandas as pd

from config import PROCESSED_DIR, PROJECT_DIR
from extract_links import HAND_CHECK_FILE
from make_dashboard import TYPE_LABEL, bn
from quotes import normalise
from sections import TEXT_DIR

PAGE = PROJECT_DIR / "study" / "hand_check.html"
DOWNLOADS = Path.home() / "Downloads"


def context(quote, source, width=650):
    """The quote and the text around it, from the same cleaned-up text the quote check uses."""
    src, q = normalise(source), normalise(quote)
    i = src.find(q)
    if i < 0:
        return None
    a, b = max(0, i - width), min(len(src), i + len(q) + width)
    a = src.rfind(" ", 0, a) + 1 if a else 0
    b2 = src.find(" ", b)
    b = len(src) if b2 < 0 or b == len(src) else b2
    return {"before": ("… " if a else "") + src[a:i], "quote": q, "after": src[i + len(q):b] + (" …" if b < len(src) else "")}


def cmd_page(_):
    sample = pd.read_csv(HAND_CHECK_FILE)
    links = pd.read_csv(PROCESSED_DIR / "links_accepted.csv").set_index("link_id")
    net = pd.read_csv(PROCESSED_DIR / "network_links.csv").set_index("link_id")
    cards = []
    for n, s in enumerate(sample.itertuples(), 1):
        l, k = links.loc[s.link_id], net.loc[s.link_id]
        source = (TEXT_DIR / f"{l.accession}.txt").read_text(encoding="utf-8")
        who = {"filer": l.filer_entity if isinstance(l.filer_entity, str) else l.company,
               "counterparty": l.counterparty, "both": "Both sides", "unclear": "Not clear from the quote"}
        if bool(k.is_aggregate):
            drawn = "Not drawn as a line in the network: it is a company total, used only in the gap measure and the demand test."
        elif isinstance(k.exposed, str):
            drawn = f"{k.exposed} could lose money if {k.risk_source} cannot pay."
        else:
            drawn = "Not drawn as a line in the network: it protects the company rather than exposing it."
        cards.append({
            "n": n, "id": s.link_id, "ltype": l.link_type, "landlord": l.ticker in ("APLD", "CORZ"), "company": l.company, "form": l.form, "filed": l.filed, "url": l.url,
            "type": TYPE_LABEL.get(l.link_type, l.link_type), "party": l.counterparty,
            "entity": l.filer_entity if isinstance(l.filer_entity, str) else l.company,
            "amount": (f"{l.amount_text} (read as {bn(l.amount_usd_bn)})" if isinstance(l.amount_text, str) and pd.notna(l.amount_usd_bn)
                       else l.amount_text if isinstance(l.amount_text, str) else "None stated"),
            "loser": who.get(l.exposed_party, l.exposed_party), "drawn": drawn,
            "note": l.note if isinstance(l.note, str) else "", "ctx": context(l.quote, source),
            "verdict": s.your_verdict if isinstance(s.your_verdict, str) else "",
            "your_note": s.your_note if isinstance(s.your_note, str) else "",
        })
    PAGE.parent.mkdir(exist_ok=True)
    blob = json.dumps(cards, ensure_ascii=False).replace("</", "<\\/")
    PAGE.write_text(TEMPLATE.replace("__DATA__", blob), encoding="utf-8")
    print(f"Hand-check page written: {PAGE}")
    print(f"{len(cards)} links, from {sample.ticker.nunique()} companies. "
          f"{sum(c['ctx'] is None for c in cards)} quotes could not be placed in their filing.")


def cmd_import(args):
    path = Path(args.file) if args.file else max(DOWNLOADS.glob("hand_check_results*.csv"),
                                                 key=lambda p: p.stat().st_mtime, default=None)
    if path is None or not path.exists():
        sys.exit(f"No results file found. Press 'Save results' on the page first (it saves to {DOWNLOADS}).")
    marks = pd.read_csv(path, dtype=str).fillna("")
    sample = pd.read_csv(HAND_CHECK_FILE, dtype=str).fillna("")
    unknown = set(marks.link_id) - set(sample.link_id)
    if unknown:
        sys.exit(f"{path.name} has links that are not in the sample: {sorted(unknown)[:3]}")
    m = marks.set_index("link_id")
    for col in ("your_verdict", "your_note"):
        sample[col] = sample.link_id.map(m[col]).where(sample.link_id.isin(m.index), sample[col])
    sample.to_csv(HAND_CHECK_FILE, index=False)
    counts = sample.your_verdict.value_counts()
    done = int((sample.your_verdict != "").sum())
    c, p, w = (int(counts.get(v, 0)) for v in ("correct", "partly", "wrong"))
    print(f"Read {path}. {done} of {len(sample)} links marked: {c} correct, {p} partly right, {w} wrong.")
    if done == len(sample):
        print(f"Result: {c}/30 fully correct ({c + p}/30 correct or partly right). "
              f"The bar was 27/30: {'passed' if c >= 27 else 'not met, so the next step is to look at what went wrong'}.")


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Hand-check: 30 links</title>
<style>
:root{color-scheme:light dark;--bg:#f9f9f9;--card:#fff;--ink:#191919;--muted:#666;--line:#e3e3e3;--hl:#fff1b8;
 --ok:#0a7d1e;--part:#b26a00;--bad:#c62828;--acc:#1757ac}
@media (prefers-color-scheme:dark){:root{--bg:#0b0b0b;--card:#191919;--ink:#efefef;--muted:#9c9c9c;--line:#333;
 --hl:#5a4a00;--ok:#53c556;--part:#f0a640;--bad:#ff7b7b;--acc:#84b9f3}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
.wrap{max-width:900px;margin:0 auto;padding:24px 16px 80px}
h1{font-size:26px;margin:0 0 6px}
a{color:var(--acc)}
.muted{color:var(--muted)}
.bar{position:sticky;top:0;z-index:2;background:var(--bg);padding:10px 0;border-bottom:1px solid var(--line);
 display:flex;flex-wrap:wrap;gap:10px;align-items:center}
.bar b{font-size:17px}
button{font:inherit;font-size:15px;padding:9px 14px;border-radius:8px;border:1px solid var(--line);background:var(--card);
 color:var(--ink);cursor:pointer;min-height:44px}
button:focus-visible,textarea:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
.primary{background:var(--acc);border-color:var(--acc);color:#fff}
.rules{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 18px;margin:16px 0}
.rules li{margin:4px 0}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px 20px;margin:16px 0}
.card.correct{border-left:6px solid var(--ok)}.card.partly{border-left:6px solid var(--part)}.card.wrong{border-left:6px solid var(--bad)}
.head{display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap}
.claim{display:grid;grid-template-columns:170px 1fr;gap:4px 14px;margin:12px 0}
.claim dt{color:var(--muted)}.claim dd{margin:0}
@media(max-width:600px){.claim{grid-template-columns:1fr}.claim dd{margin-bottom:6px}}
.ctx{border-left:3px solid var(--line);padding:6px 0 6px 14px;margin:12px 0;font-size:15px}
mark{background:var(--hl);color:inherit;padding:0 2px}
.ask{background:var(--bg);border:1px solid var(--line);border-radius:10px;padding:10px 14px;margin:10px 0}
.ask ol{margin:6px 0;padding-left:22px}.ask li{margin:4px 0}
.btns{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}
.btns button[aria-pressed=true][data-v=correct]{background:var(--ok);border-color:var(--ok);color:#fff}
.btns button[aria-pressed=true][data-v=partly]{background:var(--part);border-color:var(--part);color:#fff}
.btns button[aria-pressed=true][data-v=wrong]{background:var(--bad);border-color:var(--bad);color:#fff}
textarea{width:100%;font:inherit;font-size:15px;margin-top:8px;padding:8px;border-radius:8px;border:1px solid var(--line);
 background:var(--bg);color:var(--ink);min-height:44px}
#msg{font-size:14px}
</style>
</head>
<body>
<div class="wrap">
<h1>Hand-check: 30 links</h1>
<p class="muted">The automatic check proved each quote is really in its filing. This check is about meaning: did Claude
understand the quote? Read each card, open the filing if you need more, and mark it. Your marks are saved in this
browser as you go, so you can stop and come back.</p>
<div class="rules"><b>What each line on a card means</b>
<ul>
<li><b>Company side:</b> the company that filed the report, or the part of it that signed the deal.</li>
<li><b>Other party:</b> who is on the other side of the deal, as Claude read it.</li>
<li><b>Amount:</b> the money involved, as written in the filing.</li>
<li><b>Who loses if it goes wrong:</b> Claude's answer to "which side loses money if the deal fails?".</li>
<li><b>In the network:</b> how the project draws this link in the dashboard.</li>
</ul>
Each card then asks three or four yes/no questions. Read the highlighted quote and the text around it, answer them,
and the verdict follows from your answers.</div>
<div class="rules"><b>How to mark</b>
<ul>
<li><b>Correct:</b> the quote supports the link, and the other party, the type, who loses, and the amount are all right.</li>
<li><b>Partly right:</b> the link is real, but one detail is off, for example the type or the counterparty's name.</li>
<li><b>Wrong:</b> the quote doesn't support the link, who loses is the wrong way round, or it isn't a financing link at all.</li>
</ul>
Add a short note whenever you choose partly right or wrong, saying what is off.</div>
<div class="bar"><b id="prog"></b>
<button class="primary" id="save">Save results</button><button id="copy">Copy results</button>
<span id="msg" class="muted" role="status"></span></div>
<div id="cards"></div>
</div>
<script>
{
const C = __DATA__;
const KEY = "ai-financing-hand-check-v1";
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
let S = {};
try { S = JSON.parse(localStorage.getItem(KEY) || "{}"); } catch (e) { S = {}; }
C.forEach(c => { if (!S[c.id]) S[c.id] = {v: c.verdict || "", note: c.your_note || ""}; });
const store = () => { try { localStorage.setItem(KEY, JSON.stringify(S)); } catch (e) {} };
const LABEL = {correct: "Correct", partly: "Partly right", wrong: "Wrong"};
function guide(c){
  const co = `<b>${esc(c.entity)}</b>`, op = `<b>${esc(c.party)}</b>`;
  const amt = c.amount === "None stated" ? "There is no amount on this card. Is that right, i.e. the text gives no figure for this deal?"
                                         : `Is <b>${esc(c.amount)}</b> the size of this deal, not some other figure in the text?`;
  const who = s => `Claude says the side that loses is <b>${esc(c.loser)}</b>. For this kind of deal it should be ${s}. Do they match?`;
  const T = {
    borrowing: [`Does the text say ${co} borrowed money: a loan, bonds or notes, or a credit line?`,
      `Is ${op} the lender, or the bank or investors providing the money?`, amt, who("the lender (the other party)")],
    lending: [`Does the text say ${co} lends money, or makes a loan facility available, to ${op}?`, amt,
      who("the company side, because it is owed the money")],
    customer_commitment: [`Does the text say ${op} has agreed to buy from, or pay, ${co}?`, amt,
      who("the company side (the seller), because it loses the income if the customer doesn't pay")],
    revenue_concentration: [`Does the text say ${op} is a large customer of ${co}, or gives a share of its revenue?`,
      `Is the share or amount on the card the one the text gives?`, who("the company side, because it depends on that customer")],
    purchase_commitment: [`Does the text say ${co} has promised to buy goods or services from ${op}?`, amt,
      who("the supplier (the other party), because it loses the sale if the company doesn't pay")],
    lease: c.landlord
      ? [`Does the text say ${co} rents out a data centre to ${op}?`, amt, who("the company side (the landlord), because it loses the rent")]
      : [`Does the text say ${co} rents space (a lease) from ${op}?`, amt, who("the landlord (the other party), because it loses the rent")],
    guarantee_given: [`Does the text say ${co} has promised to pay if someone else does not (a guarantee or backstop)?`,
      `Is ${op} the party whose failure would make ${co} pay, or the party it protects?`, amt,
      who("the company side, because it may have to pay")],
    guarantee_received: [`Does the text say someone has promised to pay ${co} if another party does not?`,
      `Is ${op} that party?`, amt, `Such a promise protects the company, so the card should say it is not drawn as a line. Does it?`],
    equity_investment_made: [`Does the text say ${co} bought or committed to buy shares in ${op}?`, amt,
      who("the company side, because its shares lose value if the other party struggles")],
    equity_investment_received: [`Does the text say ${op} bought shares in ${co}?`, amt,
      who("the investors (the other party), because their shares lose value")],
    other: [`Read Claude's note. Does the text describe the deal the note describes, between ${co} and ${op}?`, amt,
      `Claude says the side that loses is <b>${esc(c.loser)}</b>. From the text, is that the side that would lose money?`],
  };
  return T[c.ltype] || T.other;
}
function card(c){
  const ctx = c.ctx ? `<div class="ctx">${esc(c.ctx.before)} <mark>${esc(c.ctx.quote)}</mark> ${esc(c.ctx.after)}</div>`
                    : `<p class="muted">The quote could not be placed in the text: open the filing.</p>`;
  return `<section class="card" id="c${c.n}" data-id="${esc(c.id)}">
  <div class="head"><b>${c.n}. ${esc(c.company)}: ${esc(c.type)}</b>
  <a href="${esc(c.url)}" target="_blank" rel="noopener">${esc(c.company)} ${esc(c.form)}, filed ${esc(c.filed)}</a></div>
  <dl class="claim">
   <dt>Company side</dt><dd>${esc(c.entity)}</dd>
   <dt>Other party</dt><dd>${esc(c.party)}</dd>
   <dt>Amount</dt><dd>${esc(c.amount)}</dd>
   <dt>Who loses if it goes wrong</dt><dd>${esc(c.loser)}</dd>
   <dt>In the network</dt><dd>${esc(c.drawn)}</dd>
   ${c.note ? `<dt>Claude's note</dt><dd>${esc(c.note)}</dd>` : ""}
  </dl>
  <div class="muted" style="font-size:14px">The quote (highlighted), with the text around it:</div>${ctx}
  <div class="ask"><b>Check it: answer these from the text above</b><ol>${guide(c).map(q => `<li>${q}</li>`).join("")}</ol>
  <div class="muted" style="font-size:14px">All yes: <b>Correct</b>. The deal is real but a detail is off: <b>Partly right</b>.
  The text doesn't describe this deal, or who loses is the wrong way round: <b>Wrong</b>.</div></div>
  <div class="btns" role="group" aria-label="Verdict for link ${c.n}">
   ${Object.entries(LABEL).map(([v,l]) => `<button data-v="${v}" aria-pressed="false">${l}</button>`).join("")}</div>
  <textarea aria-label="Note for link ${c.n}" placeholder="Note (what is off, if anything)"></textarea></section>`;
}
const box = document.getElementById("cards");
box.innerHTML = C.map(card).join("");
function paint(){
  let done = 0;
  C.forEach(c => { const el = document.getElementById("c"+c.n), s = S[c.id];
    el.className = "card" + (s.v ? " " + s.v : ""); if (s.v) done++;
    el.querySelectorAll("button[data-v]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.v === s.v))); });
  document.getElementById("prog").textContent = `${done} of ${C.length} marked`;
}
box.querySelectorAll(".card").forEach(el => {
  const id = el.dataset.id, ta = el.querySelector("textarea");
  ta.value = S[id].note;
  ta.addEventListener("input", () => { S[id].note = ta.value; store(); });
  el.querySelectorAll("button[data-v]").forEach(b => b.addEventListener("click", () => {
    S[id].v = S[id].v === b.dataset.v ? "" : b.dataset.v; store(); paint(); }));
});
paint();
const csvCell = s => `"${String(s).replace(/"/g, '""')}"`;
const csv = () => "link_id,your_verdict,your_note\n" + C.map(c => [c.id, S[c.id].v, S[c.id].note].map(csvCell).join(",")).join("\n") + "\n";
const msg = t => { document.getElementById("msg").textContent = t; };
document.getElementById("save").addEventListener("click", () => {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([csv()], {type: "text/csv"}));
  a.download = "hand_check_results.csv"; document.body.appendChild(a); a.click(); a.remove();
  msg("Saved to your Downloads folder as hand_check_results.csv.");
});
document.getElementById("copy").addEventListener("click", async () => {
  try { await navigator.clipboard.writeText(csv()); msg("Copied. You can paste it into the chat."); }
  catch (e) { msg("Copying isn't allowed here. Use Save results instead."); }
});
}
</script>
</body>
</html>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["page", "import"])
    parser.add_argument("file", nargs="?", help="results file to import (default: newest in Downloads)")
    args = parser.parse_args()
    {"page": cmd_page, "import": cmd_import}[args.command](args)


if __name__ == "__main__":
    main()
