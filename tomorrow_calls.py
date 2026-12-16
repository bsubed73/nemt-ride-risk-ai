# NEMT Ride Risk AI - TOMORROW'S CALL LIST
# 1) Export tomorrow's trips from RouteGenie (it downloads as report*.xlsx)
# 2) Run it (or let the automation run it for you). The AI learns from all
#    past trips, scores tomorrow's, saves a call list, logs its predictions
#    so accuracy can be checked later, and can iMessage the list.
#
#   python3 tomorrow_calls.py                     -> tomorrow, print + save
#   python3 tomorrow_calls.py --date 2026-12-20   -> a specific day
#   python3 tomorrow_calls.py --notify            -> also send iMessage
#   python3 tomorrow_calls.py --auto --notify     -> used by the automation:
#        only runs when a NEW RouteGenie export has appeared in Downloads

import argparse, glob, hashlib, json, os, subprocess
from datetime import date, datetime, timedelta
import pandas as pd
from sklearn.ensemble import RandomForestClassifier

HOME = os.path.expanduser("~")
HERE = os.path.dirname(os.path.abspath(__file__))
HISTORY_FOLDER = os.path.join(HERE, "sample_data")       # past exports
DOWNLOADS = os.environ.get("RIDE_RISK_DOWNLOADS", os.path.join(HOME, "Downloads"))
NOTIFY_TO = os.environ.get("RIDE_RISK_NOTIFY_TO", "")   # phone for iMessage
CALL_THRESHOLD = 0.5                # risk at or above this = CALL TO CONFIRM

ap = argparse.ArgumentParser()
ap.add_argument("--date", help="day to score, YYYY-MM-DD (default: tomorrow)")
ap.add_argument("--history", default=HISTORY_FOLDER)
ap.add_argument("--downloads", default=DOWNLOADS)
ap.add_argument("--out", default=HERE)
ap.add_argument("--notify", action="store_true", help="send the list by iMessage")
ap.add_argument("--auto", action="store_true", help="only run for a new export")
args = ap.parse_args()

COLS = {"Order ID", "Status", "Date", "Scheduled PU", "Mileage", "Passenger name"}
STATE = os.path.join(args.out, ".last_export.json")
LOG = os.path.join(args.out, "predictions_log.csv")


def load(path):
    try:
        df = pd.read_excel(path)
        return df if COLS.issubset(df.columns) else None
    except Exception:
        return None


def imessage(text):
    """Send an iMessage from this Mac's Messages app (macOS only)."""
    if not NOTIFY_TO:
        print("Set RIDE_RISK_NOTIFY_TO to a phone number to enable iMessage.")
        return
    script = '''on run argv
        tell application "Messages"
            set svc to 1st account whose service type = iMessage
            send (item 1 of argv) to participant (item 2 of argv) of svc
        end tell
    end run'''
    try:
        subprocess.run(["osascript", "-e", script, text, NOTIFY_TO],
                       check=True, capture_output=True, timeout=60)
        print(f"iMessage sent to {NOTIFY_TO}")
    except Exception as e:
        print(f"Could not send iMessage: {e}")


target = pd.Timestamp(args.date) if args.date else pd.Timestamp(date.today() + timedelta(days=1))

# ---------- 0. AUTO MODE: only act on a new RouteGenie export ----------
if args.auto:
    reports = sorted(glob.glob(os.path.join(args.downloads, "report*.xlsx")),
                     key=os.path.getmtime)
    if not reports:
        raise SystemExit
    newest = reports[-1]
    stamp = f"{newest}|{os.path.getmtime(newest)}"
    try:
        seen = json.load(open(STATE)).get("seen", "")
    except Exception:
        seen = ""
    if stamp == seen:
        raise SystemExit                       # nothing new
    json.dump({"seen": stamp}, open(STATE, "w"))
    new = load(newest)
    if new is None:
        raise SystemExit                       # not a RouteGenie export
    new_dates = pd.to_datetime(new["Date"], format="%m/%d/%Y", errors="coerce")
    if not (new_dates == target).any():
        raise SystemExit                       # export doesn't cover tomorrow
    print(f"\n[{datetime.now():%Y-%m-%d %H:%M}] New export: {os.path.basename(newest)}")

# ---------- 1. LOAD every RouteGenie export we can find ----------
files = glob.glob(os.path.join(args.history, "*.xlsx")) + \
        sorted(glob.glob(os.path.join(args.downloads, "report*.xlsx")), key=os.path.getmtime)
frames = [d for d in (load(f) for f in files) if d is not None]
allt = pd.concat(frames).drop_duplicates("Order ID", keep="last")   # newest wins
allt["date"] = pd.to_datetime(allt["Date"], format="%m/%d/%Y", errors="coerce")
allt = allt.dropna(subset=["date"])

day = allt[allt["date"] == target].copy()
day = day[~day["Status"].isin(["Canceled", "No show", "Completed"])]
if day.empty:
    print(f"No open trips found for {target:%a %b %d, %Y}.")
    print("Export that day's orders from RouteGenie (they land in Downloads as report*.xlsx), then run again.")
    raise SystemExit


# ---------- 2. FEATURES ----------
def features(df):
    df = df.copy()
    t = pd.to_datetime(df["Scheduled PU"], format="%I:%M %p", errors="coerce")
    df["pickup_hour"] = t.dt.hour + t.dt.minute / 60
    df["day_of_week"] = df["date"].dt.day_of_week
    df["month"] = df["date"].dt.month
    df["wheelchair"] = (df["Mode"] == "Wheelchair").astype(int)
    df["mas_payer"] = (df["Payer"] == "MAS").astype(int)
    df["miles"] = df["Mileage"].fillna(0)
    df["rider"] = df["Passenger name"].astype(str).str.lower().str.strip().map(
        lambda s: hashlib.sha256(s.encode()).hexdigest()[:12])
    df["placeholder"] = (df["Scheduled PU"] == "12:00 PM") & (df["Appointment time"] == "12:00 PM")
    return df


FEATURES = ["pickup_hour", "day_of_week", "month", "wheelchair",
            "mas_payer", "miles", "rider_past_trips", "rider_past_lost_rate"]

hist = features(allt[(allt["date"] < target) &
                     allt["Status"].isin(["Completed", "Canceled", "No show"])])
hist = hist[~hist["placeholder"]]
hist["lost"] = hist["Status"] != "Completed"
hist = hist.sort_values(["date", "pickup_hour"]).reset_index(drop=True)
g = hist.groupby("rider")
hist["rider_past_trips"] = g.cumcount()
hist["rider_past_lost_rate"] = ((g["lost"].cumsum() - hist["lost"]) /
                                hist["rider_past_trips"]).fillna(-1)

# ---------- 3. TRAIN on all history before that day ----------
model = RandomForestClassifier(n_estimators=400, max_depth=8, min_samples_leaf=10,
                               class_weight="balanced", random_state=42)
model.fit(hist[FEATURES], hist["lost"])

# ---------- 4. SCORE that day's trips ----------
day = features(day)
summary = hist.groupby("rider")["lost"].agg(["count", "sum"])
day["rider_past_trips"] = day["rider"].map(summary["count"]).fillna(0).astype(int)
past_lost = day["rider"].map(summary["sum"]).fillna(0)
day["rider_past_lost_rate"] = (past_lost / day["rider_past_trips"].where(day["rider_past_trips"] > 0)).fillna(-1)

# Will-call return legs sit at a 12:00 PM placeholder until the rider calls.
tbd = day[day["placeholder"]]
day = day[~day["placeholder"]].copy()
day["risk"] = model.predict_proba(day[FEATURES].fillna(0))[:, 1]


def why(r):
    reasons = []
    if r["rider_past_lost_rate"] >= 0.3:
        reasons.append(f"canceled {r['rider_past_lost_rate']:.0%} before")
    if r["rider_past_trips"] == 0:
        reasons.append("first trip")
    if r["day_of_week"] >= 5:
        reasons.append("weekend")
    if r["pickup_hour"] < 7:
        reasons.append("early pickup")
    return "; ".join(reasons) or "-"


day["why"] = day.apply(why, axis=1)
day = day.sort_values("risk", ascending=False)
day["action"] = day["risk"].map(lambda r: "CALL TO CONFIRM" if r >= CALL_THRESHOLD else "ok")
calls = day[day["action"] == "CALL TO CONFIRM"]

# ---------- 5. PRINT + SAVE the call list ----------
print(f"=== Call list for {target:%a %b %d, %Y} ===")
print(f"Open trips: {len(day)}   |   Call to confirm: {len(calls)}\n")
for _, r in day.iterrows():
    print(f"  Order {r['Order ID']}  {r['Scheduled PU']:>8}  {r['miles']:>5.1f} mi  "
          f"risk {r['risk']:>4.0%}  {r['action']:<16} {r['why']}")
if len(tbd):
    print(f"\n  + {len(tbd)} will-call return legs (no time yet) - not scored")

out = os.path.join(args.out, f"call_list_{target:%Y-%m-%d}.csv")
day[["Order ID", "Scheduled PU", "Passenger name", "Passenger phone", "miles",
     "risk", "action", "why"]].to_csv(out, index=False)
print(f"\nSaved call list (with names and phones) to: {out}")

# ---------- 6. LOG predictions so accuracy can be checked later ----------
log_new = pd.DataFrame({
    "scored_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    "trip_date": f"{target:%Y-%m-%d}",
    "order_id": day["Order ID"].astype(str),
    "risk": day["risk"].round(3),
    "flagged": day["action"].eq("CALL TO CONFIRM"),
})
if os.path.exists(LOG):
    log_new = pd.concat([pd.read_csv(LOG, dtype={"order_id": str}), log_new])
log_new.drop_duplicates(["trip_date", "order_id"], keep="last").to_csv(LOG, index=False)

# ---------- 7. iMESSAGE (order numbers only - no patient names) ----------
if args.notify:
    lines = [f"Call list {target:%a %b %d}: {len(calls)} of {len(day)} trips to confirm"]
    for _, r in calls.iterrows():
        lines.append(f"#{r['Order ID']} {r['Scheduled PU']} {r['risk']:.0%} ({r['why']})")
    if calls.empty:
        lines.append("All trips look low risk.")
    lines.append("Names/phones: call_list CSV on the Mac")
    imessage("\n".join(lines))
