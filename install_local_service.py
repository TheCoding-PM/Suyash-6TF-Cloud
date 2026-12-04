"""Install or reload the dashboard as a macOS user LaunchAgent."""
import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LABEL = "local.suyash.6tf-dashboard"
SUPPORT = Path.home() / "Library" / "Application Support" / "Suyash 6TF Dashboard"
RUNTIME = SUPPORT / "runtime"
DATA = SUPPORT / "data"


def install():
    if sys.platform != "darwin":
        raise SystemExit("This installer requires macOS.")
    domain = f"gui/{os.getuid()}"
    agent = Path.home() / "Library" / "LaunchAgents" / (LABEL + ".plist")
    agent.parent.mkdir(parents=True, exist_ok=True)
    SUPPORT.mkdir(parents=True, exist_ok=True, mode=0o700)
    DATA.mkdir(exist_ok=True, mode=0o700)
    if subprocess.run(["launchctl", "print", f"{domain}/{LABEL}"],
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
        subprocess.run(["launchctl", "bootout", f"{domain}/{LABEL}"], check=True)
    for filename in ("state.json", "nse-cm-calendar.json"):
        old = ROOT / ".dashboard-data" / filename
        new = DATA / filename
        if old.is_file() and not new.exists():
            shutil.copyfile(old, new)
            new.chmod(0o600)
    files = ("dashboard.py", "suyash_6tf_daily.py", "market_calendar.py",
             "lag_policy.py", "history_backfill.py", "tradebook.py", "nav_feed.py", "history-ranking.json",
             "dist/history-backfill.html", "dist/history-backfill.js", "lag_history.csv", "target-timing.json", "Suyash_6TF_Multiple_Lag_Sets.csv",
             "dist/exit-strategy.html", "dist/lag-review.html", "dist/lag-review.js", "dist/ledger.html", "dist/ledger.js",
             "nse-cm-calendar.json", "nse-etf-securities.csv", "dist/index.html", "dist/universe.html",
             "dist/app.js", "dist/tradebook.js", "dist/styles.css", "dist/table-tools.js",
             "Suyash_6TF_Complete_Analysis/05_Daily_Indicator_Data.csv")
    for filename in files:
        target = RUNTIME / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / filename, target)
    agent.write_bytes(plistlib.dumps({
        "Label": LABEL,
        "ProgramArguments": [sys.executable, "-B", str(RUNTIME / "dashboard.py"), "--state-dir", str(DATA)],
        "WorkingDirectory": str(RUNTIME),
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 10,
        "StandardOutPath": str(DATA / "service.log"),
        "StandardErrorPath": str(DATA / "service-error.log"),
    }))
    subprocess.run(["launchctl", "bootstrap", domain, str(agent)], check=True)
    print(f"Installed {LABEL}. Preview: http://127.0.0.1:8765/")


if __name__ == "__main__":
    install()
