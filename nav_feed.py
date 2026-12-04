"""Download and match MFAPI's published end-of-day NAVs."""
from collections import defaultdict
from datetime import datetime
from decimal import Decimal, InvalidOperation
import json
from urllib.error import URLError
from urllib.request import Request, urlopen

URL = "https://api.mfapi.in/mf/latest"


def fetch():
    try:
        request = Request(URL, headers={"Accept": "application/json", "User-Agent": "Suyash-6TF NAV sync"})
        with urlopen(request, timeout=25) as response:
            return json.load(response)
    except (URLError, TimeoutError, ValueError, OSError) as error:
        raise ValueError("Could not download MFAPI NAVs. Saved values are still available.") from error


def match_latest(rows, isins, today):
    if not isinstance(rows, list):
        raise ValueError("MFAPI returned an unexpected NAV format.")
    result = defaultdict(dict)
    for row in rows:
        if not isinstance(row, dict):
            continue
        matches = set()
        for key in ("isinGrowth", "isinDivReinvestment"):
            isin = row.get(key)
            if isinstance(isin, str) and isin.strip().upper() in isins:
                matches.add(isin.strip().upper())
        if not matches:
            continue
        try:
            day = datetime.strptime(row["date"], "%d-%m-%Y").date()
            nav = Decimal(str(row["nav"]))
            if day > today or not nav.is_finite() or nav <= 0:
                continue
            code = int(row["schemeCode"])
        except (ValueError, TypeError, KeyError, InvalidOperation):
            continue
        for isin in matches:
            result[isin].setdefault(day, {})[code] = nav
    latest, conflicts = {}, []
    for isin, series in result.items():
        day = max(series)
        schemes = series[day]
        if len(set(schemes.values())) != 1:
            conflicts.append(isin)
            continue
        code = min(schemes)
        latest[isin] = {"date": day.isoformat(), "nav": str(schemes[code]), "scheme_code": code}
    if not latest:
        raise ValueError("MFAPI did not return any unambiguous NAVs for the ETF universe.")
    return latest, conflicts
