# Manual Bhavcopy uploads

Set the intended trading date under **Bhavcopy uploads** and select the final NSE Capital Market UDiFF ZIP or CSV, or the **Full Bhavcopy and Security Deliverable data** CSV. Click **Upload Bhavcopy** to import the file. The original filename and the trading dates inside the file must match the selected date. The dashboard saves the available source fields for each matched ETF and shows the import time, trading session, and missing favourite ETF rows.

Run `python3 -B install_local_service.py` from this project to install or reload the macOS user LaunchAgent. It serves the dashboard at http://127.0.0.1:8765/. Its ledger and imports are stored in `~/Library/Application Support/Suyash 6TF Dashboard/data/`. Run `python3 -B dashboard.py` for a foreground preview using the workspace’s `.dashboard-data/` directory.

The dashboard uses the NSE Capital Market calendar to identify the expected completed session. The bundled calendar covers 2026. An updated year can be supplied as `nse-cm-calendar.json` in the service data directory, using the same format as the bundled file.

The ETF Universe page uses the local copy of the [NSE ETF securities list](https://www.nseindia.com/static/market-data/securities-available-for-trading) to identify ETF tickers in each Bhavcopy. Refresh the bundled `nse-etf-securities.csv` from that list and reload the service when new listings need to be recognised. Re-import the relevant Bhavcopy files if their symbols were absent from the previous list.

The dashboard starts with the nine ETFs from the supplied history as favourites. Editing favourites does not change the signals or the Kite ledger. Upload earlier final Bhavcopies to backfill the universe. Historical CSV imports accept ETFs outside the ranking and dates outside the coverage window. The tracker reports rolling one-year coverage separately from the total saved history.
