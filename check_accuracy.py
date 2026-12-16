# NEMT Ride Risk AI - HOW ACCURATE WAS IT?
# Compares every prediction in predictions_log.csv with what actually
# happened (from the RouteGenie exports you download later).
#
#   python3 check_accuracy.py            -> print the report
#   python3 check_accuracy.py --notify   -> also iMessage the summary

import argparse, glob, os, subprocess
from datetime import date
import pandas as pd

HOME = os.path.expanduser("~")
HERE = os.path.dirname(os.path.abspath(__file__))
HISTORY_FOLDER = os.path.join(HERE, "sample_data")
DOWNLOADS = os.environ.get("RIDE_RISK_DOWNLOADS", os.path.join(HOME, "Downloads"))
NOTIFY_TO = os.environ.get("RIDE_RISK_NOTIFY_TO", "")

ap = argparse.ArgumentParser()
ap.add_argument("--history", default=HISTORY_FOLDER)
ap.add_argument("--downloads", default=DOWNLOADS)
ap.add_argument("--out", default=HERE)
ap.add_argument("--notify", action="store_true")
args = ap.parse_args()

LOG = os.path.join(args.out, "predictions_log.csv")
if not os.path.exists(LOG):
    raise SystemExit("No predictions logged yet - run tomorrow_calls.py first.")
log = pd.read_csv(LOG, dtype={"order_id": str})
log = log[pd.to_datetime(log["trip_date"]) < pd.Timestamp(date.today())]

# ---------- what actually happened to each order ----------
files = glob.glob(os.path.join(args.history, "*.xlsx")) + \
        sorted(glob.glob(os.path.join(args.downloads, "report*.xlsx")), key=os.path.getmtime)
frames = []
for f in files:
    try:
        d = pd.read_excel(f, usecols=["Order ID", "Status"])
        frames.append(d)
    except Exception:
        pass
outcome = (pd.concat(frames).drop_duplicates("Order ID", keep="last")
           .assign(order_id=lambda d: d["Order ID"].astype(str))
           .set_index("order_id")["Status"])

log["status"] = log["order_id"].map(outcome)
done = log[log["status"].isin(["Completed", "Canceled", "No show"])].copy()
waiting = len(log) - len(done)
if done.empty:
    raise SystemExit(f"No outcomes yet ({waiting} past predictions still waiting). "
                     "Download a RouteGenie export that covers those days, then re-run.")
done["lost"] = done["status"] != "Completed"

# ---------- the report ----------
flag, noflag = done[done["flagged"]], done[~done["flagged"]]
caught = flag["lost"].sum() / max(done["lost"].sum(), 1)
lines = [
    f"NEMT Ride Risk AI - accuracy check ({date.today():%b %d})",
    f"Trips with known outcome: {len(done)}  ({done['trip_date'].min()} to {done['trip_date'].max()})",
    f"Lost overall:            {done['lost'].mean():.0%}",
    f"Lost when AI said CALL:  {flag['lost'].mean():.0%}  ({flag['lost'].sum()} of {len(flag)})" if len(flag) else "Lost when AI said CALL:  - (none flagged)",
    f"Lost when AI said ok:    {noflag['lost'].mean():.0%}  ({noflag['lost'].sum()} of {len(noflag)})" if len(noflag) else "Lost when AI said ok:    -",
    f"Lost trips the AI caught: {caught:.0%}",
]
print("\n".join(lines))
if waiting:
    print(f"(+{waiting} past predictions still waiting for an export with their outcome)")

print("\nBy week:")
done["week"] = pd.to_datetime(done["trip_date"]).dt.to_period("W").dt.start_time
for wk, w in done.groupby("week"):
    f = w[w["flagged"]]
    print(f"  week of {wk:%b %d}: {len(w):>3} trips | lost {w['lost'].mean():>4.0%} | "
          f"flagged {len(f):>2}, of those lost {f['lost'].mean() if len(f) else 0:>4.0%}")

if args.notify and NOTIFY_TO:
    script = '''on run argv
        tell application "Messages"
            set svc to 1st account whose service type = iMessage
            send (item 1 of argv) to participant (item 2 of argv) of svc
        end tell
    end run'''
    try:
        subprocess.run(["osascript", "-e", script, "\n".join(lines), NOTIFY_TO],
                       check=True, capture_output=True, timeout=60)
        print(f"\niMessage sent to {NOTIFY_TO}")
    except Exception as e:
        print(f"\nCould not send iMessage: {e}")
