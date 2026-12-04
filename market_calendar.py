"""NSE trading calendar for manual Bhavcopy sessions."""
import json
from datetime import datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
IST = ZoneInfo("Asia/Kolkata")
DAY = timedelta(days=1)

def now_ist():
    return datetime.now(IST)


def schedule_start(day):
    return datetime.combine(day, time(18), IST)


class Calendar:
    def __init__(self, override=None):
        self.years = json.loads((ROOT / "nse-cm-calendar.json").read_text())
        if override and override.exists():
            self.years.update(json.loads(override.read_text()))

    def trading(self, day):
        year = self.years.get(str(day.year))
        if year is None:
            return None
        iso = day.isoformat()
        return iso in year["open"] or (day.weekday() < 5 and iso not in year["closed"])

    def latest_due(self, now):
        day = now.date() if now >= schedule_start(now.date()) else now.date() - DAY
        while self.trading(day) is False:
            day -= DAY
        return day if self.trading(day) else None
