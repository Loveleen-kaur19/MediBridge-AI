"""Database layer for MediBridge AI using SQLite."""

import sqlite3
from datetime import date, timedelta
from pathlib import Path

DB_PATH = Path(__file__).parent / "medibridge.db"


def get_connection() -> sqlite3.Connection:
    """Return a SQLite connection with row_factory and foreign keys enabled."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db() -> None:
    """Create tables if they do not exist and seed initial data when empty."""
    conn = get_connection()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS hospitals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                city TEXT NOT NULL,
                distance_km REAL NOT NULL DEFAULT 0,
                contact_phone TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS inventory (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                hospital_id INTEGER NOT NULL,
                medicine_name TEXT NOT NULL,
                category TEXT NOT NULL,
                unit TEXT NOT NULL DEFAULT 'units',
                quantity INTEGER NOT NULL CHECK (quantity >= 0),
                min_threshold INTEGER NOT NULL CHECK (min_threshold >= 0),
                expiry_date TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (hospital_id) REFERENCES hospitals(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS transfer_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                medicine_name TEXT NOT NULL,
                from_hospital_id INTEGER NOT NULL,
                to_hospital_id INTEGER NOT NULL,
                quantity INTEGER NOT NULL CHECK (quantity > 0),
                status TEXT NOT NULL CHECK (status IN ('pending', 'approved', 'rejected')),
                urgency TEXT NOT NULL DEFAULT 'normal' CHECK (urgency IN ('normal', 'urgent', 'critical')),
                notes TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                resolved_at TEXT,
                FOREIGN KEY (from_hospital_id) REFERENCES hospitals(id),
                FOREIGN KEY (to_hospital_id) REFERENCES hospitals(id)
            );

            CREATE TABLE IF NOT EXISTS consumption_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                hospital_id INTEGER NOT NULL,
                medicine_name TEXT NOT NULL,
                usage_date TEXT NOT NULL,
                units_used INTEGER NOT NULL CHECK (units_used >= 0),
                FOREIGN KEY (hospital_id) REFERENCES hospitals(id) ON DELETE CASCADE
            );
            """
        )

        count = conn.execute("SELECT COUNT(*) FROM hospitals").fetchone()[0]
        if count == 0:
            _seed_data(conn)
        conn.commit()
    finally:
        conn.close()


def _seed_data(conn: sqlite3.Connection) -> None:
    """Populate realistic fictional hospital, inventory, transfer, and consumption data."""
    today = date.today()

    hospitals = [
        ("Metro General Hospital", "Central District", 2.4, "+1-555-0101"),
        ("St. Jude Community Care", "Northside", 6.8, "+1-555-0142"),
        ("Riverview Medical Center", "East Harbor", 11.2, "+1-555-0188"),
        ("Oakridge Valley Clinic", "West Hills", 15.5, "+1-555-0219"),
    ]
    conn.executemany(
        "INSERT INTO hospitals (name, city, distance_km, contact_phone) VALUES (?, ?, ?, ?)",
        hospitals,
    )

    # Fetch hospital IDs by name
    h_map = {
        row["name"]: row["id"]
        for row in conn.execute("SELECT id, name FROM hospitals").fetchall()
    }

    def d(days_offset: int) -> str:
        return (today + timedelta(days=days_offset)).isoformat()

    # Inventory items: deliberate shortages at some hospitals & surplus at others
    inventory_rows = [
        # Amoxicillin 500mg
        (h_map["Metro General Hospital"], "Amoxicillin 500mg", "Antibiotic", "capsules", 45, 120, d(190), d(-1)),
        (h_map["St. Jude Community Care"], "Amoxicillin 500mg", "Antibiotic", "capsules", 620, 150, d(240), d(-1)),
        (h_map["Riverview Medical Center"], "Amoxicillin 500mg", "Antibiotic", "capsules", 340, 100, d(210), d(-2)),
        # Insulin Glargine 100U/mL
        (h_map["Metro General Hospital"], "Insulin Glargine 100U/mL", "Endocrine", "vials", 18, 50, d(95), d(0)),
        (h_map["Riverview Medical Center"], "Insulin Glargine 100U/mL", "Endocrine", "vials", 165, 45, d(160), d(-1)),
        (h_map["Oakridge Valley Clinic"], "Insulin Glargine 100U/mL", "Endocrine", "vials", 92, 40, d(140), d(-3)),
        # Epinephrine 1mg/mL
        (h_map["St. Jude Community Care"], "Epinephrine 1mg/mL", "Emergency", "ampoules", 12, 40, d(110), d(0)),
        (h_map["Metro General Hospital"], "Epinephrine 1mg/mL", "Emergency", "ampoules", 110, 35, d(280), d(-2)),
        (h_map["Oakridge Valley Clinic"], "Epinephrine 1mg/mL", "Emergency", "ampoules", 75, 30, d(200), d(-1)),
        # Paracetamol IV 1000mg
        (h_map["Metro General Hospital"], "Paracetamol IV 1000mg", "Analgesic", "bottles", 280, 100, d(300), d(-1)),
        (h_map["St. Jude Community Care"], "Paracetamol IV 1000mg", "Analgesic", "bottles", 210, 90, d(275), d(-2)),
        (h_map["Oakridge Valley Clinic"], "Paracetamol IV 1000mg", "Analgesic", "bottles", 32, 80, d(180), d(0)),
        # Ceftriaxone 1g
        (h_map["Riverview Medical Center"], "Ceftriaxone 1g", "Antibiotic", "vials", 22, 60, d(130), d(0)),
        (h_map["Metro General Hospital"], "Ceftriaxone 1g", "Antibiotic", "vials", 190, 60, d(220), d(-1)),
        # Salbutamol Inhaler 100mcg
        (h_map["St. Jude Community Care"], "Salbutamol Inhaler 100mcg", "Respiratory", "inhalers", 145, 50, d(320), d(-2)),
        (h_map["Oakridge Valley Clinic"], "Salbutamol Inhaler 100mcg", "Respiratory", "inhalers", 64, 40, d(25), d(-1)),
        # Heparin 5000 IU/mL
        (h_map["Metro General Hospital"], "Heparin 5000 IU/mL", "Anticoagulant", "vials", 85, 50, d(170), d(-1)),
        (h_map["Riverview Medical Center"], "Heparin 5000 IU/mL", "Anticoagulant", "vials", 19, 45, d(150), d(0)),
    ]
    conn.executemany(
        """
        INSERT INTO inventory (hospital_id, medicine_name, category, unit, quantity, min_threshold, expiry_date, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        inventory_rows,
    )

    # Transfer requests (pending, approved, rejected)
    transfers = [
        (
            "Amoxicillin 500mg",
            h_map["St. Jude Community Care"],
            h_map["Metro General Hospital"],
            150,
            "pending",
            "urgent",
            "Metro General ER stock running low after weekend admissions.",
            d(-1),
            None,
        ),
        (
            "Insulin Glargine 100U/mL",
            h_map["Riverview Medical Center"],
            h_map["Metro General Hospital"],
            40,
            "pending",
            "critical",
            "Immediate cold-chain transfer requested for inpatient ward.",
            d(0),
            None,
        ),
        (
            "Paracetamol IV 1000mg",
            h_map["Metro General Hospital"],
            h_map["St. Jude Community Care"],
            60,
            "approved",
            "normal",
            "Routine surgical ward replenishment.",
            d(-4),
            d(-3),
        ),
        (
            "Epinephrine 1mg/mL",
            h_map["Oakridge Valley Clinic"],
            h_map["Riverview Medical Center"],
            25,
            "rejected",
            "normal",
            "Declined: Oakridge reserve needed for regional event standby.",
            d(-6),
            d(-5),
        ),
    ]
    conn.executemany(
        """
        INSERT INTO transfer_requests (
            medicine_name, from_hospital_id, to_hospital_id, quantity, status, urgency, notes, created_at, resolved_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        transfers,
    )

    # 14-day historical daily consumption data for forecasting
    consumption_patterns = {
        ("Metro General Hospital", "Amoxicillin 500mg"): [14, 16, 15, 18, 17, 19, 20, 18, 21, 22, 20, 23, 24, 25],
        ("Metro General Hospital", "Insulin Glargine 100U/mL"): [5, 6, 5, 7, 6, 6, 7, 8, 7, 8, 9, 8, 9, 10],
        ("St. Jude Community Care", "Epinephrine 1mg/mL"): [3, 4, 3, 5, 4, 4, 5, 6, 5, 5, 6, 6, 7, 6],
        ("Oakridge Valley Clinic", "Paracetamol IV 1000mg"): [10, 9, 11, 10, 12, 11, 13, 12, 14, 13, 15, 14, 15, 16],
        ("Riverview Medical Center", "Ceftriaxone 1g"): [7, 8, 7, 9, 8, 9, 10, 9, 10, 11, 10, 11, 12, 11],
        ("Riverview Medical Center", "Heparin 5000 IU/mL"): [6, 5, 6, 6, 7, 6, 7, 8, 7, 7, 8, 8, 9, 8],
        ("St. Jude Community Care", "Amoxicillin 500mg"): [18, 17, 19, 18, 16, 17, 18, 17, 16, 17, 18, 17, 16, 17],
        ("Metro General Hospital", "Paracetamol IV 1000mg"): [20, 22, 19, 21, 20, 23, 21, 22, 20, 21, 22, 21, 23, 22],
    }

    consumption_rows = []
    for (hosp_name, med_name), series in consumption_patterns.items():
        hosp_id = h_map[hosp_name]
        for idx, units in enumerate(series):
            day_str = d(-(len(series) - idx))
            consumption_rows.append((hosp_id, med_name, day_str, units))

    conn.executemany(
        """
        INSERT INTO consumption_history (hospital_id, medicine_name, usage_date, units_used)
        VALUES (?, ?, ?, ?)
        """,
        consumption_rows,
    )
