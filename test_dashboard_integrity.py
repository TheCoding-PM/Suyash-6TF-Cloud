import base64
import csv
import io
import tempfile
import unittest
from datetime import date
from pathlib import Path
from zipfile import ZipFile

import lag_policy
import suyash_6tf_daily as reference
from dashboard import Dashboard, Calendar

SESSION = date(2026, 12, 2)


class DashboardIntegrityTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.app = Dashboard(Path(folder.name) / "data")

    def bhavcopy(self, *symbols, internal_day=SESSION):
        text = io.StringIO()
        writer = csv.writer(text)
        writer.writerow(["TradDt", "TckrSymb", "SctySrs", *reference.UDIFF.values(), "TtlTradgVol"])
        for symbol in symbols:
            bar = self.app.seed[symbol][SESSION]
            writer.writerow([internal_day, symbol, bar["SERIES"], *(bar[k] for k in reference.PRICE), 123])
        archive = io.BytesIO()
        with ZipFile(archive, "w") as file:
            file.writestr("final.csv", text.getvalue())
        return {"name": "BhavCopy_NSE_CM_0_0_0_20261202_F_0000.csv (1).zip",
                "data": base64.b64encode(archive.getvalue()).decode()}

    def test_dates_partial_upload_and_source_fields(self):
        upload = self.app.upload
        with self.assertRaisesRegex(ValueError, "filename date"):
            upload({"session": "2026-12-01", "files": [self.bhavcopy("AUTOBEES")]})
        with self.assertRaisesRegex(ValueError, "file contains"):
            upload({"session": str(SESSION), "files": [self.bhavcopy("AUTOBEES", internal_day=date(2026, 12, 1))]})
        self.assertFalse(self.app.load()["uploads"])
        upload({"session": str(SESSION), "files": [self.bhavcopy("AUTOBEES", "MOREALTY")]})
        upload({"session": str(SESSION), "files": [self.bhavcopy("AUTOBEES")]})
        state = self.app.load()
        self.assertEqual(set(state["uploads"][str(SESSION)]), {"AUTOBEES", "MOREALTY"})
        self.assertEqual(state["bhavcopy_fields"][str(SESSION)]["MOREALTY"]["TtlTradgVol"], "123")

    def test_history_outside_ranking_and_old_range(self):
        csv_data = "SYMBOL,DATE,OPEN,HIGH,LOW,CLOSE,NO. OF TRADES\nNEWETF,2024-01-01,10,11,9,10,120\n"
        result = self.app.import_backfill({"files": [{"name": "new.csv", "data": csv_data}]})
        self.assertEqual(result["receipts"][0]["added"], 1)
        self.assertIn("NEWETF", {row["symbol"] for row in result["rows"]})
        source = self.app.load()["backfill_bars"]["NEWETF"]["2024-01-01"]["SOURCE_FIELDS"]
        self.assertEqual(source["NO. OF TRADES"], "120")

    def test_ledger_corrections_and_restore(self):
        change = self.app.change_ledger
        base = {"symbol": "AUTOBEES", "fill_date": str(SESSION), "slot_id": 1, "fill_price": "10"}
        change({"action": "create", "fill": {**base, "side": "BUY", "trade_id": "buy", "quantity": "2"}})
        change({"action": "create", "fill": {**base, "side": "SELL", "trade_id": "sell", "quantity": "1"}})
        backup = self.app.load()["fills"]
        with self.assertRaises(ValueError):
            change({"action": "delete", "original_id": "buy", "original": backup[0]})
        self.assertEqual(self.app.load()["fills"], backup)
        change({"action": "update", "original_id": "sell", "original": backup[1],
                "fill": {**backup[1], "quantity": "2", "charges": "0.5", "notes": "Correction"}})
        current = self.app.load()["fills"]
        self.assertFalse(self.app.slots(current))
        change({"action": "delete", "original_id": "sell", "original": current[1]})
        change({"action": "restore", "original": self.app.load()["fills"], "fills": backup})
        self.assertEqual(self.app.load()["fills"], backup)
        self.assertEqual(len(self.app.load()["ledger_audit"]), 5)

    def test_rolling_review_and_unknown_calendar(self):
        as_of = date(2026, 12, 4)
        history = self.app.history(self.app.load())
        result = lag_policy.statistics(history, sorted(history), as_of, {})
        self.assertEqual((result["warmup_start"], result["entry_start"], result["entry_stop"]),
                         ("2025-12-04", "2026-03-04", "2026-09-04"))
        self.assertEqual(self.app.buy_estimates({"session": "2026-12-31"}, Calendar(), {}), (None, {}))
