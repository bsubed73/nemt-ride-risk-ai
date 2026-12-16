# NEMT Ride Risk AI - train + evaluate
# Learns from a RouteGenie trip history which trips are likely to be canceled
# or no-show. Rider names are only used as a hashed key to count each rider's
# past history; nothing personal is printed.
#
#   python3 ride_risk_model.py               -> uses sample_data/ (fake trips)
#   python3 ride_risk_model.py /path/to/exports

import glob, os, sys, hashlib
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import roc_auc_score

FOLDER = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "sample_data")
FILES = sorted(glob.glob(os.path.join(FOLDER, "*.xlsx")))

# ---------- 1. LOAD + CLEAN ----------
df = pd.concat([pd.read_excel(f) for f in FILES])
df = df.drop_duplicates("Order ID")
df = df[df["Status"].isin(["Completed", "Canceled", "No show"])].copy()

df["lost"] = df["Status"] != "Completed"          # what we predict
df["date"] = pd.to_datetime(df["Date"], format="%m/%d/%Y")
sched = pd.to_datetime(df["Scheduled PU"], format="%I:%M %p", errors="coerce")
df["pickup_hour"] = sched.dt.hour + sched.dt.minute / 60
df["day_of_week"] = df["date"].dt.day_of_week
df["month"] = df["date"].dt.month
df["wheelchair"] = (df["Mode"] == "Wheelchair").astype(int)
df["mas_payer"] = (df["Payer"] == "MAS").astype(int)
df["miles"] = df["Mileage"].fillna(0)

# DATA-LEAK LESSON: RouteGenie stores trips with no real time as 12:00 PM
# pickup = 12:00 PM appointment. They are ~100% canceled, so the AI would
# "cheat" by spotting the placeholder instead of learning real patterns.
placeholder = (df["Scheduled PU"] == "12:00 PM") & (df["Appointment time"] == "12:00 PM")
print(f"Set aside {placeholder.sum()} trips with placeholder 12:00 PM times "
      f"({df.loc[placeholder, 'Status'].ne('Completed').mean():.0%} of them were lost)")
df = df[~placeholder].copy()
# (Also left out on purpose: appointment-minus-pickup gap and legs-per-day.
#  Both leaked the answer, because cancellations change those fields.)

# private rider key (never printed)
df["rider"] = df["Passenger name"].astype(str).str.lower().str.strip().map(
    lambda s: hashlib.sha256(s.encode()).hexdigest()[:12])
df = df.sort_values(["date", "pickup_hour"]).reset_index(drop=True)

# rider history known BEFORE each trip (no peeking into the future)
g = df.groupby("rider")
df["rider_past_trips"] = g.cumcount()
df["rider_past_lost"] = g["lost"].cumsum() - df["lost"]
df["rider_past_lost_rate"] = (df["rider_past_lost"] / df["rider_past_trips"]).fillna(-1)

FEATURES = ["pickup_hour", "day_of_week", "month", "wheelchair",
            "mas_payer", "miles", "rider_past_trips", "rider_past_lost_rate"]

print("=== NEMT Ride Risk AI ===")
print(f"Trips:  {len(df):,}   ({df['date'].min():%b %d %Y} to {df['date'].max():%b %d %Y})")
print(f"Lost (canceled/no-show): {df['lost'].mean():.1%}\n")

# ---------- 2. TRAIN on older trips, TEST on the most recent 20% ----------
cut = int(len(df) * 0.8)
train, test = df.iloc[:cut], df.iloc[cut:]
model = RandomForestClassifier(n_estimators=400, max_depth=8, min_samples_leaf=10,
                               class_weight="balanced", random_state=42)
model.fit(train[FEATURES], train["lost"])
risk = model.predict_proba(test[FEATURES])[:, 1]

# ---------- 3. HOW GOOD IS IT? ----------
auc = roc_auc_score(test["lost"], risk)
test = test.assign(risk=risk)
top = test.nlargest(int(len(test) * 0.2), "risk")
base = test["lost"].mean()
print(f"Tested on the newest {len(test):,} trips ({test['date'].min():%b %d} - {test['date'].max():%b %d})")
print(f"Ranking score (AUC, 0.5 = guessing, 1.0 = perfect): {auc:.2f}")
print(f"Normal lost-trip rate:                  {base:.1%}")
print(f"Lost rate in AI's top-20% riskiest:     {top['lost'].mean():.1%}")
print(f"Share of all lost trips the AI flagged: {top['lost'].sum() / test['lost'].sum():.1%}\n")

# ---------- 4. WHAT DRIVES LOST TRIPS? ----------
imp = pd.Series(model.feature_importances_, index=FEATURES).sort_values(ascending=False)
print("What the AI learned matters most:")
for f, s in imp.items():
    print(f"  {f:<22} {'#' * int(s * 80)}")

# ---------- 5. PLAIN-ENGLISH PATTERNS ----------
print("\nLost-trip rate by pattern:")
print("  By weekday:", {d: f"{r:.0%}" for d, r in
      df.groupby(df['date'].dt.day_name().str[:3])['lost'].mean().items()})
hist = pd.cut(df["rider_past_lost_rate"], [-2, -0.5, 0.1, 0.3, 1.01],
              labels=["first trip", "0-10% past", "10-30% past", "30%+ past"])
print("  By rider's past cancel history:", {k: f"{v:.0%}" for k, v in
      df.groupby(hist, observed=True)['lost'].mean().items()})
