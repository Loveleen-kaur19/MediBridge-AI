# MediBridge AI

**MediBridge AI** is a smart medicine inventory and shortage coordination MVP for hospital administrators and pharmacy staff. It helps participating healthcare facilities track stock levels, spot shortages early, search nearby hospitals for surplus medicine, coordinate inter-hospital transfer requests, and project upcoming demand using transparent rule-based forecasting.

## Tech Stack
- **Backend:** Python 3 (`http.server` + `sqlite3`, zero external dependencies)
- **Database:** SQLite (`medibridge.db`, auto-created and seeded on first run)
- **Frontend:** Vanilla HTML5, CSS3, JavaScript, and inline SVG charts (works offline)

## How to Run Locally

```bash
cd /Users/loveleenkaur/Downloads/MediBridge-AI
python3 app.py
```

Then open your browser and go to:
**http://127.0.0.1:8080**

## Run Automated Tests

```bash
python3 test_workflows.py
```

## Notes
- Uses fictional hospital and medicine data only. No real patient data is stored.
- Forecasting uses a transparent rule-based weighted moving average (60% recent 7-day usage + 40% 14-day usage, adjusted by the 7-day trend) with plain-English explanations.
