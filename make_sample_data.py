"""Generate a FAKE RouteGenie-style trip export so the project runs without
any real patient data. Riders, phones and orders are all synthetic."""
import os
import numpy as np
import pandas as pd

rng = np.random.default_rng(7)
os.makedirs("sample_data", exist_ok=True)

riders = pd.DataFrame({
    "name": [f"Rider {i:03d}" for i in range(1, 261)],
    "flaky": rng.beta(1.2, 6, 260),               # each rider's own cancel habit
    "home_miles": rng.gamma(2.2, 5, 260).round(1) + 0.5,
    "wheelchair": rng.random(260) < 0.8,
})

rows, order = [], 1000
for day in pd.date_range("2025-10-06", "2026-12-21"):
    n = rng.poisson(8 if day.dayofweek >= 5 else 22)
    for _, r in riders.sample(n, random_state=int(rng.integers(1e9))).iterrows():
        hour = float(np.clip(rng.normal(9.5, 1.8), 5.5, 16))
        weekend = day.dayofweek >= 5
        p = r.flaky + 0.08 * weekend + 0.07 * (hour < 7) + 0.002 * r.home_miles
        lost = rng.random() < min(p, 0.95)
        future = day > pd.Timestamp("2026-12-16")
        status = "Unassigned" if future else (
            ("No show" if rng.random() < 0.08 else "Canceled") if lost else "Completed")
        pu = pd.Timestamp("2000-01-01") + pd.Timedelta(hours=hour)
        pu = pu.round("15min")
        appt = pu + pd.Timedelta(minutes=int(rng.choice([15, 30, 45, 60])))
        base = dict(Mode="Wheelchair" if r.wheelchair else "Ambulatory",
                    Payer="MAS" if rng.random() < 0.95 else "Private Pay",
                    Date=day.strftime("%m/%d/%Y"),
                    Mileage=r.home_miles, **{"Passenger name": r["name"],
                    "Passenger phone": f"555-01{rng.integers(10, 99)}"})
        order += 1
        rows.append(dict(base, **{"Order ID": order, "Status": status,
                    "Scheduled PU": pu.strftime("%I:%M %p"),
                    "Appointment time": appt.strftime("%I:%M %p")}))
        # will-call return leg: 12:00 PM placeholder until the rider calls
        order += 1
        ret_status = status if status != "Completed" else (
            "Unassigned" if future else "Completed")
        ret_time = "12:00 PM" if future else \
            (appt + pd.Timedelta(hours=2)).strftime("%I:%M %p")
        rows.append(dict(base, **{"Order ID": order, "Status": ret_status,
                    "Scheduled PU": ret_time,
                    "Appointment time": "12:00 PM" if ret_time == "12:00 PM" else ret_time}))

df = pd.DataFrame(rows)
cols = ["Order ID", "Status", "Mode", "Payer", "Date", "Scheduled PU",
        "Appointment time", "Mileage", "Passenger name", "Passenger phone"]
df[cols].to_excel("sample_data/sample_routegenie_orders.xlsx", index=False)
print(f"Wrote {len(df):,} fake trips to sample_data/sample_routegenie_orders.xlsx")
