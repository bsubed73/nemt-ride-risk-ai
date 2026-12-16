# NEMT Ride Risk AI 🚐🤖

**Predicts which non-emergency medical transportation (NEMT) trips will be canceled or no-show, a day before they happen, and texts dispatch a call list automatically.**

Built for a Medicaid NEMT operator in Central New York. Every canceled ride means a wheelchair van driving empty or a slot that could have gone to another patient. This tool ranks tomorrow's trips by risk, so dispatch can call the riskiest riders to confirm, and refill the slot if they cancel.

> This repo contains **no real patient data**. It runs on a synthetic trip generator that mimics the format of RouteGenie dispatch exports.

---

## Results on real operating data

Trained and tested on **~4,300 real trips** (Oct 2025 – Nov 2026), testing only on the most recent trips the model had never seen:

| Metric | Result |
|---|---|
| Ranking quality (ROC AUC) | **0.73** |
| Normal cancel/no-show rate | 16% |
| Cancel rate in the AI's top-20% riskiest trips | **~34%** (2× normal) |
| Share of all lost trips caught by calling only that 20% | **~43%** |
| Live backtest (212 trips, Nov 20 – Dec 15) | flagged trips lost **27%** vs **10%** unflagged |

**What drives cancellations:** a rider's own past cancel history (riders with a 30%+ cancel history cancel ~3× more than reliable riders), first-time riders, weekends (Sat/Sun ~25–27% vs ~16% weekdays), and early pickups.

---

## The interesting part: catching data leaks

The first version scored an AUC of **0.92**, which looked great and was wrong. Three features were leaking the answer:

1. **Placeholder times.** The dispatch system stores will-call return legs as `12:00 PM` pickup = `12:00 PM` appointment until the rider calls. Completed returns get a real time filled in later, so in historical data the placeholder meant "canceled" ~100% of the time. The model was spotting the placeholder, not learning behavior.
2. **Appointment-to-pickup gap.** Canceled trips had this field changed after the fact.
3. **Legs per day.** Canceling an outbound trip also removes the return leg, so "one leg that day" was a symptom of cancellation, not a cause.

After removing all three, the honest score is **0.73**. Rider history features are computed **only from trips before each trip** (no peeking into the future), and evaluation uses a **time-based split**: train on older trips, test on the newest.

---

## How it works

```
RouteGenie export (.xlsx)
        │
        ▼
 Clean + feature engineering ──► pickup hour, weekday, month, mode, payer,
        │                        miles, rider's past trips, rider's past cancel rate
        ▼
 Random Forest classifier (scikit-learn, class-balanced)
        │
        ▼
 Score tomorrow's open trips ──► ranked call list + reason for each flag
        │
        ├──► call_list_<date>.csv (stays on the dispatch computer)
        ├──► iMessage summary: order numbers only, no patient names
        └──► predictions_log.csv ──► weekly accuracy check vs. actual outcomes
```

### Automation (macOS)
- A **LaunchAgent watches the Downloads folder**: the moment a new dispatch export lands, the model retrains on all history, scores tomorrow, and texts the call list.
- A second job runs **every Monday 8 AM** and texts a report comparing past predictions with what actually happened.

### Privacy by design
- Rider names are only used as a **SHA-256 hashed key** to count history; nothing personal is printed.
- Text notifications contain **order numbers, times and risk only**.
- `.gitignore` blocks all spreadsheets, call lists and logs from ever being committed.

---

## Run it yourself

```bash
pip install -r requirements.txt
python3 make_sample_data.py          # creates sample_data/ with ~16k fake trips
python3 ride_risk_model.py           # train + evaluate, show what drives cancellations
python3 tomorrow_calls.py --date 2026-12-17   # score a day's trips -> call list
```

Optional:
```bash
export RIDE_RISK_NOTIFY_TO="+15551234567"   # phone number for iMessage (macOS)
python3 tomorrow_calls.py --notify
python3 check_accuracy.py                    # compare logged predictions vs outcomes
bash setup_automation.sh                     # turn on hands-free mode (macOS)
```

| File | Purpose |
|---|---|
| `make_sample_data.py` | Generates synthetic RouteGenie-style trips |
| `ride_risk_model.py` | Trains + evaluates the model, explains feature importance |
| `tomorrow_calls.py` | Scores a day's trips, saves the call list, logs predictions, optional iMessage |
| `check_accuracy.py` | Measures real-world accuracy from logged predictions |
| `setup_automation.sh` | Installs/removes the macOS background jobs |

---

## Stack
Python · pandas · scikit-learn · macOS launchd · AppleScript (Messages)

## Next steps
- Pull trips directly from the dispatch system's API instead of manual exports
- Add an LLM agent that drafts a personalized confirmation text for each flagged rider
- Calibrate probabilities and tune the call threshold to dispatch capacity

---
*Built by Bikash Subedi, network engineer turned AI builder.*
