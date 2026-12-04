# Reference — API, stored data and calculation ownership

Use this alongside the [page and control inventory](07-page-and-control-inventory.md). The exact code is the source of truth. Use synthetic records or a temporary state directory when testing a write.

## Entry points and responsibilities

| File | Responsibility |
|---|---|
| `dashboard.py` | Local HTTP service, request validation, shared state, import receipts, lookup and display payloads, rankings, lag preview activation, legacy exit targets and portfolio valuation |
| `serve.py`, `accounts.py` | Authenticated edition, role and origin checks, password changes and session lifecycle |
| `postgres_store.py`, `migrate_to_neon.py`, `render.yaml` | Optional hosted storage adapter, checked migration and Render configuration. Presence in Git does not imply an active cloud deployment. |
| `suyash_6tf_daily.py`, `market_calendar.py` | CLI baseline and common candle/position helpers, market-session selection and IST dates |
| `lag_policy.py` | SMA 50, Wilder RSI 14, pair votes, grades and rolling historical research |
| `history_backfill.py`, `nav_feed.py`, `tradebook.py` | Historical CSV normalization, published NAV feed matching, and Zerodha Tradebook schema |
| `dist/app.js` | Overview, Universe and Exit rendering, quote timing, interactive filters and refresh |
| `dist/table-tools.js` | Shared table search, filters, row counts, no-match states and keyboard-scroll regions in the audited local UI |
| `dist/ledger.js`, `dist/tradebook.js`, `dist/lag-review.js`, `dist/history-backfill.js`, `dist/auth.js` | Dedicated workflow controls and result rendering |

## Dashboard endpoints

Local writes use JSON. Portfolio, authentication and strategy mutations require the administrator in the authenticated edition. A member’s dashboard payload is limited to Universe data. Keep live records and raw credentials out of Git, exported documentation and screenshots.

| Method and path | Input and result |
|---|---|
| GET `/api/dashboard` | Shared snapshot for Overview, Universe, Ledger and Exit Strategy. The dashboard refreshes with the latest saved state. |
| POST `/api/bhavcopy` | `session` and `files` entries containing `name` and `data`. CSV is text and ZIP is base64. Validates filename and internal dates and returns a refreshed dashboard snapshot. |
| GET `/api/history-backfill` | Ranking sessions, one-year coverage start/end, and tracker rows with rank, symbol, traded value, saved row count, first/latest dates and receipt. |
| POST `/api/history-backfill` | `files` array with `name` and CSV text in `data`. Returns tracker data and receipts, including counts for added, existing, conflicts and excluded future rows. |
| GET `/api/lag-review` | Current draft, last active review and active ETF and pair counts. |
| POST `/api/lag-review` | `action: generate` creates a rolling preview. `action: activate` must include its current `draft_id`. Returns refreshed review data. |
| GET `/api/tradebook` | Raw saved Tradebook trades newest first by trade date and execution time, with a trade ID tie-breaker. |
| POST `/api/tradebook` | `csv` containing the Equity Tradebook text. Returns `trades`, `added`, `duplicates` and `conflicts`. All rows are parsed before any save. |
| POST `/api/ledger` | `action` is create, update, delete or restore. Create uses `fill`. Edit and delete use `original_id` and `original`; edit also uses `fill`. Restore uses current `original` and replacement `fills`. Returns a dashboard snapshot. |
| POST `/api/fills` | Compatibility endpoint for creating a manual fill, returning a dashboard snapshot. The Ledger UI uses `/api/ledger`. |
| POST `/api/favourites` | ETF `symbol` and boolean `selected`. Returns a dashboard snapshot. |
| POST `/api/nav-sync` | Empty JSON object. Returns sync time, matched ISIN count, updated count and conflict count. |
| GET `/api/demo` | Synthetic lots and sell-all calculation for the Exit Strategy example. |
| GET `/healthz` | Hosted service readiness endpoint. Returns no portfolio data. |
| POST `/api/login`, GET `/api/account` | Sign in using `name` and `password`, then read the current account and first-login requirement. |
| POST `/api/password`, POST `/api/logout` | Change a password using `current` and `password`, or revoke the current session on logout. |
| GET/POST `/api/users` | Admin user list. Create uses `action: create`, `name` and `password`. Remove uses `action: remove` and `name`. |

## Snapshot fields consumed by the UI

| Group | Fields and meaning |
|---|---|
| Session | `session` is the close date being evaluated. `available_session` is the latest saved trading session. `awaiting_session` means the expected final Bhavcopy is missing. `next_buy_session` can be unavailable when calendar coverage ends. `last_import` describes the latest successful Bhavcopy. |
| ETF universe | `etf_names`, `favourites`, `missing_symbols`, `signals`. Each signal has a code and available indicators. `history_sessions` is its saved session count through the evaluation date. The BUY signal may include `buy_grade`, `qualified_pairs` and `trigger_pairs`. |
| Next-session BUYs | `next_session_buy_signals` follows canonical signal grade, RSI and due-date ranking with symbol as final fallback. `buy_estimates` includes indicative target and timing. The NAV sort is a browser presentation choice. |
| Ledger | `fills` is editable manual history. `fill_history` combines imported display records and manual records and adds `trade_value`. Imported rows use `origin: TRADEBOOK`. `tradebook_buy_value` is all imported BUY value before charges. |
| Portfolio | `portfolio_summary` has invested, market value, unrealized rupees and percentage, session, per-ETF holdings, and ETF cards including original and remaining purchase quantities. Coverage warnings are in `missing`, `stale` and `unmatched`. |
| Legacy exit | `positions` holds sell-all status, open-lot quantity, highest fill, session high, trigger and timing. Legacy slot and candidate-assignment fields can remain in the API even though the current ledger UI is slot-free. |
| NAV | `nav` is per ETF and includes date and NAV for the latest saved record. Same-date comparisons can add close, difference, premium percentage and status. `nav_sync` is the feed receipt. NAV is not an entry signal input. |
| Access | The authenticated member snapshot includes `read_only` and only permitted public-facing Universe fields. The client never determines authorization. |

## Persistent state

The local dashboard uses an atomically replaced `state.json`. The authenticated edition can store the same dashboard document in PostgreSQL `dashboard_state`, with users, sessions and login-attempt records in separate tables. The local authenticated edition stores accounts in SQLite. Never commit these files, credentials or exported trade history.

| Key | Granularity and overwrite rules |
|---|---|
| `uploads` | Session → symbol → normalized OHLC and series. A partial re-upload preserves saved symbols. Conflicting prices are rejected to protect historical comparability. |
| `bhavcopy_fields` | Session → symbol → available source fields. Keep volume, turnover, trade count and source-specific extra fields where available. |
| `backfill_bars`, `backfill_receipts` | Symbol → session → imported bars and available source fields. Keep latest per-symbol import receipts and report conflicts. Seed history is a bundled input; the calculation view merges seed, backfill and daily uploads. |
| `tradebook` | Stable key made from trade date, exchange, segment and trade ID. Same-order partial fills remain separate. Exact duplicates are skipped. Conflicting rows are flagged and the saved row stays in place. Optional fields like ISIN and execution time are retained when provided. |
| `fills`, `ledger_audit` | Manual fill records and change log. Historic slot IDs stay readable. New manual fills can have no slot. Edit, delete and restore validate the replay first. |
| `favourites` | Saved ETF symbols used by Universe filters and Overview. |
| `active_lag_pairs`, `lag_review_active`, `lag_review_draft` | Activated configuration and separate draft and activation metadata. Each pair stores SMA lag, RSI lag, hits and false BUYs. |
| `nav_values` | ISIN → NAV date → NAV and scheme code. The bulk report can include older dates. Use source dates rather than fetch time when joining. |
| `nav_comparisons` | Symbol → session → NAV, close, signed difference, percent and classification. Recomputed after a NAV refresh or price import and initialized from existing NAVs on startup where needed. |
| `nav_sync`, `last_import` | The latest successful NAV and Bhavcopy receipts. |

## Calculation and change checklist

- **BUY** uses the close, SMA 50 and Wilder RSI 14 with ETF-specific, qualified active pairs. Entry applies to the next trading session. The next-open price is distinct from the closing signal price.
- **Trade value** is quantity × fill price. **Portfolio invested** is the sum of remaining purchase costs after matching sells oldest first (FIFO). **Market value** marks each tracked position at its most recent eligible saved close. Per-purchase gain equals (close − fill price) × remaining quantity. Its percentage uses the fill price as denominator. The ETF percentage divides total unrealized gain by remaining invested cost. **Unrealized gain/loss** is market value less open cost. Do not substitute accumulated BUY turnover for open cost.
- **Premium/discount** uses `close − NAV` and `(close − NAV) ÷ NAV × 100`, matched by date, with no rounding until display. Positive means premium, negative means discount. Intraday iNAV is a different feed. No live premium cap has been approved.
- **Legacy exit target** is highest-priced open lot × 1.06. Tradebook imports currently support valuation and history. They do not establish legacy exit lots. The 60-session fallback remains deferred.
- **Timing** is based on earlier successful windows and uses calendar days. Show its sample context and distinguish a missing estimate from a confirmed date.
- Validate API permission boundaries, repeated uploads, conflicting imports, missing prices or NAV, filter empty states, mobile scroll, and table column alignment before calling a UI task complete.
