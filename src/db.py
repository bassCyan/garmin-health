"""SQLite 数据库层：建表、读写 daily_metrics / life_events / reports。"""
import sqlite3
from datetime import date, timedelta
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "garmin.db"


def get_conn():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS daily_metrics (
                date TEXT PRIMARY KEY,
                resting_hr REAL,
                hrv_avg REAL,
                hrv_status TEXT,
                sleep_score REAL,
                sleep_hours REAL,
                deep_sleep_hours REAL,
                stress_avg REAL,
                body_battery_high REAL,
                body_battery_low REAL,
                spo2_avg REAL,
                steps INTEGER,
                training_readiness REAL
            );

            CREATE TABLE IF NOT EXISTS life_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT,
                event_type TEXT,
                start_time TEXT,
                end_time TEXT,
                note TEXT
            );

            CREATE TABLE IF NOT EXISTS reports (
                week_start TEXT PRIMARY KEY,
                content_md TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            """
        )


def upsert_daily_metric(m: dict):
    cols = [
        "date", "resting_hr", "hrv_avg", "hrv_status", "sleep_score",
        "sleep_hours", "deep_sleep_hours", "stress_avg", "body_battery_high",
        "body_battery_low", "spo2_avg", "steps", "training_readiness",
    ]
    values = [m.get(c) for c in cols]
    placeholders = ",".join(["?"] * len(cols))
    updates = ",".join(f"{c}=excluded.{c}" for c in cols if c != "date")
    with get_conn() as conn:
        conn.execute(
            f"INSERT INTO daily_metrics ({','.join(cols)}) VALUES ({placeholders}) "
            f"ON CONFLICT(date) DO UPDATE SET {updates}",
            values,
        )


def get_daily_metrics(start_date: str, end_date: str) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM daily_metrics WHERE date BETWEEN ? AND ? ORDER BY date",
            (start_date, end_date),
        ).fetchall()
    return [dict(r) for r in rows]


def add_life_event(date_str: str, event_type: str, start_time="", end_time="", note=""):
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO life_events (date, event_type, start_time, end_time, note) VALUES (?,?,?,?,?)",
            (date_str, event_type, start_time, end_time, note),
        )


def get_life_events(start_date: str, end_date: str) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM life_events WHERE date BETWEEN ? AND ? ORDER BY date, id",
            (start_date, end_date),
        ).fetchall()
    return [dict(r) for r in rows]


def save_report(week_start: str, content_md: str):
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO reports (week_start, content_md) VALUES (?,?) "
            "ON CONFLICT(week_start) DO UPDATE SET content_md=excluded.content_md, "
            "created_at=CURRENT_TIMESTAMP",
            (week_start, content_md),
        )


def get_latest_metric_date() -> str | None:
    with get_conn() as conn:
        row = conn.execute("SELECT MAX(date) AS d FROM daily_metrics").fetchone()
    return row["d"] if row and row["d"] else None


def date_range_str(start: date, end: date) -> list[str]:
    out = []
    d = start
    while d <= end:
        out.append(d.isoformat())
        d += timedelta(days=1)
    return out
