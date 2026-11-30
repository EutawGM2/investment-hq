# Investment HQ

Always-on market intelligence terminal for a Galaxy tablet (Fully Kiosk), following the Investment HQ blueprint.

- `docs/` — the dashboard, served by GitHub Pages at https://eutawgm2.github.io/investment-hq/
- `docs/data/` — JSON published by the engine (market data only; no personal holdings)
- `engine/` — Python data engine (FRED macro, nightly CAN SLIM screen, earnings, insider buying)
- `.github/workflows/engine.yml` — runs the engine after the close (weekdays), before the open (macro + earnings) and Sunday mornings

Secrets used: `FRED_API_KEY`, `FINNHUB_API_KEY` (repo Settings → Secrets and variables → Actions).
Run it by hand: Actions → engine → Run workflow.

Scores are research rankings, not buy signals or probabilities of profit.
