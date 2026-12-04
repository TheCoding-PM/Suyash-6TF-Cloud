# Prompt — Dashboard layout and usability

Improve the Suyash Trading Desk UI using the shared design in `dist/styles.css` and the existing HTML and JavaScript. The app uses white surfaces, restrained orange accents, distinct status colors, clear focus states, and responsive date, file and table controls. Keep desktop and phone layouts usable. Preserve trading logic and persisted state during visual changes.

- Overview shows Bhavcopy uploads, next-session BUYs, favourites, and sell-all targets. Preserve manual upload date, filename and body-date validation. Show feedback near the form with clear errors.
- Next-session BUYs are sorted S+ → S → A, then lowest RSI, then earliest estimated due date. Missing values sort last within the applicable tie. Keep the backend slot assignment and table order aligned. Keep the table free of a candidate-slot column. Display the estimated date and dynamic remaining/overdue day count without repeating the column title in each cell.
- ETF Universe supports searching by symbol or name, status filters, and favourites where permitted. Keep BUY, HOLD, no qualified pair, and unavailable visually distinct and text-labelled. A read-only member must not get enabled write actions.
- Lag Review has a preview and explicit activation. History Backfill has coverage and receipts. Portfolio Ledger has a dedicated edit and restore flow. Preserve required controls and understandable empty states.

Verify navigation, filters, form validation, keyboard focus, and table rendering. Check all affected pages at desktop and phone widths, verify no page-level horizontal overflow, and allow wide tables to scroll within their own container.
