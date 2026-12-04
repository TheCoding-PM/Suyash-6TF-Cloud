# Reference — Pages, tables and controls

Use this inventory when an AI agent changes a page, moves a control, adds a column, or tests the dashboard. The column lists give the display order and browser table-body IDs. Keep the headings, rendered cells, empty-state column spans and filter indexes aligned.

This describes the live local UI, including the latest desktop and mobile audit. The authenticated GitHub edition adds the account pages below. Check the target checkout before applying a change. Older deployments can differ from the current checkout.

## Shared layout and behavior

- Main navigation links to Overview, ETF Universe, Lag Review, History Backfill, Ledger and Exit Strategy. The current page is marked. The authenticated version also exposes Account, with Manage users available to the administrator.
- Use white surfaces, restrained orange action accents, descriptive status text, visible focus, a Skip to content link, and table regions that can be focused and scrolled by keyboard. On a phone, navigation can scroll separately. Keep wide data tables inside their own horizontal scrollers.
- Shared table tools provide text search across row cells, a section-specific filter, Clear and a visible result count. When rows exist but the filter matches none, show a no-match row. Page-specific controls and saved workflow behavior take priority over generic tables.
- Currency, prices, quantities, percentage differences and precision are displayed to two decimal places. Date strings, IDs, row counts and lag integers keep their own format. Store unrounded inputs and results. Copy target uses the stored target value.
- Keep BUY, HOLD, no qualified pair and data unavailable distinct. The rating is an entry signal grade. NAV Premium, Discount and At NAV describe price versus fund value independently of the signal.
- Establish a loading, empty, success and error state for any table or upload being changed. Show which date or dataset the number refers to. Local browser verification previously covered Chrome at 390 px and 1280 px.

## Overview — `/`

Source: `dist/index.html`, `dist/app.js` and `dist/tradebook.js`. Shortcuts lead to Favourites, Exit Strategy, Upload Zerodha CSV and Trade ledger.

- **Metrics:** Latest market session with its data status, next-session BUY count, and portfolio value with invested amount and valuation date. Partial portfolio coverage is identified when applicable.
- **Bhavcopy uploads:** Intended Trading date picker, one CSV/ZIP file input, and Upload Bhavcopy. The filename and in-file trading date must agree with the selected date. The receipt displays Last successful import, Imported session and Missing favourite rows. Failed validation shows an error near the form.
- **Next-session BUYs:** Header shows the signal’s closing date and intended next session. **Sort BUYs** defaults to grade S+ → S → A, then lowest RSI, then earliest estimated median due date with missing dates last, then ticker alphabetically. Rank precedes ETF and retains the canonical ranking if the display sort changes. The table opens with five rows and **Load 5 more** reveals another five. **Largest NAV discount first** changes the display order only. It sorts by the signed percentage and leaves missing entries last. The table also has text search and Grade filtering.
- **Favourite ETFs:** Choose an ETF and click Add. Remove acts on that ETF’s row. Search and Signal filters apply to the table.
- **Previous trades:** Upload the Zerodha Console Equity Tradebook CSV with Choose File and Upload Tradebook. The receipt reports added fills, duplicates and conflicts. The table supports text search and Side filtering.
- **Portfolio ledger:** Manage ledger opens the full Ledger page. The Holding and fill history disclosure shows combined history and the total spent on Zerodha BUYs before charges. The compact table supports text search and Side filtering.

| Table and body ID | Columns in order |
|---|---|
| Next-session BUYs · `passing-rows` | Rank, ETF, Signal, Close, SMA 50, RSI 14, Qualified pair triggers, NAV premium / discount, Indicative +6% target, Estimated due date |
| Favourite ETFs · `signal-rows` | ETF, Signal, Close, SMA 50, RSI 14, Qualified pair triggers, Favourite |
| Previous trades · `tradebook-rows` | Trade date, Symbol, Side, Quantity, Fill price (₹), Exchange, Order ID, Trade ID |
| Holding and fill history · `fill-rows` | Date, Reference, Side, ETF, Price, Quantity, Trade value, Source |

Each NAV badge includes its comparison date and identifies an earlier session. An indicative GTT uses a provisional price and shows the historical median due date and countdown where available. Qualified pair triggers can expand to show the lags and grades.

## ETF Universe — `/universe`

Source: `dist/universe.html` and `dist/app.js`. It shows the full ETF universe regardless of favourites. The page reports filtered ETF count, session date, saved NAV coverage and last sync timestamp.

- **Controls:** Refresh NAVs, search by ticker or name, Signal filter (BUY, HOLD, No qualified pair, Data unavailable), NAV status filter (Premium, Discount, At NAV, Unavailable), Watchlist filter (all, favourites, other), Clear filters, and Previous / Next navigation. Current local pagination shows 50 ETFs per page in ticker order. Filtering resets to page one.
- **Favourites:** The heart toggles save status and has a descriptive label and pressed state. The signed-in member edition has read-only access, with write controls removed.
- **NAV semantics:** Close is the signal session’s NSE close. NAV-date close comes from the date shown in NAV date. Difference is computed from that matched pair. Leave the comparison blank if a same-date pair is unavailable.

| Table and body ID | Columns in order |
|---|---|
| ETF signals · `universe-rows` | Favourite, ETF, Signal, Close, SMA 50, RSI 14, Qualified pair triggers, Saved sessions, NAV, NAV date, NAV-date close, NAV status, Difference (₹), Difference (%) |

## Lag Review — `/lag-review`

Source: `dist/lag-review.html`, `dist/lag-review.js` and `lag_policy.py`.

- **Generate preview** evaluates saved history with three months of warmup, six months of entry dates and three months of follow-up. The page reports active pair and ETF counts, evaluation coverage, date boundaries, and that the comparison is in-sample.
- Preview and pair activation are separate from daily signals. **Activate reviewed pairs** confirms the current draft and replaces active configuration. Busy, error and successful status text stays near the workflow.
- Candidate rows support ETF filtering and search. Expand **See N pairs** to inspect SMA and RSI lags, hits, total triggered entries, and precision. Insufficient data is identified as No eligible entries.

| Table and body ID | Columns in order |
|---|---|
| Candidate pairs · `results` | ETF, Entries, Prices through, Pairs active → proposed, Baseline hits / false, Active hits / false, Proposed hits / false |

## History Backfill — `/history-backfill`

Source: `dist/history-backfill.html`, `dist/history-backfill.js` and `history_backfill.py`.

- **Coverage cards:** Year range covered, Partial history and Missing history. The table also reports the rolling coverage period and the saved Bhavcopy sessions used for ranked ETFs. Unranked ETFs can still be imported.
- **Controls:** Historical NSE CSVs picker accepts multiple files. Import CSVs processes the batch. A receipt identifies added rows, conflicts, or file errors. Search and Coverage filtering act on rendered rows.
- Daily rows counts all saved dates. Year coverage is a check of date range and gaps. An unranked ETF can have blank ranked traded value and a real candle history.

| Table and body ID | Columns in order |
|---|---|
| Historical imports · `backfill-rows` | Rank, ETF, Avg. traded value (₹), Daily rows, First price, Latest price, Coverage, Last backfill attempt |

## Portfolio Ledger — `/ledger`

Source: `dist/ledger.html` and `dist/ledger.js`. Upload Zerodha CSV links to the Overview Tradebook uploader.

- **Metrics:** Invested in open holdings, Portfolio value with latest saved session date, Unrealized gain / loss. Valuation warnings identify earlier marks, missing closes, or sells with insufficient purchase history. Gross Zerodha BUYs before charges is displayed separately above Fill history.
- **Fill history:** Search and Side filter display imported and manual records together in descending date order. Zerodha CSV rows show the order ID in Notes, leave unavailable charges blank, and have no manual edit or delete action.
- **ETF holdings and purchases:** Each ETF has an independent card. Show open quantity, remaining purchase cost, latest saved close and date, market value, and unrealized gain or loss in rupees and percent. The purchase table lists original and remaining quantities; fully sold rows retain the original fill but have no unrealized return. Match sells oldest first (FIFO). A collapsed Transactions section lists BUY and SELL history per ETF. Positive and negative figures use both signed numbers and color.
- **Add fill:** The form starts collapsed. Fields in order are Source (Kite fill or Existing holding), Side (BUY or SELL), ETF, Trade date, Quantity, Price per unit (₹), Charges (₹), Trade reference and Notes. Source, side, date, symbol and numeric validity are checked by the server. Existing holding is a BUY. New entries do not require slots. A trade reference is required for a Kite fill and can be generated for an existing holding.
- **Edit/Delete:** Manual actions use the original saved record to detect concurrent edits. Cancel closes the editor and returns focus to Add fill. Delete and restore require confirmation. Legacy rows retain their internal slot reference for integrity purposes.
- **Ledger backup:** Download backup exports the manual fills in versioned JSON. Restore ledger JSON validates a replacement manual fill list before committing. Raw Tradebook rows and price history remain stored separately.

| Table and body ID | Columns in order |
|---|---|
| Fill history · `ledger-rows` | Date, ETF, Side, Quantity, Price (₹), Trade value, Charges (₹), Reference, Source, Notes, Actions |
| ETF card purchases | Buy date, Buy price, Bought, Remaining, Gain / loss (₹), Gain / loss (%) |
| ETF card transactions | Date, Side, Quantity, Fill price, Trade value, Reference |

## Exit Strategy — `/exit-strategy`

Source: `dist/exit-strategy.html` and `dist/app.js`.

- **Open holdings** shows net quantities reconstructed from saved trades and manual fills. It reports the source session and dates of the actual marks. The Open ledger button returns to Ledger.
- **Sell-all watch** uses legacy lots. It detects the documented +6% group target and flags unclear sequencing if a same-day candle touched the target after a new fill was recorded. Copy target copies the raw numeric value. It does not place an order. The estimated date and countdown are historical guides.
- **Four lots, one exit target** is a separate demo using ₹10, ₹12, ₹9 and ₹8 to show ₹12.72. It is excluded from the ledger and valuation.
- Open holdings supports search and ETF filter. Sell-all watch supports search and Status filter. Raw Tradebook holdings are valued without applying an exit lot allocation.

| Table and body ID | Columns in order |
|---|---|
| Open holdings · `exit-holdings` | ETF, Quantity, Average buy cost, Last close, Close date, Market value, Unrealized gain / loss |
| Sell-all watch · `position-rows` | ETF, Open lots, Quantity, Highest fill, GTT target, Session high, Status, Estimated due date |

## Authenticated edition — `/login`, `/account`, `/admin`

Source: `serve.py`, `accounts.py`, `dist/auth.js` and their HTML files. These pages have no data tables.

| Page | Fields, controls and states |
|---|---|
| Sign in | Username, Password, Sign in. Successful sign-in redirects by role. A temporary password requires first-sign-in change. |
| Your account | Signed-in username or first-login instruction, Current password, New password, Change password, Dashboard link and Sign out. The password minimum is 14 characters. |
| Manage users | Username, Temporary password and Add user. The user list shows name and administrator, member or awaiting first sign-in status. Remove is available for member accounts and needs confirmation. Links return to Dashboard or Your account. |

Member access exposes ETF signals and NAV values. The ledger, Tradebook, upload, strategy activation and user management remain administrator-only. Never include private financial records or real credentials in examples or tests.
