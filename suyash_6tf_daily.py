"""Read-only Suyash-6TF daily report (Python 3.9+, standard library only).

Use --history with the original analysis ZIP, its daily-indicator CSV, or
the merged history CSV previously produced by this script. Supply each final
NSE Bhavcopy you missed in --bhavcopy to keep indicator history continuous.
The optional ledger lists one row per currently open lot. Update the ledger
only from actual broker fills, including partially sold lots.
"""
import argparse
import csv
import io
import json
import math
import statistics
import zipfile
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

PRICE = ("OPEN", "HIGH", "LOW", "CLOSE")
UDIFF = dict(zip(PRICE, ("OpnPric", "HghPric", "LwPric", "ClsPric")))
HISTORY = ("ETF_Name", "DATE", "SERIES", *PRICE)
LEDGER = ("slot_id", "symbol", "fill_date", "fill_price", "quantity")
TARGET_MULTIPLIER = Decimal("1.06")


def table(path, member=None):
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            candidates = [
                name for name in archive.namelist()
                if name.lower().endswith(".csv")
                and (member is None or Path(name).name == member)
            ]
            if len(candidates) != 1:
                raise ValueError(f"{path}: expected one matching CSV")
            with archive.open(candidates[0]) as stream:
                yield from io.TextIOWrapper(stream, encoding="utf-8-sig", newline="")
    else:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            yield from stream


def rows(path, required, member=None):
    reader = csv.DictReader(table(path, member))
    missing = set(required) - set(reader.fieldnames or [])
    if missing:
        raise ValueError(f"{path}: missing columns {', '.join(sorted(missing))}")
    yield from reader


def prices(row, mapping):
    result = {name: Decimal(row[field]) for name, field in mapping.items()}
    o, h, low, c = (result[name] for name in PRICE)
    if (any(not math.isfinite(float(value)) or value <= 0 for value in result.values())
            or low > min(o, c) or h < max(o, c)):
        raise ValueError(f"Invalid OHLC: {result}")
    return result


def load_history(path):
    history = defaultdict(dict)
    for row in rows(path, HISTORY, "05_Daily_Indicator_Data.csv"):
        symbol = row["ETF_Name"].strip().upper()
        day = date.fromisoformat(row["DATE"])
        series = row["SERIES"].strip().upper()
        if not symbol or not series or day in history[symbol]:
            raise ValueError(f"Invalid or duplicate history row: {symbol} {day}")
        history[symbol][day] = {"SERIES": series, **prices(row, dict(zip(PRICE, PRICE)))}
    if not history:
        raise ValueError("Price history is empty")
    return history


def add_bhavcopy(path, history, series):
    day = None
    observed = set()
    required = ("TradDt", "TckrSymb", "SctySrs", *UDIFF.values())
    for row in rows(path, required):
        trade_day = date.fromisoformat(row["TradDt"])
        if day is not None and trade_day != day:
            raise ValueError(f"{path}: expected a single trading date")
        day = trade_day
        symbol = row["TckrSymb"].strip().upper()
        if symbol not in series or row["SctySrs"].strip().upper() != series[symbol]:
            continue
        if symbol in observed:
            raise ValueError(f"{path}: duplicate row for {symbol}")
        observed.add(symbol)
        bar = {"SERIES": series[symbol], **prices(row, UDIFF)}
        if day in history[symbol] and history[symbol][day] != bar:
            raise ValueError(f"{path}: conflicts with saved OHLC for {symbol} {day}")
        history[symbol][day] = bar
    if day is None or not observed:
        raise ValueError(f"{path}: no watchlist candles found")
    if day > datetime.now(ZoneInfo("Asia/Kolkata")).date():
        raise ValueError(f"{path}: trading date is in the future")
    return day, observed


def signal(closes):
    if len(closes) < 53:
        return {"signal": "UNAVAILABLE", "reason": "Insufficient indicator history"}
    exact_closes = [Decimal(str(close)) for close in closes[-53:]]
    sma = sum(exact_closes[-50:]) / 50
    sma_lag = sum(exact_closes[:50]) / 50
    changes = [right - left for left, right in zip(closes, closes[1:])]
    gains = [max(change, 0) for change in changes]
    losses = [max(-change, 0) for change in changes]
    gain = statistics.mean(gains[:14])
    loss = statistics.mean(losses[:14])
    rsi = []
    for index in range(13, len(changes)):
        if index > 13:
            gain = (13 * gain + gains[index]) / 14
            loss = (13 * loss + losses[index]) / 14
        rsi.append(100 - 100 / (1 + gain / loss) if loss else (100 if gain else 50))
    checks = {
        "close_above_sma50": exact_closes[-1] > sma,
        "sma50_rising_vs_3_sessions_ago": sma > sma_lag,
        "rsi14_rising_vs_10_sessions_ago": rsi[-1] > rsi[-11],
        "rsi14_at_most_70": rsi[-1] <= 70,
    }
    return {"signal": "BUY" if all(checks.values()) else "HOLD",
            "close": closes[-1], "sma50": round(float(sma), 6), "sma50_lag": round(float(sma_lag), 6),
            "rsi14": round(rsi[-1], 6), "rsi14_lag": round(rsi[-11], 6), "rules": checks}


def positions(path, history, day):
    lots = defaultdict(list)
    filled_slots = set()
    for row in rows(path, LEDGER):
        slot = int(row["slot_id"])
        symbol = row["symbol"].strip().upper()
        fill_date = date.fromisoformat(row["fill_date"])
        price = Decimal(row["fill_price"])
        quantity = Decimal(row["quantity"])
        if (not 1 <= slot <= 25 or slot in filled_slots or symbol not in history
                or fill_date > day or not price.is_finite() or price <= 0
                or not quantity.is_finite() or quantity <= 0):
            raise ValueError(f"Invalid open-lot row: {row}")
        filled_slots.add(slot)
        lots[symbol].append((fill_date, price, quantity))
    return lots, sorted(set(range(1, 26)) - filled_slots)


def report(day, history, ledger, include_signals=True):
    result = {"session": str(day), "signals": {}, "positions": {},
              "free_slots": None, "ledger": "Not supplied" if ledger is None else "Supplied"}
    ranked = []
    for symbol, observations in (sorted(history.items()) if include_signals else []):
        if day not in observations:
            result["signals"][symbol] = {"signal": "UNAVAILABLE", "reason": "No bar for report date"}
            continue
        closes = [float(observations[d]["CLOSE"]) for d in sorted(observations) if d <= day]
        result["signals"][symbol] = signal(closes)
        if result["signals"][symbol]["signal"] == "BUY":
            ranked.append(symbol)
    result["next_session_buy_signals"] = ranked
    if ledger is None:
        return result
    lots, free = positions(ledger, history, day)
    result["free_slots"] = free
    result["candidate_slot_assignments"] = dict(zip(ranked, free))
    result["buy_signals_over_capacity"] = ranked[len(free):]
    for symbol, group in sorted(lots.items()):
        highest = max(lot[1] for lot in group)
        target = highest * TARGET_MULTIPLIER
        latest_fill = max(lot[0] for lot in group)
        bar = history[symbol].get(day)
        if bar is None:
            status = "NO_BAR"
        elif latest_fill == day:
            status = "CHECK_INTRADAY_ORDER" if bar["HIGH"] >= target else "BELOW_TARGET"
        else:
            status = "TOUCHED" if bar["HIGH"] >= target else "BELOW_TARGET"
        result["positions"][symbol] = {
            "open_lots": len(group), "quantity": str(sum(lot[2] for lot in group)),
            "highest_fill_price": str(highest), "sell_all_target": str(target),
            "session_high": str(bar["HIGH"]) if bar else None, "target_status": status,
        }
    return result


def save_history(path, history):
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=HISTORY)
        writer.writeheader()
        for symbol, observations in (sorted(history.items()) if include_signals else []):
            for day, bar in sorted(observations.items()):
                writer.writerow({"ETF_Name": symbol, "DATE": day, **bar})
    temporary.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", type=Path, required=True)
    parser.add_argument("--bhavcopy", type=Path, nargs="+", required=True)
    parser.add_argument("--lots", type=Path, help="CSV of positions open after the report session")
    parser.add_argument("--save-history", type=Path, help="Write merged history for the next run")
    args = parser.parse_args()
    try:
        history = load_history(args.history)
        series = {symbol: observations[max(observations)]["SERIES"]
                  for symbol, observations in history.items()}
        updates = [add_bhavcopy(path, history, series) for path in args.bhavcopy]
        day = max(session for session, _ in updates)
        result = report(day, history, args.lots)
        result["missing_watchlist_rows"] = {
            str(session): sorted(set(history) - observed)
            for session, observed in sorted(updates, key=lambda update: update[0])
            if set(history) - observed
        }
        if args.save_history:
            if args.save_history.suffix.lower() != ".csv":
                raise ValueError("--save-history must be a .csv path")
            save_history(args.save_history, history)
        print(json.dumps(result, indent=2))
    except (OSError, ValueError, ArithmeticError, zipfile.BadZipFile) as error:
        parser.exit(2, f"Daily report failed: {error}\n")


if __name__ == "__main__":
    main()
