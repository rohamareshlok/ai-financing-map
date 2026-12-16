# AI financing map: first-version plan

Written 15 December 2026. Target: Bank of England graduate programme, Risk stream.

> **Status, 15 December 2026: version 1 is built.** All five outputs below exist: 140 quote-checked links
> (`results/links_accepted.csv`), the network, three stress tests, the dashboard (`dashboard/index.html`), the note
> (`NOTE.md`) and this repository. Two changes from the plan: Claude read the filings inside Claude Code at no cost
> instead of through the paid API, and the dashboard is a single HTML page instead of Power BI. The 30-link sample
> is checked by hand (28 fully right, 2 partly right, none wrong; the bar was 27) and reviewed by Claude (26 and 4;
> fixes applied). Still open: a review of the stress assumptions, and private credit loan amounts.

## The question

**If the AI boom disappoints, who loses money, and how much of that can public data show?**

The Bank of England says private markets increasingly fund data centres, but limited disclosure makes the size and spread of these exposures hard to assess ([Financial Stability Report, November 2026](https://www.bankofengland.co.uk/financial-stability-report/2026/november-2026)). The IMF counted the main deals but did not name the lenders ([October 2026](https://www.imf.org/en/publications/gfsr/issues/2026/10/13/global-financial-stability-report-october-2026)). This project traces the chain from AI companies to the funds and banks that lent to them.

How much of the map you can fill in is itself a finding. A partial map, honestly measured, is a good result.

## What you will have after three weeks

1. A database of AI financing links (contracts, chip orders, guarantees and loans), each with the sentence from the filing that supports it.
2. A network map from AI labs to big tech, data centre companies and their lenders.
3. Three stress tests showing who loses, and how much, in each scenario.
4. A dashboard and a two-page note written for a regulator.
5. A GitHub page with the code and method.

If you start on 16 December, aim to finish around mid-January to allow for the holidays.

## What I checked before writing this

| Check | Result | What it means |
|---|---|---|
| Are total commitments published as data? | Yes. Contracted future revenue: Microsoft $683bn, Oracle $664bn, Alphabet $568bn, CoreWeave $132bn. Nvidia: up to $108bn of guarantees | Totals come free and accurate from tagged filings |
| Do those totals name the other party? | No | **AI's main job:** finding who each commitment is with |
| How often do 2026 filings mention OpenAI? | About 410 filing documents, including Microsoft, Amazon and Nvidia | Plenty of text for AI to read |
| Can the lenders be found? | 24 lending funds' 2026 filings mention CoreWeave. In one, Blue Owl Technology Finance shows a commitment to a CoreWeave delayed-draw loan | Private credit lenders are traceable |
| Are loan amounts readable? | Not from the page text I read | Use the SEC's structured BDC data instead (week 2 check) |
| Can a script download filings? | Only with a contact name and email in the request | Something you need to set up |

Contracted future revenue covers all of a company's contracts, not only AI ones, so label it carefully.

## Scope

**About 25 companies, using filings up to 31 December 2026.**

| Group | Companies | Source |
|---|---|---|
| Big tech | Microsoft, Amazon, Alphabet, Meta, Oracle | Their own filings |
| Chipmakers | Nvidia, AMD, Broadcom | Their own filings |
| Data centre companies | CoreWeave, Applied Digital, Core Scientific | Their own filings |
| AI labs | OpenAI, Anthropic, xAI | **Private, so no filings.** Only what their partners disclose, plus clearly labelled press reports |
| Lenders | Lending funds (BDCs), banks named in loan agreements | Fund filings and loan agreements |

Every link gets a confidence label:
- **Stated:** the filing gives the amount and names the other party
- **Implied:** the filing names the other party, but the amount is estimated
- **Press only:** not in any filing. Shown in a different colour and left out of the main totals

## Week 1: build the data

- [ ] Write a script that downloads filings for the 11 public companies, staying within the SEC's limit of 10 requests a second
- [ ] Pull tagged totals (contracted revenue, debt, guarantees, purchase commitments) from the SEC's structured data
- [ ] AI reads the commitment and debt sections and extracts every link: who, to whom, type, amount, date, and an exact quote
- [ ] Reject any extracted link whose quote doesn't appear in the filing word for word
- [ ] **You** check 30 extracted links by hand against the filings
- [ ] Load everything into a SQL database (DuckDB)

**Done when:** one query lists every link with its source.

## Week 2: trace the lenders and build the network

- [ ] Use the [SEC's structured BDC data](https://www.sec.gov/data-research/sec-markets-data/bdc-data-sets) to find each fund's loans to the data centre companies, with fair values
- [ ] Use AI to find the banks named in loan agreements filed with the SEC
- [ ] Build the network in Python (NetworkX)
- [ ] **Coverage check:** what share of each company's tagged totals is linked to a named counterparty?

**Done when:** you can click any company and see who it owes, who owes it, and how sure we are.

## Week 3: stress tests, dashboard and note

Three scenarios, each with assumptions written down:

| Scenario | Question |
|---|---|
| 1. A major AI lab pays half its commitments for two years | Which suppliers lose the most revenue compared with their size? |
| 2. A data centre company defaults | How much do its lenders lose, as a share of each fund's net assets? |
| 3. Expected AI revenue is cut by 30% | Which companies' commitments then exceed their cash and expected income? |

- [ ] **You** set the loss assumptions and explain them, using your credit risk experience
- [ ] Add a simple knock-on round: if a company's loss exceeds its buffer, its own commitments are cut too
- [ ] Dashboard: the network map (Python), plus Power BI pages for exposures and scenarios
- [ ] Two-page note: question, method, findings, coverage, limits
- [ ] Publish on GitHub

**Done when:** a non-specialist can understand the note, and every figure in it traces back to a filing.

## Stop-and-check points

| If this happens | Then |
|---|---|
| AI is right on fewer than 27 of 30 hand-checked links | Fix the instructions and recheck before going further |
| Fewer than about 5 lending funds have usable amounts | Show lenders as named-only, and say so |
| Under 20% of the totals can be linked to a named counterparty | Make the coverage gap the headline finding, which is the Bank's own concern |
| A deal appears only in the press | Keep it out of the main totals |

## Using AI responsibly

- AI only finds and quotes. Python does every calculation.
- No quote in the filing means no link.
- Cross-check AI's totals against the tagged figures wherever both exist.
- Report the AI error rate from your 30 checks, even if it is poor.
- **Present results as scenarios.** Never write that a named company will fail or is a bad investment.
- Date everything. These deals change monthly, so the map is a snapshot.

## Limits to state openly

- The biggest AI labs are private, so their side is seen only through their partners.
- Many lenders and amounts are not public, especially for special purpose companies and private deals.
- Bond holders are not covered in the first version.
- The map is US-focused. UK exposure is mostly indirect, through funds, banks and markets.
- The stress tests are simple by design, so they are a guide to where risk sits, not a forecast.

## Set-up

| Tool | Status on your laptop |
|---|---|
| Python 3.12, R 4.5, Git | Installed |
| Python data packages (pandas, DuckDB, NetworkX) | Need installing |
| Power BI Desktop | Not installed |

**Only you can do these:**
- [ ] Choose the contact name and email that your script sends to the SEC ([their access rules](https://www.sec.gov/os/accessing-edgar-data)). I won't add your email myself.
- [ ] Set up a paid AI API account before week 1 ends. I'll estimate the cost first.
- [ ] Create a GitHub account if you don't have one.

Keep keys in a local `.env` file, and never upload them to GitHub. Store raw filings outside OneDrive, for example in a folder such as `C:\ai-financing-data`.

## After the first version

1. Run it automatically every week, so the map stays current. A snapshot from a regulator report can't do this.
2. Add bond investors from fund holdings data (SEC Form N-PORT).
3. Add a UK view: which UK-based funds and lenders appear in the network.
4. ESG layer: data centres' electricity use and power contracts, and what happens if power is delayed.
