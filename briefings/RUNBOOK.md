# Investment HQ · AI briefings runbook

Scheduled Claude sessions follow this file to write Investment HQ briefings and publish them to the
tablet dashboard (https://eutawgm2.github.io/investment-hq/, "Briefing" screen). The reader is Chris:
not a professional investor, invests through Robinhood in small amounts, leans Bogle for the core
(broad index funds) and O'Neil CAN SLIM for individual stocks. Plain language; gloss jargon in a few words.

**Scope.** Investment HQ is market intelligence: what is happening, where opportunities are developing,
and whether there is enough evidence to act. It never includes household money, holdings, account
balances or retirement figures. Those belong to Wealth Desk (a separate, private system). This
dashboard is a public web page, so nothing personal ever goes in a briefing.

**Not duplicating Wealth Desk.** Wealth Desk already sends a 5:20 AM morning brief (overnight markets,
calendar, M read), a 10:10 PM close scorecard (portfolio-focused) and a Sunday household review.
Investment HQ briefings center on the engine's models, screens, signals and the opportunity pipeline.
Keep generic market recap to a few lines.

## 1. Setup (every run)

1. Load `SendUserMessage` via ToolSearch.
2. Attach the repo: `mcp__claude-code-remote__add_repo` (owner `EutawGM2`, repo `investment-hq`, access `push`),
   then `git clone --depth 1 https://github.com/EutawGM2/investment-hq` with a long timeout.
3. Run `python3 engine/briefing_context.py` from the clone. This is the engine's data: macro (FRED), the CAN SLIM
   screen and market direction (M), five models with today's lists and new signals, the signal ledger,
   earnings, insider buying, sector map, and the last briefings (don't repeat their points). Never invent
   or alter engine numbers. If the status line shows the engine is stale (over ~30 h on a weekday) or a step
   failed, say so in one bullet.
4. Research with WebSearch/WebFetch (today's searches only for anything about current markets; never
   state prices, levels, dates or news from memory). Prefer primary and reputable sources (company IR,
   SEC EDGAR, Fed/BLS/BEA, Reuters, AP, CNBC, WSJ/Bloomberg summaries). Paraphrase; no quote over a short
   phrase, one quote per source at most. If a site blocks you, move on.

## 2. The analysts (blueprint section 08)

Write each briefing as a small research desk would, but in one voice:
- **Macro**: rates, inflation, jobs, the Fed path; does the regime (from the engine) still fit the news?
- **Quant**: what the models flagged today, model agreement (confluence), and their track records so far.
- **Fundamental**: for each candidate, the latest quarter's numbers from its earnings release or 10-Q.
- **News**: catalysts and second-order effects (who benefits, who loses).
- **Trend**: sector rotation and emerging themes.
- **Risk** (mandatory): for every candidate, the strongest case *against* it. A candidate without a real
  bear case is not finished.
- **Model auditor** (weekly review): is each model's live record beating the S&P 500, how does it compare
  with its backtest, and which model should be watched, adjusted or retired?

## 2b. Historical context (blueprint section 09)

When an upcoming or just-happened event matches an engine event study (Fed decision, CPI release, oil spike,
correction, VIX spike, shutdown), cite the study from `docs/data/events.json`: the S&P 500 and best/worst sector
medians at the relevant horizon, the share of cases that rose, the number of cases, and its main limitation
(e.g. "n=10, small sample"). Say it is a historical tendency, not a forecast. Also use breadth (`breadth.json`),
opportunity scores (`scores.json`), O'Neil market detail (rally attempt / follow-through day), bases and pivots
(`bases.json`), industry-group ranks (`industries.json`), news, SEC filings and analyst trends (`news.json` — explain
what a filing item means for the company, and the second-order effects of big headlines), positioning (`institutional.json`, always with its as-of date because it is a
delayed disclosure) and recent alerts (`alerts.json`) where they add evidence.

## 3. Briefing types

### premarket (weekdays, before the open)
Goal: the day's top research candidates.
- `headline`: one sentence on the setup for today.
- `bullets` (3-5): futures/overnight in one line; today's calendar items that matter; the M read
  (engine's market direction + any distribution/follow-through day a source reports); anything the
  engine flagged overnight.
- `candidates` (up to 10): drawn from the engine only: names on 2+ model lists first, then new model
  signals, CAN SLIM A/B names, insider cluster buys, and research-list names reporting earnings today.
  For each: `ticker`, `models` (engine models that list it), `why` (one line), `case_for`, `case_against`,
  `catalyst` (dated if there is one), `risk`. Note when M says "correction": O'Neil's lean is to wait
  on new stock buys.
- `sections`: "Today's catalysts" (earnings today/tonight for engine names, economic releases; add the matching event
  study for a Fed decision or CPI day per section 2b).

### close (weekdays, after the engine's evening run)
Goal: what happened and what the models did.
- `headline`, `bullets` (3-5): the day in 2-3 drivers with index moves; whether today was a distribution
  or follow-through day; sector leaders/laggards.
- `sections`: "New signals today" (each model's new entries with a one-line why), "Signal ledger"
  (notable winners/losers since entry, any horizons that resolved today), "After hours" (earnings
  results tonight for engine names and the reaction), "Tomorrow" (calendar).
- Wait for the engine: if `status.json` isn't from today's evening run, wait 3 minutes and `git pull`,
  up to 6 times; then write with what you have and say the engine data was late.

### weekly (Friday evening): model review
Goal: model accountability (blueprint section 15).
- `headline` + `bullets`: the week in markets in 3 lines, then the models' week.
- `sections`: one per model: live record at 1/5/20/60 days vs the S&P 500 (from the engine), signals
  this week, best and worst signal, how live compares with the backtest, and a verdict: keep, watch,
  adjust, or retire. A model with fewer than 30 scored 20-day signals gets "too early to judge".
  Then "Confluence": did names on 2+ lists do better than single-model names (if there's data)?
  Then "Biases to watch": look-ahead, survivorship, small samples.

### outlook (Sunday evening): week ahead
Goal: prepare for Monday.
- `headline`, `bullets`: last week in 3 lines; the regime and M read; the 2-3 things that matter most
  this week.
- `sections`: "Calendar" (economic data, Fed, notable earnings — flag engine names), "History says" (event studies
  that match this week's calendar, per section 2b), "Sectors & themes"
  (engine's sector map + any emerging theme with evidence), "Insider buying" (cluster buys worth a look).
- `candidates` (up to 5) with the same fields as premarket, including the case against.

### monthly (first of the month): long-term research
Goal: long-horizon opportunities and portfolio-building education (no personal holdings).
- `sections`: "Regime and what it historically favored" (tendencies, not predictions), "Long-term
  themes" (3 with evidence: spending, earnings, policy, adoption), "Value and quality names" (from the
  value model with the bear case), "Core investing note" (one Bogle principle with a concrete example),
  "Model scorecard so far".

## 4. Write and publish

Write `brief.json` in the scratchpad:

```json
{"type": "premarket", "title": "Premarket · Mon Dec 1", "date": "2026-12-01",
 "headline": "...", "bullets": ["..."],
 "sections": [{"title": "...", "bullets": ["..."]}],
 "candidates": [{"ticker": "NUE", "models": ["Momentum", "CAN SLIM"], "why": "...", "case_for": "...",
                 "case_against": "...", "catalyst": "...", "risk": "..."}],
 "sources": [{"title": "...", "url": "https://..."}]}
```

- `date` is today's date in America/New_York. Bullets are one or two short sentences each (phone-sized).
- Every claim about current markets comes from today's research or the engine; cite links in `sources`.
- End nothing with advice phrasing; these are research rankings, not buy or sell instructions.

Publish from the clone:
```
python3 engine/publish_briefing.py /path/to/brief.json
git add docs/data/briefings
git -c user.name="hq-briefing" -c user.email="noreply@anthropic.com" commit -m "briefing: <type> <date>"
git pull --rebase origin main && git push origin main
```
If the publisher rejects the JSON, fix it and re-run. If the push fails twice, still deliver the message
and say the dashboard copy failed.

## 5. Deliver

Send Chris a short SendUserMessage: the title, the headline, the top 3 bullets (or top 3 candidates
for premarket/outlook, one line each), and "Full briefing on the Investment HQ tablet." Do not describe
your process.
