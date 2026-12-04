"""Local Suyash 6TF dashboard. Run with python3 dashboard.py."""
import argparse
import csv
import logging
import json
import re
import tempfile
from collections import defaultdict, deque
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Lock, RLock, Thread
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

from market_calendar import Calendar, now_ist
from zoneinfo import ZoneInfo

import suyash_6tf_daily as reference
import lag_policy
import nav_feed
from history_backfill import normalize_history
from tradebook import read_tradebook

ROOT = Path(__file__).resolve().parent
SEED = ROOT / "Suyash_6TF_Complete_Analysis/05_Daily_Indicator_Data.csv"
STATE = ROOT / ".dashboard-data"
ETF_MASTER = ROOT / "nse-etf-securities.csv"
MAX_REQUEST = 64 * 1024 * 1024
DELIVERY_COLUMNS = {
    "TradDt": "DATE1", "TckrSymb": "SYMBOL", "SctySrs": "SERIES",
    **{field: f"{price}_PRICE" for price, field in reference.UDIFF.items()},
}


def today():
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


def positive_decimal(value):
    value = str(value).strip()
    if not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,8})?", value) or Decimal(value) <= 0:
        raise ValueError("Enter a positive number with up to eight decimal places.")
    return Decimal(value)


def normalize_delivery_csv(path):
    """Translate NSE Full Bhavcopy and Security Deliverable CSV to UDiFF columns."""
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if not reader.fieldnames:
            return path
        reader.fieldnames = [field.strip() for field in reader.fieldnames]
        if not set(DELIVERY_COLUMNS.values()).issubset(reader.fieldnames):
            return path
        normalized = path.with_suffix(".normalized.csv")
        with normalized.open("w", encoding="utf-8", newline="") as target:
            writer = csv.DictWriter(target, fieldnames=list(dict.fromkeys([*reader.fieldnames, *DELIVERY_COLUMNS])))
            writer.writeheader()
            for row in reader:
                mapped = {**row, **{key: (row[label] or "").strip() for key, label in DELIVERY_COLUMNS.items()}}
                mapped["TradDt"] = datetime.strptime(mapped["TradDt"], "%d-%b-%Y").date().isoformat()
                writer.writerow(mapped)
    return normalized


class Dashboard:
    def __init__(self, directory=STATE):
        self.path = directory / "state.json"
        self.write_lock = RLock()
        self.nav_lock = Lock()
        self.seed = reference.load_history(SEED)
        for symbol, bars in reference.load_history(ROOT / "lag_history.csv").items():
            self.seed.setdefault(symbol, {}).update(bars)
        self.default_pairs = lag_policy.load_bundle(ROOT / "Suyash_6TF_Multiple_Lag_Sets.csv")
        self.target_timing = json.loads((ROOT / "target-timing.json").read_text())
        self.history_ranking = json.loads((ROOT / "history-ranking.json").read_text())
        with ETF_MASTER.open(encoding="utf-8-sig", newline="") as file:
            listings = list(csv.DictReader(file))
            self.etfs = {row["Symbol"].strip(): row["SecurityName"].strip() for row in listings}
            self.etf_isins = {row["Symbol"].strip(): row["ISINNumber"].strip().upper() for row in listings}
        self.seed_day = max(map(max, self.seed.values()))
        self.series = {symbol: bars[max(bars)]["SERIES"] for symbol, bars in self.seed.items()}

    def load(self):
        if self.path.exists():
            return json.loads(self.path.read_text())
        return {"uploads": {}, "fills": []}

    def save(self, state):
        self.path.parent.mkdir(exist_ok=True, mode=0o700)
        with tempfile.NamedTemporaryFile(mode="w", dir=self.path.parent, delete=False) as file:
            json.dump(state, file)
        Path(file.name).replace(self.path)

    def history(self, state):
        history = {symbol: bars.copy() for symbol, bars in self.seed.items()}
        for symbol, bars in state.get("backfill_bars", {}).items():
            saved = history.setdefault(symbol, {})
            for session, bar in bars.items():
                saved.setdefault(date.fromisoformat(session), {
                    "SERIES": bar["SERIES"], **{key: Decimal(bar[key]) for key in reference.PRICE}
                })
        for session, candles in state["uploads"].items():
            for symbol, bar in candles.items():
                history.setdefault(symbol, {})[date.fromisoformat(session)] = {
                    "SERIES": bar["SERIES"], **{key: Decimal(bar[key]) for key in reference.PRICE}
                }
        return history

    def sync_nav(self, request=None):
        if not self.nav_lock.acquire(blocking=False):
            raise ValueError("A NAV sync is already running.")
        try:
            now = now_ist()
            isins = {isin for isin in self.etf_isins.values() if isin}
            latest, conflicts = nav_feed.match_latest(nav_feed.fetch(), isins, now.date())
            with self.write_lock:
                state = self.load()
                saved = state.setdefault("nav_values", {})
                added = 0
                for isin, value in latest.items():
                    series = saved.setdefault(isin, {})
                    day = value["date"]
                    record = {"nav": value["nav"], "scheme_code": value["scheme_code"]}
                    added += series.get(day) != record
                    series[day] = record
                status = {"at": now.isoformat(), "matched_isins": len(latest),
                          "updated": added, "conflicts": len(conflicts)}
                state["nav_sync"] = status
                self.refresh_nav_comparisons(state)
                self.save(state)
            return status
        finally:
            self.nav_lock.release()

    def daily_nav_sync(self, stop):
        while not stop.is_set():
            try:
                now = now_ist()
                due = now.date() if now.time() >= time(23, 30) else now.date() - timedelta(days=1)
                state = self.load()
                stamp = state.get("nav_sync", {}).get("at")
                if not stamp or datetime.fromisoformat(stamp) < datetime.combine(due, time(23, 30), now.tzinfo):
                    self.sync_nav()
            except (OSError, ValueError):
                logging.warning("Daily NAV sync unavailable. Will retry later.")
            stop.wait(30 * 60)

    def refresh_nav_comparisons(self, state):
        saved_nav = state.get("nav_values", {})
        if not saved_nav:
            return
        comparisons = {}
        for symbol, bars in self.history(state).items():
            for session, record in saved_nav.get(self.etf_isins.get(symbol), {}).items():
                bar = bars.get(date.fromisoformat(session))
                if bar is None:
                    continue
                close = bar["CLOSE"]
                nav = Decimal(record["nav"])
                difference = close - nav
                status = "Premium" if difference > 0 else "Discount" if difference < 0 else "At NAV"
                comparisons.setdefault(symbol, {})[session] = {
                    "nav": str(nav), "close": str(close), "difference": str(difference),
                    "premium_pct": str(difference / nav * 100), "status": status
                }
        state["nav_comparisons"] = comparisons

    def nav_snapshot(self, state, history):
        saved = state.get("nav_values", {})
        comparisons = state.get("nav_comparisons", {})
        result = {}
        for symbol in history:
            series = saved.get(self.etf_isins.get(symbol))
            if series:
                day = max(series)
                result[symbol] = {"date": day, "nav": series[day]["nav"],
                                  **comparisons.get(symbol, {}).get(day, {})}
        return result

    def initialize_nav_comparisons(self):
        with self.write_lock:
            state = self.load()
            if state.get("nav_values") and "nav_comparisons" not in state:
                self.refresh_nav_comparisons(state)
                self.save(state)

    def backfill_tracker(self):
        state = self.load()
        history = self.history(state)
        end = date.fromisoformat(self.history_ranking["ranking_sessions"][-1])
        end = max(end, max(map(max, history.values())))
        start = lag_policy.months_before(end, 12) + timedelta(days=1)
        rows = []
        ranking = self.history_ranking["ranking"]
        ranked_symbols = {item["symbol"] for item in ranking}
        other_symbols = sorted(history.keys() - ranked_symbols)
        for item in ranking + [{"symbol": symbol, "rank": None, "turnover": None}
                               for symbol in other_symbols]:
            symbol = item["symbol"]
            saved_dates = sorted(history.get(symbol, {}))
            dates = [day for day in saved_dates if start <= day <= end]
            spans = bool(dates and dates[0] <= start + timedelta(days=7)
                         and dates[-1] == end
                         and all((right-left).days <= 7 for left, right in zip(dates, dates[1:])))
            record = state.get("backfill_receipts", {}).get(symbol, {})
            rows.append({**item, "bars": len(saved_dates), "first": str(saved_dates[0]) if saved_dates else None,
                         "latest": str(saved_dates[-1]) if saved_dates else None,
                         "coverage": "Year range covered" if spans else "Partial" if saved_dates else "Missing",
                         "last_import": record})
        return {"start": str(start), "end": str(end), "ranking_sessions": self.history_ranking["ranking_sessions"],
                "rows": rows}

    def import_backfill(self, request):
        files = request.get("files", [])
        with self.write_lock:
            state = self.load()
            history = self.history(state)
            received = state.setdefault("backfill_receipts", {})
            destination = state.setdefault("backfill_bars", {})
            receipts = []
            for file in files:
                name = Path(file["name"]).name
                try:
                    groups = normalize_history(name, file["data"])
                except (ValueError, ArithmeticError, csv.Error) as error:
                    receipts.append({"file": name, "error": str(error)})
                    continue
                for symbol, rows in groups.items():
                    counts = {"added": 0, "existing": 0, "conflicts": 0, "outside_range": 0}
                    saved = history.setdefault(symbol, {})
                    for day, bar in rows:
                        if day > today():
                            counts["outside_range"] += 1
                            continue
                        parsed = {key: Decimal(bar[key]) for key in reference.PRICE} | {"SERIES": "EQ"}
                        if day in saved:
                            if saved[day] == parsed:
                                counts["existing"] += 1
                                stored = destination.setdefault(symbol, {})
                                stored[str(day)] = {**stored.get(str(day), {}), **bar}
                            else:
                                counts["conflicts"] += 1
                            continue
                        destination.setdefault(symbol, {})[str(day)] = bar
                        saved[day] = parsed
                        counts["added"] += 1
                    receipt = {"file": name, "symbol": symbol, "status": "Imported",
                               "at": now_ist().isoformat(), **counts}
                    received[symbol] = receipt
                    receipts.append(receipt)
            self.refresh_nav_comparisons(state)
            self.save(state)
        return {"receipts": receipts, **self.backfill_tracker()}

    @staticmethod
    def tradebook_result(state):
        trades = state.get("tradebook", {}).values()
        return {"trades": sorted(trades, key=lambda row: (
            row["trade_date"], row.get("order_execution_time", ""), row["trade_id"]
        ), reverse=True)}

    def import_tradebook(self, request):
        rows = read_tradebook(request["csv"])
        with self.write_lock:
            state = self.load()
            saved = state.setdefault("tradebook", {})
            counts = {"added": 0, "duplicates": 0, "conflicts": []}
            for key, row in rows:
                if key not in saved:
                    saved[key] = row
                    counts["added"] += 1
                elif saved[key] == row:
                    counts["duplicates"] += 1
                else:
                    counts["conflicts"].append({"date": row["trade_date"], "symbol": row["symbol"],
                                                "trade_id": row["trade_id"]})
            if counts["added"]:
                self.save(state)
            return {**self.tradebook_result(state), **counts}

    def upload(self, request):
        expected = date.fromisoformat(request["session"])
        files = request["files"]
        if not isinstance(files, list) or not files:
            raise ValueError("Choose one or more final NSE CM UDiFF Bhavcopy files.")
        from base64 import b64decode

        payloads = []
        for item in files:
            name = Path(item["name"]).name
            core = re.sub(r" \(\d+\)(?=\.|$)", "", name)
            udiff = re.fullmatch(r"BhavCopy_NSE_CM_\d+_\d+_\d+_(\d{8})_F_\d+\.csv(?:\.zip)?", core, re.I)
            delivery = re.fullmatch(r"sec_bhavdata_full_(\d{8})\.csv", core, re.I)
            match = udiff or delivery
            if not match:
                raise ValueError(f"{name}: expected an original dated NSE Bhavcopy filename.")
            named_day = datetime.strptime(match[1], "%Y%m%d" if udiff else "%d%m%Y").date()
            if named_day != expected:
                raise ValueError(f"{name}: filename date {named_day} does not match intended session {expected}.")
            if name.lower().endswith(".zip"):
                payload = b64decode(item["data"], validate=True)
            else:
                payload = item["data"].encode("utf-8")
            payloads.append((name, payload))
        return self.snapshot(self.import_files(payloads, expected))

    def import_files(self, files, expected, now=None):
        now = now or now_ist()
        with self.write_lock, tempfile.TemporaryDirectory() as directory:
            state = self.load()
            history = self.history(state)
            for symbol in self.etfs:
                history.setdefault(symbol, {})
            series = {**dict.fromkeys(history, "EQ"), **self.series}
            for index, (name, payload) in enumerate(files):
                path = Path(directory) / (str(index) + Path(name).suffix.lower())
                if path.suffix not in {".csv", ".zip"}:
                    raise ValueError("Choose a .csv or .zip file.")
                path.write_bytes(payload)
                if path.suffix == ".zip":
                    with ZipFile(path) as archive:
                        if sum(info.file_size for info in archive.infolist()) > MAX_REQUEST:
                            raise ValueError("The uncompressed ZIP exceeds 64 MB.")
                if path.suffix == ".csv":
                    path = normalize_delivery_csv(path)
                raw_rows = list(reference.rows(path, ("TradDt", "TckrSymb", "SctySrs")))
                for row in raw_rows:
                    if row["TradDt"] != str(expected):
                        raise ValueError(f"Expected trading date {expected}, file contains {row['TradDt']}.")
                day, observed = reference.add_bhavcopy(path, history, series)
                destination = state["uploads"].setdefault(str(day), {})
                destination.update({
                    symbol: {key: str(value) for key, value in history[symbol][day].items()}
                    for symbol in sorted(observed)
                })
                raw = state.setdefault("bhavcopy_fields", {}).setdefault(str(day), {})
                raw.update({row["TckrSymb"].strip().upper(): row for row in raw_rows
                            if series.get(row["TckrSymb"].strip().upper()) == row["SctySrs"].strip().upper()})
                state["last_import"] = {
                    "at": now.isoformat(), "session": str(day),
                    "missing": sorted(set(self.series) - destination.keys()),
                    "trigger": "manual upload",
                }
            self.refresh_nav_comparisons(state)
            self.save(state)
            return state

    @staticmethod
    def slots(fills):
        slots = {}
        for fill in fills:
            slot = fill.get("slot_id")
            if slot is None:
                continue
            if fill["side"] == "BUY":
                slots[slot] = {key: fill[key] for key in reference.LEDGER}
            else:
                remainder = Decimal(slots[slot]["quantity"]) - Decimal(fill["quantity"])
                if remainder == 0:
                    del slots[slot]
                else:
                    slots[slot]["quantity"] = str(remainder)
        return slots

    def change_ledger(self, request):
        with self.write_lock:
            state = self.load()
            before = state["fills"]
            action = request["action"]
            proposed = before.copy()
            if action == "create":
                proposed.append(request["fill"])
            elif action == "restore":
                if before != request.get("original"):
                    raise ValueError("The ledger changed. Reload before restoring.")
                proposed = request["fills"]
                if not isinstance(proposed, list):
                    raise ValueError("The ledger backup must contain a list of fills.")
            elif action in {"update", "delete"}:
                index = next((i for i, fill in enumerate(before)
                              if fill["trade_id"] == request["original_id"]), None)
                if index is None or before[index] != request.get("original"):
                    raise ValueError("This fill changed. Reload the ledger before saving.")
                if action == "delete":
                    proposed.pop(index)
                else:
                    proposed[index] = request["fill"]
            else:
                raise ValueError("Choose a ledger action.")
            validated = []
            history = self.history(state)
            for fill in proposed:
                validated.append(self.validate_fill(fill, validated, history))
            state["fills"] = validated
            state.setdefault("ledger_audit", []).append({
                "at": now_ist().isoformat(), "action": action,
                "removed": [fill for fill in before if fill not in validated],
                "added": [fill for fill in validated if fill not in before],
            })
            self.save(state)

    def add_fill(self, fill):
        self.change_ledger({"action": "create", "fill": fill})
        return self.snapshot()

    def validate_fill(self, fill, fills, history):
        slot = int(fill["slot_id"]) if fill.get("slot_id") is not None else None
        day = date.fromisoformat(fill["fill_date"])
        side = fill["side"]
        symbol = fill["symbol"]
        origin = fill.get("origin", "KITE")
        if origin not in {"KITE", "EXISTING"} or (origin == "EXISTING" and side != "BUY"):
            raise ValueError("An existing holding must be added as a BUY lot.")
        trade_id = fill.get("trade_id", "").strip()
        if origin == "EXISTING" and not trade_id:
            trade_id = f"Existing lot {uuid4().hex[:16]}"

        price = positive_decimal(fill["fill_price"])
        quantity = positive_decimal(fill["quantity"])
        charges = str(fill.get("charges") or "0").strip()
        if not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,8})?", charges):
            raise ValueError("Enter nonnegative charges.")
        charges = Decimal(charges)
        notes = str(fill.get("notes") or "").strip()
        if len(notes) > 500:
            raise ValueError("Keep fill notes within 500 characters.")
        if (slot is not None and not 1 <= slot <= 25) or day > today() or side not in {"BUY", "SELL"} or symbol not in history:
            raise ValueError("Check the ETF, side, and confirmed fill date.")
        if not trade_id or len(trade_id) > 80:
            raise ValueError("Enter a Kite trade ID or leave the existing holding reference blank.")
        if any(event["trade_id"] == trade_id for event in fills):
            raise ValueError("This trade reference is already recorded.")
        if slot is not None:
            latest = next((event for event in reversed(fills) if event.get("slot_id") == slot), None)
            if latest and day < date.fromisoformat(latest["fill_date"]):
                raise ValueError("Enter fills in trade-date order for each slot.")
            current = self.slots(fills).get(slot)
            if side == "BUY" and current:
                raise ValueError("Choose a free slot for this buy fill.")
            if side == "SELL" and (not current or current["symbol"] != symbol or quantity > Decimal(current["quantity"])):
                raise ValueError("Choose an open slot for this ETF and sell at most its remaining quantity.")
        return dict(slot_id=slot, symbol=symbol, fill_date=str(day),
                    fill_price=str(price), quantity=str(quantity), side=side, trade_id=trade_id,
                    origin=origin, charges=str(charges), notes=notes)

    def set_favourite(self, change):
        symbol, selected = change["symbol"], change["selected"]
        with self.write_lock:
            state = self.load()
            if type(selected) is not bool or symbol not in self.history(state):
                raise ValueError("Choose an ETF from the universe.")
            favourites = set(state.get("favourites", self.series))
            if selected:
                favourites.add(symbol)
            else:
                favourites.discard(symbol)
            state["favourites"] = sorted(favourites)
            self.save(state)

    @staticmethod
    def report(history, day, slots, include_signals=True):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "lots.csv"
            with path.open("w", newline="") as file:
                writer = csv.DictWriter(file, fieldnames=reference.LEDGER)
                writer.writeheader()
                writer.writerows(slots.values())
            return reference.report(day, history, path, include_signals=include_signals)

    def lag_review(self, values=None):
        if values is None:
            state = self.load()
            active = lag_policy.qualified_only(state.get("active_lag_pairs", self.default_pairs))
            draft = state.get("lag_review_draft")
            return {"draft": draft if draft and draft.get("rolling_review") and draft.get("minimum_precision") == 95 else None, "active_review": state.get("lag_review_active"),
                    "active_etfs": len(active), "active_pairs": sum(map(len, active.values()))}

        with self.write_lock:
            state = self.load()
            if values.get("action") == "activate":
                draft = state.get("lag_review_draft")
                if (not draft or not draft.get("rolling_review") or draft.get("minimum_precision") != 95
                        or values.get("draft_id") != draft["id"]):
                    raise ValueError("Generate a new review before activating.")
                state["active_lag_pairs"] = draft["pairs"]
                state["lag_review_active"] = {"year": draft["year"], "cutoff": draft["cutoff"],
                                              "activated_at": now_ist().isoformat()}
                state.pop("lag_review_draft")
            elif values.get("action") == "generate":
                active = lag_policy.qualified_only(state.get("active_lag_pairs", self.default_pairs))
                history = self.history(state)
                symbols = sorted(history.keys() | active.keys())
                draft = lag_policy.statistics(history, symbols, today(), active)
                draft["rolling_review"] = True
                draft["id"] = now_ist().isoformat()
                draft["minimum_precision"] = 95
                state["lag_review_draft"] = draft
            else:
                raise ValueError("Choose Generate preview or Activate.")
            self.save(state)
        return self.lag_review()

    def timing_estimate(self, symbol, anchor, bars):
        historical = self.target_timing.get(symbol)
        if historical is None:
            # Use hypothetical entries at each historical open when there is no BUY study.
            days = sorted(bars)
            if len(days) < 2:
                return {"reason": "Too few trading sessions"}
            durations = []
            for index, entry in enumerate(days[:-1]):
                target = bars[entry]["OPEN"] * reference.TARGET_MULTIPLIER
                for day in days[index:]:
                    if max(bars[day]["OPEN"], bars[day]["HIGH"]) >= target:
                        durations.append((day - entry).days)
                        break
            if not durations:
                return {"reason": "No 6% hits in saved history"}
            durations.sort()
            hits = len(durations)
            historical = {"hits": hits, "entries": len(days) - 1,
                          "median_days": durations[(hits - 1) // 2],
                          "p75_days": durations[(3 * hits - 1) // 4],
                          "source": "historical_opens"}
        return {
            **historical, "anchor": str(anchor),
            "median_date": str(anchor + timedelta(days=historical["median_days"])),
            "p75_date": str(anchor + timedelta(days=historical["p75_days"])),
        }

    def buy_estimates(self, snapshot, calendar, history):
        session = date.fromisoformat(snapshot["session"]) + timedelta(days=1)
        while calendar.trading(session) is False:
            session += timedelta(days=1)
        if calendar.trading(session) is None:
            return None, {}
        estimates = {}
        for symbol in snapshot["next_session_buy_signals"]:
            close = Decimal(str(snapshot["signals"][symbol]["close"]))
            highest, anchor = max(
                [(close, session)] + [
                    (Decimal(lot["fill_price"]), date.fromisoformat(lot["fill_date"]))
                    for lot in snapshot["slots"].values() if lot["symbol"] == symbol
                ]
            )
            estimates[symbol] = {
                "indicative_target": str(highest * reference.TARGET_MULTIPLIER),
                "timing_estimate": self.timing_estimate(symbol, anchor, history.get(symbol, {})),
            }
        return str(session), estimates

    @staticmethod
    def portfolio_summary(fills, history, observed_day):
        purchases = defaultdict(list)
        open_lots = defaultdict(deque)
        unmatched = set()
        imported_keys = {(row["trade_id"], row["symbol"], row["fill_date"], row["side"])
                         for row in fills if row.get("origin") == "TRADEBOOK"}
        for row in sorted(fills, key=lambda fill: (fill["fill_date"], fill.get("execution_time", ""))):
            symbol = row["symbol"]
            key = (row["trade_id"], symbol, row["fill_date"], row["side"])
            if row.get("origin") != "TRADEBOOK" and key in imported_keys:
                continue
            if date.fromisoformat(row["fill_date"]) > observed_day:
                continue
            quantity = Decimal(row["quantity"])
            queue = open_lots[symbol]
            if row["side"] == "BUY":
                lot = {"date": row["fill_date"], "trade_id": row["trade_id"], "price": Decimal(row["fill_price"]),
                       "bought": quantity, "remaining": quantity}
                purchases[symbol].append(lot)
                queue.append(lot)
                continue
            while quantity and queue:
                lot = queue[0]
                sold = min(quantity, lot["remaining"])
                lot["remaining"] -= sold
                quantity -= sold
                if not lot["remaining"]:
                    queue.popleft()
            if quantity:
                unmatched.add(symbol)
        invested = market_value = Decimal(0)
        missing, stale, holdings, cards = [], [], [], []
        for symbol in sorted(open_lots):
            lots = purchases[symbol]
            units = sum((lot["remaining"] for lot in lots), Decimal(0))
            cost = sum((lot["remaining"] * lot["price"] for lot in lots), Decimal(0))
            bars = history.get(symbol, {})
            as_of = max((day for day in bars if day <= observed_day), default=None)
            close = bars[as_of]["CLOSE"] if as_of is not None else None
            value = units * close if close is not None and symbol not in unmatched else None
            gain = value - cost if value is not None else None
            card = {"symbol": symbol, "quantity": str(units), "invested": str(cost),
                    "average_cost": str(cost / units) if units else None,
                    "close": str(close) if close is not None else None,
                    "close_date": str(as_of) if as_of is not None else None,
                    "market_value": str(value) if value is not None else None,
                    "unrealized": str(gain) if gain is not None and units else None,
                    "unrealized_pct": str(gain / cost * 100) if gain is not None and cost else None,
                    "unmatched": symbol in unmatched, "purchases": []}
            for lot in reversed(lots):
                can_mark = close is not None and lot["remaining"] and symbol not in unmatched
                lot_gain = (close - lot["price"]) * lot["remaining"] if can_mark else None
                card["purchases"].append({
                    "date": lot["date"], "trade_id": lot["trade_id"], "price": str(lot["price"]),
                    "bought": str(lot["bought"]), "remaining": str(lot["remaining"]),
                    "unrealized": str(lot_gain) if lot_gain is not None else None,
                    "unrealized_pct": str((close / lot["price"] - 1) * 100) if can_mark else None,
                })
            cards.append(card)
            if not units or symbol in unmatched:
                continue
            holdings.append({key: value for key, value in card.items() if key != "purchases"})
            invested += cost
            if as_of is None:
                missing.append(symbol)
            else:
                if as_of < observed_day:
                    stale.append(symbol)
                market_value += value
        net = market_value - invested if not missing and not unmatched else None
        return {"invested": str(invested), "market_value": str(market_value),
                "unrealized": str(net) if net is not None else None,
                "unrealized_pct": str(net / invested * 100) if net is not None and invested else None,
                "session": str(observed_day), "holdings": holdings, "cards": cards, "missing": missing,
                "stale": stale, "unmatched": sorted(unmatched)}

    def snapshot(self, state=None, expected=None, history=None):
        state = self.load() if state is None else state
        history = self.history(state) if history is None else history
        available_day = max(map(max, history.values()))
        day = max(available_day, expected) if expected else available_day
        session_upload = state["uploads"].get(str(day))
        if session_upload is not None:
            for symbol, bars in history.items():
                if symbol not in session_upload:
                    bars.pop(day, None)
        slots = self.slots(state["fills"])
        eligible = {slot: lot for slot, lot in slots.items() if lot["fill_date"] <= str(day)}
        result = self.report(history, day, eligible, include_signals=False)
        for symbol in {lot["symbol"] for lot in slots.values() if lot["fill_date"] > str(day)}:
            group = [lot for lot in slots.values() if lot["symbol"] == symbol]
            highest = max(Decimal(lot["fill_price"]) for lot in group)
            result["positions"][symbol] = {
                "open_lots": len(group), "quantity": str(sum(Decimal(lot["quantity"]) for lot in group)),
                "highest_fill_price": str(highest),
                "sell_all_target": str(highest * reference.TARGET_MULTIPLIER),
                "session_high": None, "target_status": "AWAITING_BHAVCOPY",
            }
        lots_by_symbol = {}
        for lot in slots.values():
            lots_by_symbol.setdefault(lot["symbol"], []).append(lot)
        for symbol, position in result["positions"].items():
            highest_lot = max(lots_by_symbol[symbol],
                              key=lambda lot: (Decimal(lot["fill_price"]), lot["fill_date"]))
            anchor = date.fromisoformat(highest_lot["fill_date"])
            position["timing_estimate"] = self.timing_estimate(symbol, anchor, history.get(symbol, {}))
        active = lag_policy.qualified_only(state.get("active_lag_pairs", self.default_pairs))
        for symbol, bars in history.items():
            signal = lag_policy.signal(bars, day, active.get(symbol, ()))
            signal["history_sessions"] = sum(observed <= day for observed in bars)
            result["signals"][symbol] = signal
        free = sorted(set(range(1, 26)) - slots.keys())
        ranked = sorted(symbol for symbol, signal in result["signals"].items() if signal["signal"] == "BUY")
        result["next_session_buy_signals"] = ranked
        tradebook_fills = [
            {"fill_date": trade["trade_date"], "symbol": trade["symbol"], "side": trade["trade_type"],
             "slot_id": None, "quantity": trade["quantity"], "fill_price": trade["price"],
             "trade_id": trade["trade_id"], "order_id": trade["order_id"], "origin": "TRADEBOOK",
             "execution_time": trade.get("order_execution_time", "")}
            for trade in self.tradebook_result(state)["trades"]
        ]
        fill_history = sorted(
            [*tradebook_fills, *reversed(state["fills"])], key=lambda fill: fill["fill_date"], reverse=True
        )
        result["fill_history"] = []
        total_bought = Decimal(0)
        for fill in fill_history:
            value = Decimal(fill["quantity"]) * Decimal(fill["fill_price"])
            result["fill_history"].append({**fill, "trade_value": str(value)})
            if fill["origin"] == "TRADEBOOK" and fill["side"] == "BUY":
                total_bought += value
        result["tradebook_buy_value"] = str(total_bought)
        result["portfolio_summary"] = self.portfolio_summary([*state["fills"], *reversed(tradebook_fills)], history, available_day)
        result["nav"] = self.nav_snapshot(state, history)
        result["nav_sync"] = state.get("nav_sync")
        result.update(available_session=str(available_day), awaiting_session=day > available_day, free_slots=free, candidate_slot_assignments=dict(zip(ranked, free)),
                      buy_signals_over_capacity=ranked[len(free):], slots=slots,
                      favourites=sorted(state.get("favourites", self.series)),
                      etf_names={symbol: self.etfs.get(symbol, symbol) for symbol in history},
                      fills=state["fills"], uploads=sorted(state["uploads"], reverse=True),
                      missing_symbols=[symbol for symbol, bars in history.items() if day not in bars])
        return result

    def demo(self):
        day = date(2026, 1, 2)
        symbol = "DEMO"
        history = {symbol: {day: {"CLOSE": Decimal("12.70"), "HIGH": Decimal("12.80")}}}
        slots = {
            slot: dict(slot_id=slot, symbol=symbol, fill_date="2026-01-01", fill_price=str(price), quantity="1")
            for slot, price in enumerate((10, 12, 9, 8), start=1)
        }
        return {"lots": list(slots.values()), **self.report(history, day, slots)["positions"][symbol]}


class Handler(BaseHTTPRequestHandler):
    dashboard = None
    calendar = None
    static = {"/exit-strategy": ("exit-strategy.html", "text/html"),"/tradebook.js": ("tradebook.js", "text/javascript"),"/ledger": ("ledger.html", "text/html"), "/ledger.js": ("ledger.js", "text/javascript"),"/": ("index.html", "text/html"), "/universe": ("universe.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
              "/styles.css": ("styles.css", "text/css"), "/history-backfill": ("history-backfill.html", "text/html"),
              "/history-backfill.js": ("history-backfill.js", "text/javascript"), "/table-tools.js": ("table-tools.js", "text/javascript"),
              "/lag-review": ("lag-review.html", "text/html"), "/lag-review.js": ("lag-review.js", "text/javascript")}

    def send_content(self, status, content, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def send_json(self, status, value):
        self.send_content(status, json.dumps(value).encode(), "application/json")

    def snapshot(self):
        state = self.dashboard.load()
        expected = self.calendar.latest_due(now_ist())
        history = self.dashboard.history(state)
        result = self.dashboard.snapshot(state, expected, history)
        last = state.get("last_import")
        if last:
            observed = state["uploads"].get(last["session"], {})
            last = {**last, "missing": sorted(set(result["favourites"]) - observed.keys())}
        session, estimates = self.dashboard.buy_estimates(result, self.calendar, history)
        ranked = sorted(result["next_session_buy_signals"], key=lambda symbol: (
            {"S+": 0, "S": 1, "A": 2}.get(result["signals"][symbol].get("buy_grade"), 3),
            result["signals"][symbol]["rsi14"] if result["signals"][symbol]["rsi14"] is not None else float("inf"),
            (estimates.get(symbol, {}).get("timing_estimate") or {}).get("median_date", "9999-12-31"),
            symbol,
        ))
        free = result["free_slots"]
        return {**result, "last_import": last, "next_buy_session": session, "buy_estimates": estimates,
                "next_session_buy_signals": ranked, "candidate_slot_assignments": dict(zip(ranked, free)),
                "buy_signals_over_capacity": ranked[len(free):]}

    def local_host(self):
        if self.headers.get("Host") in {f"127.0.0.1:{self.server.server_port}",
                                        f"localhost:{self.server.server_port}"}:
            return True
        self.send_error(403)
        return False

    def do_GET(self):
        if not self.local_host():
            return
        if self.path in self.static:
            file, content_type = self.static[self.path]
            self.send_content(200, (ROOT / "dist" / file).read_bytes(), content_type)
        elif self.path == "/api/dashboard":
            self.send_json(200, self.snapshot())
        elif self.path == "/api/history-backfill":
            self.send_json(200, self.dashboard.backfill_tracker())
        elif self.path == "/api/lag-review":
            self.send_json(200, self.dashboard.lag_review())
        elif self.path == "/api/tradebook":
            self.send_json(200, self.dashboard.tradebook_result(self.dashboard.load()))
        elif self.path == "/api/demo":
            self.send_json(200, self.dashboard.demo())
        else:
            self.send_error(404)

    def do_POST(self):
        if not self.local_host():
            return
        actions = {"/api/nav-sync": self.dashboard.sync_nav, "/api/tradebook": self.dashboard.import_tradebook, "/api/bhavcopy": self.dashboard.upload, "/api/ledger": self.dashboard.change_ledger, "/api/fills": self.dashboard.add_fill,
                   "/api/history-backfill": self.dashboard.import_backfill, "/api/favourites": self.dashboard.set_favourite, "/api/lag-review": self.dashboard.lag_review}
        if self.path not in actions:
            self.send_error(404)
            return
        try:
            if self.headers.get_content_type() != "application/json":
                raise ValueError("Expected a JSON request.")
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= MAX_REQUEST:
                raise ValueError("Request must be between 1 byte and 64 MB.")
            value = json.loads(self.rfile.read(length))
            result = actions[self.path](value)
            self.send_json(200, result if self.path in {"/api/lag-review", "/api/history-backfill", "/api/tradebook", "/api/nav-sync"} else self.snapshot())
        except (ValueError, TypeError, KeyError, InvalidOperation, BadZipFile, csv.Error) as error:
            self.send_json(400, {"error": str(error)})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--state-dir", type=Path, default=STATE)
    args = parser.parse_args()
    Handler.dashboard = Dashboard(args.state_dir)
    Handler.dashboard.initialize_nav_comparisons()
    try:
        calendar = Calendar(args.state_dir / "nse-cm-calendar.json")
    except (OSError, TypeError, ValueError):
        logging.error("Invalid local NSE calendar. Using the bundled 2026 calendar.")
        calendar = Calendar()
    Handler.calendar = calendar
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"Local URL: http://127.0.0.1:{server.server_port}", flush=True)
        stopped = Event()
        Thread(target=Handler.dashboard.daily_nav_sync, args=(stopped,), daemon=True).start()
        try:
            server.serve_forever()
        finally:
            stopped.set()
