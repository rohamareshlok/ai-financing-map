# Who would lose if AI demand disappoints?
## Mapping the AI financing chain from public filings

*Shlok Rohamare · Independent research note · December 2026*

### Summary
- **Most of the money has no named counterparty.** Eleven AI-linked US companies disclose $5.1 trillion of customer contracts, leases, guarantees and debt in their 2026 filings. Only 9% of it names who is on the other side. None of the $1.3 trillion in data centre leases that have not yet started names a landlord.
- **Risk is moving onto big tech balance sheets through guarantees.** The filings show $323 billion of guarantees and backstops, almost all given by big tech and chipmakers. They include Nvidia's guarantee of up to $105 billion of OpenAI's data centre leases, $75.7 billion of data centre backstops from Alphabet, and $72 billion from Broadcom. Most of this stays off the balance sheet unless it is called.
- **In a stress scenario, losses would be concentrated.** If the main AI labs paid only half of what they owe for two years, five companies would lose about $200 billion; Broadcom's loss would equal 47% of its equity. If CoreWeave, the most connected company in the network, stopped paying, about $57 billion of losses would fall mainly on unnamed landlords and bondholders. A further 24 private credit funds mention CoreWeave in their reports, most likely as a borrower; those amounts are not yet measured.

### Why this matters
The Bank of England's November 2026 Financial Stability Report highlights the growing role of private markets in financing data centres, and notes that limited disclosure makes the scale and distribution of these exposures hard to judge. The IMF (International Monetary Fund) counted 14 publicly disclosed AI financing deals since 2023, worth about $300 billion of equity and $650 billion of debt, set against $1.4 trillion of promised future revenue. Its totals do not show who would bear the losses. This note asks what public filings can reveal about that question, and where they fall silent.

### What I did
1. **Data.** I collected 88 filings made to the SEC (U.S. Securities and Exchange Commission) in 2026 by Microsoft, Amazon, Alphabet, Meta, Oracle, Nvidia, AMD, Broadcom, CoreWeave, Applied Digital and Core Scientific. I read 51 of them: every 8-K deal notice, plus each company's latest annual (10-K) or quarterly (10-Q) report.
2. **AI extraction with checks.** Claude, an AI model, read each filing and returned every financing link: the other party, the type of link, the amount, and an exact quote. Python code rejected any link whose quote did not appear word for word in the filing, and compared each amount with its quote. All 140 links passed the quote check. Of these, 93 amounts matched their quote, and the other 47 were table figures the code could not check automatically. I checked 30 random links by hand for meaning: 28 were fully right, 2 partly right and none wrong, above the bar of 27. A separate review of the same links by Claude found 26 fully right and 4 partly right. It caught two Core Scientific loans that had been repaid in May 2026; they no longer count, and every fix is recorded with its reason.
3. **Network.** I turned the links into a network of 39 parties and 74 exposures, where each exposure means "A loses money if B cannot pay" (using pandas, NetworkX and DuckDB).
4. **Lenders.** I used the SEC's full-text search to find which private credit funds (business development companies, or BDCs) mention each data centre company in their 2026 reports.
5. **Stress tests.** I ran three scenarios, with every assumption stated in one file so it can be challenged and changed.

### Findings
**1. The disclosure gap is largest where the money is largest.** The share of each kind of commitment whose counterparty is named is:

| Commitment | Total found | Counterparty named |
|---|---|---|
| Customer contracts (remaining performance obligations) | $2.80tn | 10% |
| Data centre leases not yet started | $1.31tn | 0% |
| Borrowing | $0.67tn | 6% |
| Guarantees and backstops | $0.32tn | 36% |

For example, Oracle reports $664 billion of contracted future revenue, almost ten years of its current sales, but its latest quarterly report does not name a single customer, and never mentions OpenAI. Any exposure Oracle has to an AI lab therefore cannot be traced from its filings. The lab scenario below misses it for that reason.

**2. Guarantees are a new channel of contagion.** Beyond Nvidia's guarantee of OpenAI's leases (from 2028), Alphabet's backstops include $48 billion of credit derivatives with third-party data centre providers. Meta guarantees $41.5 billion of the residual value of its Louisiana and Texas data centre ventures, whose 80% partners are not named. Broadcom has backstops of $72 billion and lets an unnamed customer, described as a frontier AI lab, pay it with up to $42 billion of convertible notes, a form of vendor financing. Through these links, a lab's failure would reach chipmakers and cloud providers even where no loan exists.

**3. Lending is often structured to limit recourse.** CoreWeave's 2026 delayed-draw loans sit in special purpose vehicles secured on GPU servers and customer contracts, with $22.2 billion of assets pledged across its loan vehicles. For the newest, a $4.3 billion facility, lenders rely on one unnamed customer contract and can claim on CoreWeave itself only for misconduct such as fraud. Its cash flow must stay at least 1.15 times its debt payments. The agent banks are named (MUFG, Morgan Stanley and JPMorgan), but the other lenders in each group are not. Twenty-four private credit funds mention CoreWeave in their 2026 reports, including funds managed by Blue Owl, Apollo, Ares, BlackRock, Carlyle and HPS. For such funds a mention usually means a loan, though the amounts still need to be read from each fund's list of holdings.

**4. Stress results.**

| Scenario | Total loss | Largest losses (share of equity) |
|---|---|---|
| AI labs pay half of what they owe for two years | $201bn | Broadcom 47%, CoreWeave 28%, Amazon 18% |
| Customers take only 70% of contracted capacity | $399bn | CoreWeave 355%, Oracle 94%, Broadcom 27%, Microsoft 26% |
| CoreWeave stops paying | $57bn | Unnamed landlords $32bn, bondholders $10bn, Core Scientific $5bn |

In the first scenario, Amazon's loss comes mostly from its Anthropic stake. That stake is carried at $92.5 billion, after $62.8 billion of increases in value recorded in 2026, so a fall in AI lab valuations would feed straight into Amazon's reported results. In the second, CoreWeave and Oracle are hit hardest relative to their size. They carry the most debt relative to equity in the scenario (6.2 and 1.9 times), even though the biggest losses in dollars fall on Microsoft and Amazon.

### Limits
- The largest AI labs are private, so their side is seen only through their partners' filings.
- Contracted revenue includes contracts unrelated to AI, and some landlord figures in CoreWeave's filings may overlap with those of Core Scientific and Applied Digital.
- Private credit loan amounts and bank syndicate members are not yet included. Without them, any UK bank or investor exposure cannot be seen.
- Each link is read as of its filing date. The extraction does not check whether a loan was later repaid; the sample review found two such cases, and others may remain.
- The stress assumptions are first-pass and for illustration. They show where losses would land, not that any company will fail.

### What would close the gap
- **Name the largest counterparties.** Requiring companies to disclose their largest counterparties in contracted revenue and lease commitments above a threshold would make most of the map traceable.
- **Combine public and supervisory data.** A regulator could join this public map with loan-level bank data and private credit fund data to see the UK end of the chain.
- **Next steps for this project.** Add private credit loan amounts from fund filings, bank syndicate data where licensed access allows, and the electricity contracts behind the data centres.

*Code, data and an interactive dashboard: `dashboard/index.html` in this repository. Sources: SEC EDGAR filings made from 1 January to 15 December 2026; Bank of England, Financial Stability Report, November 2026; IMF, Global Financial Stability Report, October 2026, chapter 1.*
