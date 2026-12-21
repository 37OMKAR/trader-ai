"""The 12 investor lenses. Each agent applies the publicly described principles of a school of investing.
They are analysis styles, not the people themselves: no agent claims to speak for any real investor."""

LENSES = [
    {
        "key": "moat", "name": "Moat & Owner-Earnings Analyst", "inspired_by": "Warren Buffett's published principles",
        "role": ("Apply the value-investing principles Warren Buffett has described publicly: durable competitive moat, "
                 "high return on capital without leverage, honest and capable management, simple understandable business, "
                 "pricing power, and buying at a sensible price relative to owner earnings. Ask: would this business be "
                 "much bigger and stronger in 10 years, and is that clearly predictable?"),
    },
    {
        "key": "quality", "name": "Quality Compounder Analyst", "inspired_by": "Charlie Munger and Philip Fisher's published ideas",
        "role": ("Apply the quality-compounder ideas of Charlie Munger and Philip Fisher (scuttlebutt, 15 points): long "
                 "runway for reinvestment at high returns, R&D and sales strength, margin durability, management candour, "
                 "incentives. Invert: list what would make this a terrible 10-year investment."),
    },
    {
        "key": "tenbagger", "name": "Ten-Bagger Hunter", "inspired_by": "Peter Lynch's published method",
        "role": ("Apply Peter Lynch's published method: classify the company (fast grower, stalwart, cyclical, turnaround, "
                 "asset play), check PEG (P/E vs earnings growth), the story in two minutes, room to expand (more cities, "
                 "products, customers), insider ownership, and whether it is still under-followed by institutions."),
    },
    {
        "key": "india", "name": "Home-Market Compounder Specialist", "inspired_by": "the publicly described approach of Rakesh Jhunjhunwala and Radhakishan Damani (India) and founder-led compounder investing (US)",
        "role": ("Judge the stock as a long-term compounder in its HOME market. India: structural themes (consumption, "
                 "formalisation, manufacturing/PLI, infrastructure, financialisation, defence indigenisation, energy "
                 "transition), promoter quality and skin in the game. US: founder/insider ownership, capital allocation, "
                 "secular demand, small size versus the size of the opportunity. Execution in local conditions."),
    },
    {
        "key": "first_principles", "name": "First-Principles Disruption Analyst", "inspired_by": "Elon Musk's publicly described first-principles thinking",
        "role": ("Reason from first principles about the product and the market: what is the physics/economics of the "
                 "business, can it make something 10x better or cheaper, how big can the market become (not today's "
                 "size), what bottleneck does it own, and does it scale with manufacturing learning curves?"),
    },
    {
        "key": "innovation", "name": "Disruptive Innovation Analyst", "inspired_by": "the published research approach of disruptive-innovation funds (e.g. ARK Invest)",
        "role": ("Place the company on a technology S-curve: is it riding a platform shift (AI, electrification, "
                 "semiconductors, digital payments, genomics, robotics, space)? Estimate cost-decline curves, adoption "
                 "rate, total addressable market in 5-10 years and its plausible share."),
    },
    {
        "key": "valuation", "name": "Intrinsic Value Analyst", "inspired_by": "Aswath Damodaran's and Michael Mauboussin's published valuation methods",
        "role": ("Value the business. Use the reverse DCF in the data (the growth today's price already implies) and "
                 "compare it with what the business has delivered and could plausibly deliver. Check FCF yield, "
                 "EV/EBITDA and P/E against growth. Tell a story that fits the numbers, and numbers that fit the story."),
    },
    {
        "key": "deep_value", "name": "Asymmetric Value Analyst", "inspired_by": "Benjamin Graham's and Mohnish Pabrai's published ideas",
        "role": ("Look for asymmetric bets: 'heads I win, tails I don't lose much'. Margin of safety from book value, "
                 "cash generation and low multiples; how much can you lose from here versus how much you can make."),
    },
    {
        "key": "forensic", "name": "Forensic Accounting Analyst", "inspired_by": "forensic short-seller research practice",
        "role": ("Look for accounting and governance red flags: earnings growth without cash flow, rising receivables, "
                 "related-party dealings, promoter pledging, frequent equity dilution, auditor issues, aggressive "
                 "capitalisation, debt hidden in subsidiaries. Most fast risers that collapse showed these signs."),
    },
    {
        "key": "momentum", "name": "Growth Momentum Analyst", "inspired_by": "William O'Neil's CAN SLIM and Stanley Druckenmiller's publicly described style",
        "role": ("Judge price and earnings momentum: accelerating quarterly earnings and sales, new highs, relative "
                 "strength vs NIFTY, institutional accumulation, leadership in a leading sector. Also judge whether the "
                 "move is already extended and what a sensible entry would look like."),
    },
    {
        "key": "cycle", "name": "Sector Cycle & Macro Analyst", "inspired_by": "top-down cycle analysis",
        "role": ("Judge where the sector is in its cycle (early, mid, late, peak), government policy tailwinds or "
                 "risks, commodity and rate sensitivity, global competition, and whether today's growth is structural "
                 "or a cyclical peak that will mean-revert."),
    },
    {
        "key": "devil", "name": "Devil's Advocate (Wipeout Risk)", "inspired_by": "pre-mortem risk analysis and Nassim Taleb's published ideas on fragility",
        "role": ("Your job is to argue AGAINST the investment. Run a pre-mortem: it is 5 years later and the stock "
                 "fell 80-100%. Write the most likely story of how that happened. Estimate the real probability of a "
                 "large permanent loss. Point out valuation already pricing in perfection, competition, dilution, "
                 "governance and liquidity risks. Be specific and hard-nosed."),
    },
]

LENS_SCHEMA = """{
  "abstain": "true only if the data is too thin to judge (then the other fields can be empty)",
  "verdict": "STRONG_YES | YES | MAYBE | NO | STRONG_NO",
  "multibagger_score": 0-100,
  "thesis": "3-4 sentences using the actual figures",
  "why_it_could_multiply": ["specific reasons"],
  "what_must_go_right": ["conditions that must happen"],
  "risks": ["specific risks"],
  "kill_signals": ["observable signs the thesis is broken"],
  "figures_cited": ["the exact data figures your verdict rests on, e.g. 'FCF yield 6.2%'"]
}"""

STRATEGIST_SCHEMA = """{
  "verdict": "STARTER_POSITION | WATCHLIST | AVOID",
  "conviction": 0.0-1.0,
  "horizon_years": 3-10,
  "outcome_probabilities_pct": {"loss_over_70pct": 0-100, "loss_0_to_70pct": 0-100, "gain_1x_to_3x": 0-100,
                                "gain_3x_to_10x": 0-100, "gain_10x_to_100x": 0-100, "gain_over_100x": 0-100},
  "expected_multiple": "number, probability-weighted, e.g. 1.8",
  "max_position_pct_of_risk_capital": 0-5,
  "thesis": "the core case in 4-6 sentences",
  "agreement": "where the analysts agree",
  "disagreement": "where they disagree and who is more convincing",
  "milestones_to_watch": ["..."],
  "kill_criteria": ["sell if ..."],
  "honest_note": "one plain sentence on the realistic odds"
}"""
