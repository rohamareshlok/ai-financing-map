# AI financing map: who is exposed if AI demand disappoints?

A map of the financing behind the AI boom, built from 2026 filings to the SEC (U.S. Securities and Exchange
Commission). Claude, an AI model, read 51 filings from 11 AI-linked companies and pulled out every financing link
with an exact quote. Python checked every quote against its filing, built a network of who loses money if whom
cannot pay, and ran three stress tests.

It responds to a gap the Bank of England named in its November 2026 Financial Stability Report: limited disclosure
makes the scale and distribution of exposures to data centre financing difficult to assess.

## Findings

- **Only 9% of $5.1 trillion of disclosed commitments names the other party.** None of the $1.3 trillion in data
  centre leases not yet started names a landlord. Oracle reports $664 billion of contracted future revenue but names
  no customer.
- **$323 billion of guarantees and backstops**, almost all from big tech and chipmakers, link them to AI labs and data centre partners, such
  as Nvidia's guarantee of up to $105 billion of OpenAI's data centre leases.
- **Stress tests:** if the main AI labs paid half of what they owe for two years, losses would be about $201 billion,
  equal to 47% of Broadcom's equity. If CoreWeave stopped paying, about $57 billion would fall mainly on unnamed
  landlords and bondholders. A further 24 private credit funds mention CoreWeave in their reports.

Read the [short note](NOTE.md), or open [dashboard/index.html](dashboard/index.html) in a browser for the
interactive network, the stress tests and every quote with a link to its source.

## What's here

| Path | Contents |
|---|---|
| [NOTE.md](NOTE.md) | Short policy note: findings, method, limits |
| [dashboard/index.html](dashboard/index.html) | Self-contained interactive dashboard (no internet or paid tools needed) |
| [results/](results/) | Result tables as CSV: links with quotes, coverage, network, stress tests, lenders, totals |
| [stress_assumptions.json](stress_assumptions.json) | Every stress-test assumption, in one place |
| [src/](src/) | The pipeline, in Python |
| [tests/](tests/) | Tests of the quote checks, parsing and network rules |
| [PLAN.md](PLAN.md) | The original project plan |

## How it works

Run these from this folder, in order. `py` stands for the Python in the project's
virtual environment (set up with `python -m venv` and `pip install -r requirements.txt`). Every step is free.

| Step | Command | What it does |
|---|---|---|
| 1 | `py src\pull_totals.py` | Fetches each company's tagged headline figures (XBRL, eXtensible Business Reporting Language) |
| 2 | `py src\list_filings.py` | Lists the 88 filings from 2026 in scope |
| 3 | `py src\download_filings.py` | Downloads them (needs your contact in `.env`, see Set-up) |
| 4 | `py src\sections.py` | Cuts out the passages about financing |
| 5 | `py src\extract_links.py pack` | Builds one reading pack per filing: every 8-K deal item, plus the relevant passages of each company's latest 10-K or 10-Q |
| 6 | `py src\extract_links.py record <answers.json>` | Saves Claude's answers for a pack and reruns the quote checks |
| 7 | `py src\find_lenders.py` | Uses the SEC's full-text search to find private credit funds (BDCs, business development companies) that mention each data centre company in their 2026 reports |
| 8 | `py src\build_network.py` | Builds the network of 39 parties and 74 exposures, and measures how much of each kind of commitment names its counterparty |
| 9 | `py src\stress_test.py` | Runs the three scenarios in `stress_assumptions.json` |
| 10 | `py src\make_dashboard.py` | Writes the dashboard and copies the result tables to `results/` |
| Tests | `py -m pytest tests` | Checks the quote matching, amount parsing, filing parsing and network rules |

### The AI step, at no cost

Claude read each reading pack inside Claude Code, which is covered by a Claude subscription, and wrote its answer as
structured data. Step 6 saves each answer and applies the same checks as the paid route.

There is also an optional paid route that sends the packs to Claude through Anthropic's API (application programming
interface). It would cost roughly $5–20 for all filings: `extract_links.py estimate`, `pilot` and `batch-submit`. It
asks before spending anything.

### How the AI's work is checked

- Every link needs a quote copied word for word from the filing. The code rejects any link whose quote isn't found,
  ignoring only typography such as curly quotes, line breaks and table borders. All 140 links passed.
- The code compares each amount with the quote it came from. 93 amounts matched; the other 47 are table figures that
  can't be checked automatically.
- The AI is told to use only the passages it is given, not what it already knows about deals.
- A second review of a random sample of 30 links (`review_claude_30.csv`) found 26 fully right, 4 partly right
  and none wrong. It was made by Claude, the same AI that extracted the links, so it is not an independent check.
  The fixes it found are in `REVIEW_FIXES` in `src/build_network.py`: each keeps Claude's original record, says why,
  and quotes the filing sentence it rests on, which the code checks. Two loans repaid in May 2026 no longer count.
  One more fix came from reviewing the dashboard: an AMD quote began mid-way through a table row, so it is now the
  whole row. Quotes taken from tables are shown on the dashboard as "Table row: …" with the cell lines removed.
- `hand_check_30.csv` holds the same 30 links marked by hand: 28 fully correct, 2 partly right, none wrong (the bar
  was 27). The hand-check and Claude's review agreed on 24 of the 30, and neither found a wrong link.
  `py src\hand_check.py page` builds a page that shows each link with its quote in context for marking, and
  `py src\hand_check.py import` reads the saved marks back and prints the score.
- To see the checks at work on a real link and four broken versions of it, run `py src\demo_quote_check.py`.

### Reading the figures

- Every figure keeps its source filing (accession number) and date, and every link keeps its quote and a link to
  the filing on sec.gov.
- **Contracted future revenue** is total remaining performance obligations. It includes contracts unrelated to AI,
  and it is not always the figure companies headline: Microsoft's tag shows $683 billion, while its release
  highlights $677 billion of commercial contracted revenue.
- **Exposure** means the most a party could lose if the other cannot pay. The stress tests apply loss rates to it.
- The most recent tagged figure wins, and annual figures come from annual reports only, so companies are comparable.
- Some landlord figures in CoreWeave's filings may overlap with Core Scientific's and Applied Digital's own figures.
- The euro bond is converted at the exchange rate in `stress_assumptions.json`.

## Limits

- The largest AI labs are private, so their side is seen only through their partners' filings.
- Private credit loan amounts and bank syndicate members are not yet included.
- Each link is read as of its filing date; the extraction does not check whether a loan was later repaid.
- Stress assumptions are first-pass and for illustration. The results show where losses would land, not that any
  company will fail. Nothing here is investment advice.

## Set-up

1. Install Python 3.12 and run `pip install -r requirements.txt`.
2. Copy `.env.example` to `.env` and add your name and contact email. The SEC asks every automated client to
   identify itself. `.env` is never uploaded.
3. Raw filings and the database are kept outside this folder (see `DATA_DIR` in `src/config.py`), because they are
   large.

Data: SEC EDGAR filings made from 1 January to 15 December 2026. All public and free.
