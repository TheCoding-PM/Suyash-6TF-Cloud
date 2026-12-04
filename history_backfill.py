"""Rank and import daily ETF history without modifying daily Bhavcopy imports."""
import csv
import io
import re
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile

import suyash_6tf_daily as reference

COLUMNS = ("OPEN", "HIGH", "LOW", "CLOSE")
ALIASES = {f"{name} PRICE": name for name in COLUMNS} | {"TOTAL TRADED QUANTITY": "VOLUME", "TURNOVER ₹": "VALUE", "PREV CLOSE": "PREV. CLOSE"}
EXCHANGE_SYMBOL = re.compile(r"^\d{2}-\d{2}-\d{4}-TO-\d{2}-\d{2}-\d{4}-(.+)-ALL-N$", re.I)
QUOTE_SYMBOL = re.compile(r"^QUOTE-EQUITY-(.+?)-EQ-\d{2}-\d{2}-\d{4}", re.I)


def normalize_history(name, content):
    reader = csv.DictReader(io.StringIO(content.lstrip("\ufeff")))
    if not reader.fieldnames:
        raise ValueError(f"{name}: empty CSV")
    reader.fieldnames = [ALIASES.get(col.strip().upper(), col.strip().upper()) for col in reader.fieldnames]
    if not {"DATE", *COLUMNS}.issubset(reader.fieldnames) or len(set(reader.fieldnames)) != len(reader.fieldnames):
        raise ValueError(f"{name}: expected date and OHLC columns")
    stem = re.sub(r"\s*\(\d+\)$", "", Path(name).stem)
    match = EXCHANGE_SYMBOL.fullmatch(stem) or QUOTE_SYMBOL.match(stem)
    expected = match.group(1).upper() if match else None
    result = {}
    for row in reader:
        symbol = (row.get("SYMBOL") or expected or "").strip().upper()
        if not symbol or (expected and symbol != expected):
            raise ValueError(f"{name}: symbol is missing or disagrees with the filename")
        if (row.get("SERIES") or "EQ").strip().upper() != "EQ":
            continue
        value = row["DATE"].strip()
        try:
            session = date.fromisoformat(value)
        except ValueError:
            session = datetime.strptime(value, "%d-%b-%Y").date()
        bar = {key: row[key].replace(",", "").strip() for key in COLUMNS}
        bar.update(SERIES="EQ")
        values = reference.prices(bar, {key: key for key in COLUMNS})
        extra = {key: row[key].replace(",", "").strip() for key in ("VOLUME", "VALUE", "PREV. CLOSE")
                 if row.get(key) and row[key].strip()}
        result.setdefault(symbol, []).append((session, {key: str(price) for key, price in values.items()}
                                              | extra | {"SERIES": "EQ", "SOURCE_FILE": Path(name).name, "SOURCE_FIELDS": row}))
    if not result:
        raise ValueError(f"{name}: no ETF price rows")
    return result


def rank_etfs(master, archives):
    with master.open(encoding="utf-8-sig") as stream:
        instruments = {r["Symbol"].strip(): r for r in csv.DictReader(stream)}
    by_session = {}
    for path in archives:
        with ZipFile(path) as archive:
            files = [n for n in archive.namelist() if n.lower().endswith(".csv")]
            if len(files) != 1:
                raise ValueError("Expected one Bhavcopy CSV")
            with archive.open(files[0]) as stream:
                data = list(csv.DictReader(io.TextIOWrapper(stream, encoding="utf-8-sig")))
        dates = {r["TradDt"] for r in data}
        if len(dates) != 1:
            raise ValueError("Expected one NSE session per Bhavcopy")
        session = dates.pop()
        by_session[session] = {r["TckrSymb"]: Decimal(r["TtlTrfVal"] or "0")
                               for r in data if r["TckrSymb"] in instruments and r["SctySrs"] == "EQ"}
    totals = defaultdict(Decimal)
    for rows in by_session.values():
        for symbol, turnover in rows.items():
            totals[symbol] += turnover
    ordered = sorted((symbol for symbol in totals if totals[symbol] > 0), key=lambda s: (-totals[s], s))[:100]
    return {"ranking_sessions": sorted(by_session), "ranking": [
        {"rank": i, "symbol": symbol, "isin": instruments[symbol]["ISINNumber"].strip(),
         "turnover": str(totals[symbol] / len(by_session))}
        for i, symbol in enumerate(ordered, 1)
    ]}
