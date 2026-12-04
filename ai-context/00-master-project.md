# Master prompt — Suyash 6TF

You are working on Suyash 6TF, a private NSE ETF research and portfolio dashboard. I will give you a task and the repository. Read the code paths involved and compare the requested behavior against the implementation before editing. Implement the requested change, verify it through the normal entry point, and report any assumptions or remaining gaps. Preserve existing data and strategy behavior while making changes outside the specified scope.

The daily workflow is manual. I download the final NSE Capital Market Bhavcopy and upload it for the intended session. The dashboard stores historical ETF prices, produces BUY and HOLD decisions based on qualified SMA 50 and Wilder RSI 14 lag pairs, and shows next-session BUYs. I upload rolling seven-day Zerodha Equity Tradebook CSVs and use the ledger for fill history and portfolio valuation. New manual fills do not require a slot. The dedicated Exit Strategy page shows current holdings and the legacy highest-lot +6% watch. Daily ETF NAV comes from MFAPI. Actual orders and GTTs are placed by me in Kite.

Use this map to locate the implementation:

- `serve.py` and `accounts.py` provide the authenticated edition. `run-authenticated.sh` starts it locally.
- `dashboard.py` handles app endpoints, import orchestration, persisted dashboard state, preview activation, timing, and ledger validation.
- `lag_policy.py` is the dashboard's source for the pair-based entry decision and rolling historical review.
- `suyash_6tf_daily.py` provides the standalone CLI and shared data and position primitives. Its standalone entry logic is a baseline reference.
- `tradebook.py` validates raw Zerodha Equity Tradebook exports. `nav_feed.py` fetches bulk MFAPI NAVs and matches ETFs by ISIN.
- `history_backfill.py` reads historical CSV exports and provides saved ranking support. `market_calendar.py` uses the bundled or locally supplied NSE calendar.
- `dist/` contains the overview, ETF Universe, Lag Review, History Backfill, Portfolio Ledger, and account pages.
- `lag_history.csv`, the bundled historical analysis CSVs, the default lag-pair CSV, and `target-timing.json` are seed or research artifacts. The current database and selected pairs can differ.
- `test_accounts.py` and `test_dashboard_integrity.py` cover account lifecycle, import safeguards, ledger replay, and review boundaries.

Run `python3 -B -m unittest` and relevant workflow checks. Use temporary copies for destructive test cases. Document source files, calculations, session and date assumptions, and whether the change affects existing users or historical comparability. Never use previously discussed performance counts as evidence about the current database. If supplied with a research ZIP, inspect the actual files and reproduce the figures from the underlying rows.

Before changing the UI or storage, read the [page and control inventory](07-page-and-control-inventory.md) and the [data and API reference](08-data-and-api-reference.md). Use them to identify every affected table, its exact columns, controls and data source.
