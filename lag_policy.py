"""ETF-specific Suyash-6TF paper signals and manual lag review."""
import csv
from calendar import monthrange
import itertools
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction

PAIRS = tuple(itertools.product(range(1, 11), repeat=2))
GRADES = ((100, "S+"), (98, "S"), (95, "A"))
GRADE_ORDER = {name: i for i, (_, name) in enumerate(GRADES)}


def grade(hits, false):
    if not hits:
        return None
    return next((name for floor, name in GRADES if hits * 100 >= floor * (hits + false)), None)


def qualified_only(settings):
    filtered = {symbol: [pair for pair in pairs if grade(pair[2], pair[3])]
                for symbol, pairs in settings.items()}
    return {symbol: pairs for symbol, pairs in filtered.items() if pairs}


def load_bundle(path):
    result = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            a, b = int(row["SMA_Lag"]), int(row["RSI_Lag"])
            hits, false = int(row["Successful_BUYs"]), int(row["False_BUYs"])
            if (a, b) not in PAIRS or not grade(hits, false) or false < 0:
                raise ValueError(f"Invalid qualified pair for {row['ETF']}")
            result.setdefault(row["ETF"], []).append([a, b, hits, false])
    return result


def indicators(closes):
    sma, rsi = [None] * len(closes), [None] * len(closes)
    rolling = Decimal(0)
    gain = loss = 0.0
    for i, close in enumerate(closes):
        rolling += close
        if i >= 50:
            rolling -= closes[i - 50]
        if i >= 49:
            sma[i] = rolling / 50
        if i:
            delta = float(close) - float(closes[i - 1])
            up, down = max(delta, 0.0), max(-delta, 0.0)
            if i <= 14:
                gain, loss = gain + up, loss + down
                if i == 14:
                    gain, loss = gain / 14, loss / 14
            else:
                gain, loss = (13 * gain + up) / 14, (13 * loss + down) / 14
            if i >= 14:
                rsi[i] = 100 - 100 / (1 + gain / loss) if loss else (100 if gain else 50)
    return sma, rsi


def vote(closes, sma, rsi, i, a, b):
    if i < max(a, b) or any(x is None for x in (sma[i], rsi[i], sma[i-a], rsi[i-b])):
        return None
    return closes[i] > sma[i] > sma[i-a] and rsi[i-b] < rsi[i] <= 70


def signal(bars, day, pairs):
    if day not in bars:
        return {"signal": "UNAVAILABLE", "reason": "No closing price for this session"}
    closes = [bars[d]["CLOSE"] for d in sorted(bars) if d <= day]
    sma, rsi = indicators(closes)
    i = len(closes) - 1
    triggers, unavailable = [], False
    for a, b, hits, false in pairs:
        decision = vote(closes, sma, rsi, i, a, b)
        unavailable |= decision is None
        if decision:
            triggers.append({"sma_lag": a, "rsi_lag": b, "grade": grade(hits, false)})
    triggers.sort(key=lambda item: GRADE_ORDER[item["grade"]])
    status = ("BUY" if triggers else "NO_QUALIFIED_PAIR" if not pairs else
              "UNAVAILABLE" if unavailable else "HOLD")
    return {"signal": status, "close": float(closes[-1]),
            "sma50": float(sma[-1]) if sma[-1] is not None else None, "rsi14": rsi[-1],
            "qualified_pairs": len(pairs), "trigger_pairs": triggers,
            "buy_grade": triggers[0]["grade"] if triggers else None,
            "reason": "Waiting for indicator history" if unavailable else
                      "No qualifying historical pair" if not pairs else "No qualified pair triggered"}


def months_before(day, months):
    year, month = divmod(day.year * 12 + day.month - 1 - months, 12)
    return date(year, month + 1, min(day.day, monthrange(year, month + 1)[1]))


def statistics(history, symbols, as_of, active):
    year_end = as_of
    stop = months_before(as_of, 3)
    first = months_before(as_of, 9)
    warmup = months_before(as_of, 12)
    candidates, summary = {}, []
    cutoffs = []
    for symbol in symbols:
        bars = history.get(symbol, {})
        days = sorted(day for day in bars if warmup <= day <= year_end)
        if days:
            cutoffs.append(days[-1])
        closes = [bars[day]["CLOSE"] for day in days]
        sma, rsi = indicators(closes)
        peaks = [max(bars[day]["OPEN"], bars[day]["HIGH"]) for day in days]
        maximum = Decimal(0)
        for i in range(len(peaks) - 1, -1, -1):
            maximum = max(maximum, peaks[i])
            peaks[i] = maximum
        entries = [(i - 1, peaks[i] >= bars[day]["OPEN"] * Decimal("1.06"))
                   for i, day in enumerate(days)
                   if first <= day < stop and i >= 60 and sma[i-11] is not None]
        qualified = []
        for a, b in PAIRS:
            hits = false = 0
            for i, hit in entries:
                if vote(closes, sma, rsi, i, a, b):
                    hits += hit
                    false += not hit
            if grade(hits, false):
                qualified.append([a, b, hits, false])
        qualified.sort(key=lambda p: (-Fraction(p[2], p[2] + p[3]), -p[2], p[0], p[1]))
        if not entries and symbol in active:
            candidates[symbol] = active[symbol]
        elif qualified:
            candidates[symbol] = qualified
        row = {"symbol": symbol, "entries": len(entries), "old": len(active.get(symbol, ())),
               "new": len(candidates.get(symbol, ())), "cutoff": str(days[-1]) if days else None}
        for label, pairs in (("baseline", [(3, 10)]),
                             ("active", [p[:2] for p in active.get(symbol, ())]),
                             ("candidate", [p[:2] for p in candidates.get(symbol, ())])):
            hits = false = 0
            for i, hit in entries:
                if any(vote(closes, sma, rsi, i, a, b) for a, b in pairs):
                    hits += hit
                    false += not hit
            row[f"{label}_hits"], row[f"{label}_false"] = hits, false
        summary.append(row)
    if not any(row["entries"] for row in summary):
        raise ValueError("No ETF has enough indicator history for that review year.")
    return {"year": as_of.year, "as_of": str(as_of), "warmup_start": str(warmup), "entry_start": str(first), "entry_stop": str(stop),
            "cutoff": str(max(cutoffs)), "summary": summary, "pairs": candidates}
