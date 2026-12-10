"""MediBridge AI - Smart Medicine Inventory & Shortage Coordination Server."""

import json
import os
import re
import hmac
from datetime import date, datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from db import get_connection, init_db
from forecast import compute_forecast

STATIC_DIR = Path(__file__).parent / "static"
MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".json": "application/json; charset=utf-8",
}


def compute_stock_status(quantity: int, min_threshold: int, expiry_date_str: str) -> str:
    """Determine human-readable stock status."""
    if quantity <= 0:
        return "Out of Stock"
    if quantity <= max(1, min_threshold // 2):
        return "Critical"
    if quantity < min_threshold:
        return "Low Stock"
    try:
        exp = date.fromisoformat(expiry_date_str)
        if (exp - date.today()).days <= 30:
            return "Expiring Soon"
    except ValueError:
        pass
    return "In Stock"


def serialize_inventory_row(row: Any) -> dict[str, Any]:
    """Convert an inventory SQLite row into an API-ready dictionary."""
    d = dict(row)
    d["stock_status"] = compute_stock_status(
        d["quantity"], d["min_threshold"], d["expiry_date"]
    )
    d["surplus"] = max(0, d["quantity"] - d["min_threshold"])
    d["is_low_stock"] = d["quantity"] < d["min_threshold"]
    return d


def is_valid_iso_date(value: str) -> bool:
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", value or ""):
        return False
    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        return False


class MediBridgeHandler(BaseHTTPRequestHandler):
    """HTTP request handler serving static assets and JSON REST APIs."""

    server_version = "MediBridgeAI/1.0"

    def log_message(self, format: str, *args: Any) -> None:
        # Keep terminal logs concise and readable
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {args[0]} {args[1]}")
    def _require_admin(self) -> bool:
        expected_token = os.environ.get("ADMIN_API_TOKEN", "")

        if not expected_token:
            self._send_error(
                "Admin access is not configured.",
                HTTPStatus.SERVICE_UNAVAILABLE,
            )
            return False

        authorization = self.headers.get("Authorization", "")
        scheme, separator, provided_token = authorization.partition(" ")

        if (
            not separator
            or scheme.lower() != "bearer"
            or not hmac.compare_digest(provided_token.strip(), expected_token)
        ):
            self._send_error(
                "Valid admin authorization is required.",
                HTTPStatus.UNAUTHORIZED,
            )
            return False

        return True

    def _send_json(self, payload: Any, status: int = HTTPStatus.OK) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.end_headers()
        self.wfile.write(body)

    def _send_error(self, message: str, status: int = HTTPStatus.BAD_REQUEST) -> None:
        self._send_json({"error": message}, status=status)

    def _read_json_body(self) -> dict[str, Any] | None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_error("Invalid Content-Length header.")
            return None
        if length <= 0 or length > 1_000_000:
            self._send_error("Request body is empty or too large.")
            return None
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_error("Invalid JSON payload.")
            return None
        if not isinstance(data, dict):
            self._send_error("JSON payload must be an object.")
            return None
        return data

    def _serve_static(self, rel_path: str) -> None:
        clean = rel_path.lstrip("/") or "index.html"
        target = (STATIC_DIR / clean).resolve()
        if not target.is_relative_to(STATIC_DIR.resolve()) or not target.is_file():
            self._send_error("File not found.", HTTPStatus.NOT_FOUND)
            return
        mime = MIME_TYPES.get(target.suffix.lower(), "application/octet-stream")
        content = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.end_headers()
        self.wfile.write(content)

    # ---- HTTP Verb Routers ----

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path == "/api/health":
            return self._send_json({"status": "ok", "service": "MediBridge AI"})
        if path == "/api/dashboard":
            return self._handle_dashboard()
        if path == "/api/hospitals":
            return self._handle_hospitals()
        if path == "/api/inventory":
            return self._handle_get_inventory(qs)
        if path == "/api/search":
            return self._handle_search(qs)
        if path == "/api/alerts":
            return self._handle_alerts()
        if path == "/api/transfers":
            return self._handle_get_transfers()
        if path == "/api/forecast":
            return self._handle_get_forecast(qs)

        if not path.startswith("/api/"):
            return self._serve_static("index.html" if path == "/" else path)

        self._send_error("Endpoint not found.", HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        path = urlparse(self.path).path

        if path == "/api/inventory":
            if not self._require_admin():
                return
            return self._handle_create_inventory()

        if path == "/api/transfers":
            if not self._require_admin():
                return
            return self._handle_create_transfer()

        if path == "/api/forecast/log":
            if not self._require_admin():
                return
            return self._handle_log_consumption()

        self._send_error("Endpoint not found.", HTTPStatus.NOT_FOUND)
    def do_PUT(self) -> None:
        path = urlparse(self.path).path

        if not self._require_admin():
            return
        m = re.match(r"^/api/inventory/(\d+)$", path)
        if m:
            return self._handle_update_inventory(int(m.group(1)))
        self._send_error("Endpoint not found.", HTTPStatus.NOT_FOUND)

    def do_PATCH(self) -> None:
        path = urlparse(self.path).path

        if not self._require_admin():
            return
        m_stock = re.match(r"^/api/inventory/(\d+)/stock$", path)
        if m_stock:
            return self._handle_patch_stock(int(m_stock.group(1)))
        m_transfer = re.match(r"^/api/transfers/(\d+)$", path)
        if m_transfer:
            return self._handle_resolve_transfer(int(m_transfer.group(1)))
        self._send_error("Endpoint not found.", HTTPStatus.NOT_FOUND)

    def do_DELETE(self) -> None:
        path = urlparse(self.path).path

        if not self._require_admin():
            return
        m = re.match(r"^/api/inventory/(\d+)$", path)
        if m:
            return self._handle_delete_inventory(int(m.group(1)))
        self._send_error("Endpoint not found.", HTTPStatus.NOT_FOUND)

    # ---- API Handlers ----

    def _handle_dashboard(self) -> None:
        conn = get_connection()
        try:
            total_distinct_meds = conn.execute(
                "SELECT COUNT(DISTINCT LOWER(medicine_name)) FROM inventory"
            ).fetchone()[0]
            total_inventory_rows = conn.execute("SELECT COUNT(*) FROM inventory").fetchone()[0]
            connected_hospitals = conn.execute("SELECT COUNT(*) FROM hospitals").fetchone()[0]
            low_stock_count = conn.execute(
                "SELECT COUNT(*) FROM inventory WHERE quantity < min_threshold"
            ).fetchone()[0]
            pending_requests = conn.execute(
                "SELECT COUNT(*) FROM transfer_requests WHERE status = 'pending'"
            ).fetchone()[0]

            rows = conn.execute(
                """
                SELECT i.*, h.name AS hospital_name, h.city AS hospital_city
                FROM inventory i
                JOIN hospitals h ON h.id = i.hospital_id
                ORDER BY (i.quantity * 1.0 / MAX(1, i.min_threshold)) ASC
                """
            ).fetchall()

            expiring_soon_count = 0
            hospital_stats: dict[str, dict[str, int]] = {}
            urgent_alerts = []
            for r in rows:
                item = serialize_inventory_row(r)
                if item["stock_status"] == "Expiring Soon":
                    expiring_soon_count += 1
                hname = item["hospital_name"]
                if hname not in hospital_stats:
                    hospital_stats[hname] = {"healthy": 0, "low": 0, "total_units": 0}
                hospital_stats[hname]["total_units"] += item["quantity"]
                if item["is_low_stock"]:
                    hospital_stats[hname]["low"] += 1
                    urgent_alerts.append(item)
                else:
                    hospital_stats[hname]["healthy"] += 1

            recent_transfers = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT t.*, fh.name AS from_hospital_name, th.name AS to_hospital_name
                    FROM transfer_requests t
                    JOIN hospitals fh ON fh.id = t.from_hospital_id
                    JOIN hospitals th ON th.id = t.to_hospital_id
                    ORDER BY t.id DESC
                    LIMIT 5
                    """
                ).fetchall()
            ]

            self._send_json(
                {
                    "kpis": {
                        "total_medicines": total_distinct_meds,
                        "total_inventory_rows": total_inventory_rows,
                        "connected_hospitals": connected_hospitals,
                        "low_stock_medicines": low_stock_count,
                        "pending_requests": pending_requests,
                        "expiring_soon": expiring_soon_count,
                    },
                    "hospital_summary": [
                        {"hospital_name": k, **v} for k, v in hospital_stats.items()
                    ],
                    "top_alerts": urgent_alerts[:5],
                    "recent_transfers": recent_transfers,
                }
            )
        finally:
            conn.close()

    def _handle_hospitals(self) -> None:
        conn = get_connection()
        try:
            rows = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM hospitals ORDER BY distance_km ASC"
                ).fetchall()
            ]
            self._send_json({"hospitals": rows})
        finally:
            conn.close()

    def _handle_get_inventory(self, qs: dict[str, list[str]]) -> None:
        hospital_id = qs.get("hospital_id", [""])[0].strip()
        status_filter = qs.get("status", [""])[0].strip().lower()
        query_text = qs.get("q", [""])[0].strip().lower()

        conn = get_connection()
        try:
            sql = """
                SELECT i.*, h.name AS hospital_name, h.city AS hospital_city, h.distance_km
                FROM inventory i
                JOIN hospitals h ON h.id = i.hospital_id
            """
            params: list[Any] = []
            clauses = []
            if hospital_id.isdigit():
                clauses.append("i.hospital_id = ?")
                params.append(int(hospital_id))
            if query_text:
                clauses.append("(LOWER(i.medicine_name) LIKE ? OR LOWER(i.category) LIKE ?)")
                params.extend([f"%{query_text}%", f"%{query_text}%"])
            if clauses:
                sql += " WHERE " + " AND ".join(clauses)
            sql += " ORDER BY i.medicine_name ASC, h.name ASC"

            items = [serialize_inventory_row(r) for r in conn.execute(sql, params).fetchall()]
            if status_filter and status_filter != "all":
                items = [
                    it
                    for it in items
                    if it["stock_status"].lower() == status_filter
                    or (status_filter == "low" and it["is_low_stock"])
                ]
            self._send_json({"inventory": items})
        finally:
            conn.close()

    def _handle_create_inventory(self) -> None:
        data = self._read_json_body()
        if data is None:
            return

        medicine_name = str(data.get("medicine_name", "")).strip()
        category = str(data.get("category", "General")).strip() or "General"
        unit = str(data.get("unit", "units")).strip() or "units"
        expiry_date = str(data.get("expiry_date", "")).strip()

        if len(medicine_name) < 2:
            return self._send_error("Medicine name must be at least 2 characters.")
        if not is_valid_iso_date(expiry_date):
            return self._send_error("Expiry date must be a valid YYYY-MM-DD date.")

        try:
            hospital_id = int(data.get("hospital_id"))
            quantity = int(data.get("quantity"))
            min_threshold = int(data.get("min_threshold"))
        except (TypeError, ValueError):
            return self._send_error("Hospital, quantity, and minimum threshold must be valid numbers.")

        if quantity < 0 or min_threshold < 0:
            return self._send_error("Quantity and minimum threshold cannot be negative.")

        conn = get_connection()
        try:
            hosp = conn.execute("SELECT id FROM hospitals WHERE id = ?", (hospital_id,)).fetchone()
            if not hosp:
                return self._send_error("Selected hospital does not exist.", HTTPStatus.NOT_FOUND)

            existing = conn.execute(
                "SELECT id FROM inventory WHERE hospital_id = ? AND LOWER(medicine_name) = LOWER(?)",
                (hospital_id, medicine_name),
            ).fetchone()
            if existing:
                return self._send_error(
                    "This medicine already exists at the selected hospital. Edit or update its stock instead.",
                    HTTPStatus.CONFLICT,
                )

            today_str = date.today().isoformat()
            cur = conn.execute(
                """
                INSERT INTO inventory (hospital_id, medicine_name, category, unit, quantity, min_threshold, expiry_date, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (hospital_id, medicine_name, category, unit, quantity, min_threshold, expiry_date, today_str),
            )
            conn.commit()
            created = conn.execute(
                """
                SELECT i.*, h.name AS hospital_name, h.city AS hospital_city, h.distance_km
                FROM inventory i JOIN hospitals h ON h.id = i.hospital_id
                WHERE i.id = ?
                """,
                (cur.lastrowid,),
            ).fetchone()
            self._send_json({"item": serialize_inventory_row(created)}, HTTPStatus.CREATED)
        finally:
            conn.close()

    def _handle_update_inventory(self, item_id: int) -> None:
        data = self._read_json_body()
        if data is None:
            return

        medicine_name = str(data.get("medicine_name", "")).strip()
        category = str(data.get("category", "")).strip()
        unit = str(data.get("unit", "")).strip()
        expiry_date = str(data.get("expiry_date", "")).strip()

        if len(medicine_name) < 2:
            return self._send_error("Medicine name must be at least 2 characters.")
        if not category or not unit:
            return self._send_error("Category and unit are required.")
        if not is_valid_iso_date(expiry_date):
            return self._send_error("Expiry date must be a valid YYYY-MM-DD date.")

        try:
            quantity = int(data.get("quantity"))
            min_threshold = int(data.get("min_threshold"))
        except (TypeError, ValueError):
            return self._send_error("Quantity and minimum threshold must be valid numbers.")

        if quantity < 0 or min_threshold < 0:
            return self._send_error("Quantity and minimum threshold cannot be negative.")

        conn = get_connection()
        try:
            existing = conn.execute("SELECT id FROM inventory WHERE id = ?", (item_id,)).fetchone()
            if not existing:
                return self._send_error("Inventory item not found.", HTTPStatus.NOT_FOUND)

            conn.execute(
                """
                UPDATE inventory
                SET medicine_name = ?, category = ?, unit = ?, quantity = ?, min_threshold = ?, expiry_date = ?, updated_at = ?
                WHERE id = ?
                """,
                (medicine_name, category, unit, quantity, min_threshold, expiry_date, date.today().isoformat(), item_id),
            )
            conn.commit()
            updated = conn.execute(
                """
                SELECT i.*, h.name AS hospital_name, h.city AS hospital_city, h.distance_km
                FROM inventory i JOIN hospitals h ON h.id = i.hospital_id
                WHERE i.id = ?
                """,
                (item_id,),
            ).fetchone()
            self._send_json({"item": serialize_inventory_row(updated)})
        finally:
            conn.close()

    def _handle_patch_stock(self, item_id: int) -> None:
        data = self._read_json_body()
        if data is None:
            return

        conn = get_connection()
        try:
            row = conn.execute("SELECT * FROM inventory WHERE id = ?", (item_id,)).fetchone()
            if not row:
                return self._send_error("Inventory item not found.", HTTPStatus.NOT_FOUND)

            if "delta" in data:
                try:
                    delta = int(data["delta"])
                except (TypeError, ValueError):
                    return self._send_error("Stock delta must be an integer.")
                new_qty = row["quantity"] + delta
            elif "quantity" in data:
                try:
                    new_qty = int(data["quantity"])
                except (TypeError, ValueError):
                    return self._send_error("Quantity must be an integer.")
            else:
                return self._send_error("Provide 'delta' or 'quantity'.")

            if new_qty < 0:
                return self._send_error("Stock quantity cannot become negative.")

            conn.execute(
                "UPDATE inventory SET quantity = ?, updated_at = ? WHERE id = ?",
                (new_qty, date.today().isoformat(), item_id),
            )
            conn.commit()
            updated = conn.execute(
                """
                SELECT i.*, h.name AS hospital_name, h.city AS hospital_city, h.distance_km
                FROM inventory i JOIN hospitals h ON h.id = i.hospital_id
                WHERE i.id = ?
                """,
                (item_id,),
            ).fetchone()
            self._send_json({"item": serialize_inventory_row(updated)})
        finally:
            conn.close()

    def _handle_delete_inventory(self, item_id: int) -> None:
        conn = get_connection()
        try:
            cur = conn.execute("DELETE FROM inventory WHERE id = ?", (item_id,))
            conn.commit()
            if cur.rowcount == 0:
                return self._send_error("Inventory item not found.", HTTPStatus.NOT_FOUND)
            self._send_json({"deleted": True, "id": item_id})
        finally:
            conn.close()

    def _handle_search(self, qs: dict[str, list[str]]) -> None:
        q = qs.get("q", [""])[0].strip().lower()
        conn = get_connection()
        try:
            if q:
                rows = conn.execute(
                    """
                    SELECT i.*, h.name AS hospital_name, h.city AS hospital_city, h.distance_km, h.contact_phone
                    FROM inventory i
                    JOIN hospitals h ON h.id = i.hospital_id
                    WHERE LOWER(i.medicine_name) LIKE ? OR LOWER(i.category) LIKE ?
                    ORDER BY i.medicine_name ASC, (i.quantity - i.min_threshold) DESC, h.distance_km ASC
                    """,
                    (f"%{q}%", f"%{q}%"),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT i.*, h.name AS hospital_name, h.city AS hospital_city, h.distance_km, h.contact_phone
                    FROM inventory i
                    JOIN hospitals h ON h.id = i.hospital_id
                    ORDER BY i.medicine_name ASC, h.distance_km ASC
                    """
                ).fetchall()

            results = [serialize_inventory_row(r) for r in rows]
            self._send_json({"query": q, "results": results})
        finally:
            conn.close()

    def _handle_alerts(self) -> None:
        conn = get_connection()
        try:
            all_rows = [
                serialize_inventory_row(r)
                for r in conn.execute(
                    """
                    SELECT i.*, h.name AS hospital_name, h.city AS hospital_city, h.distance_km
                    FROM inventory i
                    JOIN hospitals h ON h.id = i.hospital_id
                    ORDER BY (i.quantity * 1.0 / MAX(1, i.min_threshold)) ASC
                    """
                ).fetchall()
            ]

            alerts = []
            for item in all_rows:
                if item["is_low_stock"] or item["stock_status"] == "Expiring Soon":
                    # Find nearby hospitals with surplus of the same medicine
                    donors = [
                        {
                            "hospital_id": other["hospital_id"],
                            "hospital_name": other["hospital_name"],
                            "available_surplus": other["surplus"],
                            "quantity": other["quantity"],
                            "distance_km": other["distance_km"],
                        }
                        for other in all_rows
                        if other["medicine_name"].lower() == item["medicine_name"].lower()
                        and other["hospital_id"] != item["hospital_id"]
                        and other["surplus"] > 0
                    ]
                    donors.sort(key=lambda d: (-d["available_surplus"], d["distance_km"]))
                    item["suggested_donors"] = donors
                    item["deficit"] = max(0, item["min_threshold"] - item["quantity"])
                    alerts.append(item)

            self._send_json({"alerts": alerts})
        finally:
            conn.close()

    def _handle_get_transfers(self) -> None:
        conn = get_connection()
        try:
            rows = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT t.*,
                           fh.name AS from_hospital_name,
                           th.name AS to_hospital_name,
                           COALESCE(inv.quantity, 0) AS source_current_stock
                    FROM transfer_requests t
                    JOIN hospitals fh ON fh.id = t.from_hospital_id
                    JOIN hospitals th ON th.id = t.to_hospital_id
                    LEFT JOIN inventory inv
                      ON inv.hospital_id = t.from_hospital_id
                     AND LOWER(inv.medicine_name) = LOWER(t.medicine_name)
                    ORDER BY
                      CASE t.status WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END,
                      t.id DESC
                    """
                ).fetchall()
            ]
            self._send_json({"transfers": rows})
        finally:
            conn.close()

    def _handle_create_transfer(self) -> None:
        data = self._read_json_body()
        if data is None:
            return

        medicine_name = str(data.get("medicine_name", "")).strip()
        urgency = str(data.get("urgency", "normal")).strip().lower()
        notes = str(data.get("notes", "")).strip()

        if len(medicine_name) < 2:
            return self._send_error("Medicine name is required.")
        if urgency not in ("normal", "urgent", "critical"):
            return self._send_error("Urgency must be normal, urgent, or critical.")

        try:
            from_id = int(data.get("from_hospital_id"))
            to_id = int(data.get("to_hospital_id"))
            qty = int(data.get("quantity"))
        except (TypeError, ValueError):
            return self._send_error("Hospitals and quantity must be valid numbers.")

        if from_id == to_id:
            return self._send_error("Source and destination hospitals must be different.")
        if qty <= 0:
            return self._send_error("Transfer quantity must be greater than 0.")

        conn = get_connection()
        try:
            source_inv = conn.execute(
                """
                SELECT i.*, h.name AS hospital_name
                FROM inventory i JOIN hospitals h ON h.id = i.hospital_id
                WHERE i.hospital_id = ? AND LOWER(i.medicine_name) = LOWER(?)
                """,
                (from_id, medicine_name),
            ).fetchone()
            if not source_inv:
                return self._send_error(
                    "Source hospital does not carry this medicine in its inventory.",
                    HTTPStatus.BAD_REQUEST,
                )
            if source_inv["quantity"] < qty:
                return self._send_error(
                    f"Source hospital only has {source_inv['quantity']} {source_inv['unit']} available.",
                    HTTPStatus.BAD_REQUEST,
                )

            dest_hosp = conn.execute("SELECT id FROM hospitals WHERE id = ?", (to_id,)).fetchone()
            if not dest_hosp:
                return self._send_error("Destination hospital not found.", HTTPStatus.NOT_FOUND)

            cur = conn.execute(
                """
                INSERT INTO transfer_requests
                    (medicine_name, from_hospital_id, to_hospital_id, quantity, status, urgency, notes, created_at)
                VALUES (?, ?, ?, ?, 'pending', ?, ?, ?)
                """,
                (source_inv["medicine_name"], from_id, to_id, qty, urgency, notes, date.today().isoformat()),
            )
            conn.commit()
            created = conn.execute(
                """
                SELECT t.*, fh.name AS from_hospital_name, th.name AS to_hospital_name
                FROM transfer_requests t
                JOIN hospitals fh ON fh.id = t.from_hospital_id
                JOIN hospitals th ON th.id = t.to_hospital_id
                WHERE t.id = ?
                """,
                (cur.lastrowid,),
            ).fetchone()
            self._send_json({"transfer": dict(created)}, HTTPStatus.CREATED)
        finally:
            conn.close()

    def _handle_resolve_transfer(self, transfer_id: int) -> None:
        data = self._read_json_body()
        if data is None:
            return

        new_status = str(data.get("status", "")).strip().lower()
        if new_status not in ("approved", "rejected"):
            return self._send_error("Status must be 'approved' or 'rejected'.")

        conn = get_connection()
        try:
            req = conn.execute(
                "SELECT * FROM transfer_requests WHERE id = ?", (transfer_id,)
            ).fetchone()
            if not req:
                return self._send_error("Transfer request not found.", HTTPStatus.NOT_FOUND)
            if req["status"] != "pending":
                return self._send_error(
                    f"Transfer request is already {req['status']}.", HTTPStatus.CONFLICT
                )

            today_str = date.today().isoformat()
            if new_status == "approved":
                src = conn.execute(
                    "SELECT * FROM inventory WHERE hospital_id = ? AND LOWER(medicine_name) = LOWER(?)",
                    (req["from_hospital_id"], req["medicine_name"]),
                ).fetchone()
                if not src or src["quantity"] < req["quantity"]:
                    avail = src["quantity"] if src else 0
                    return self._send_error(
                        f"Cannot approve: source hospital only has {avail} units remaining.",
                        HTTPStatus.CONFLICT,
                    )

                # Deduct from source hospital
                conn.execute(
                    "UPDATE inventory SET quantity = quantity - ?, updated_at = ? WHERE id = ?",
                    (req["quantity"], today_str, src["id"]),
                )

                # Add to destination hospital (create record if absent)
                dst = conn.execute(
                    "SELECT * FROM inventory WHERE hospital_id = ? AND LOWER(medicine_name) = LOWER(?)",
                    (req["to_hospital_id"], req["medicine_name"]),
                ).fetchone()
                if dst:
                    conn.execute(
                        "UPDATE inventory SET quantity = quantity + ?, updated_at = ? WHERE id = ?",
                        (req["quantity"], today_str, dst["id"]),
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO inventory
                            (hospital_id, medicine_name, category, unit, quantity, min_threshold, expiry_date, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            req["to_hospital_id"],
                            src["medicine_name"],
                            src["category"],
                            src["unit"],
                            req["quantity"],
                            max(20, req["quantity"]),
                            src["expiry_date"],
                            today_str,
                        ),
                    )

            conn.execute(
                "UPDATE transfer_requests SET status = ?, resolved_at = ? WHERE id = ?",
                (new_status, today_str, transfer_id),
            )
            conn.commit()
            updated = conn.execute(
                """
                SELECT t.*, fh.name AS from_hospital_name, th.name AS to_hospital_name
                FROM transfer_requests t
                JOIN hospitals fh ON fh.id = t.from_hospital_id
                JOIN hospitals th ON th.id = t.to_hospital_id
                WHERE t.id = ?
                """,
                (transfer_id,),
            ).fetchone()
            self._send_json({"transfer": dict(updated)})
        finally:
            conn.close()

    def _handle_get_forecast(self, qs: dict[str, list[str]]) -> None:
        inv_id_str = qs.get("inventory_id", [""])[0].strip()
        conn = get_connection()
        try:
            sql = """
                SELECT i.*, h.name AS hospital_name
                FROM inventory i
                JOIN hospitals h ON h.id = i.hospital_id
            """
            params: list[Any] = []
            if inv_id_str.isdigit():
                sql += " WHERE i.id = ?"
                params.append(int(inv_id_str))
            inv_rows = conn.execute(sql, params).fetchall()

            forecasts = []
            for inv in inv_rows:
                hist = conn.execute(
                    """
                    SELECT usage_date, units_used
                    FROM consumption_history
                    WHERE hospital_id = ? AND LOWER(medicine_name) = LOWER(?)
                    ORDER BY usage_date ASC
                    """,
                    (inv["hospital_id"], inv["medicine_name"]),
                ).fetchall()
                fc = compute_forecast(
                    inv["quantity"],
                    inv["min_threshold"],
                    inv["unit"],
                    [dict(h) for h in hist],
                )
                forecasts.append(
                    {
                        "inventory_id": inv["id"],
                        "hospital_id": inv["hospital_id"],
                        "hospital_name": inv["hospital_name"],
                        "medicine_name": inv["medicine_name"],
                        "category": inv["category"],
                        "unit": inv["unit"],
                        "current_quantity": inv["quantity"],
                        "min_threshold": inv["min_threshold"],
                        **fc,
                    }
                )

            # Prioritize items with history and fewest days until stockout
            forecasts.sort(key=lambda x: (0 if x["history_days"] > 0 else 1, x["days_until_stockout"]))
            self._send_json({"forecasts": forecasts})
        finally:
            conn.close()

    def _handle_log_consumption(self) -> None:
        data = self._read_json_body()
        if data is None:
            return
        try:
            inventory_id = int(data.get("inventory_id"))
            units_used = int(data.get("units_used"))
        except (TypeError, ValueError):
            return self._send_error("Inventory item and units_used must be valid integers.")

        if units_used <= 0:
            return self._send_error("Units used must be greater than 0.")

        conn = get_connection()
        try:
            inv = conn.execute("SELECT * FROM inventory WHERE id = ?", (inventory_id,)).fetchone()
            if not inv:
                return self._send_error("Inventory item not found.", HTTPStatus.NOT_FOUND)

            today_str = date.today().isoformat()
            conn.execute(
                """
                INSERT INTO consumption_history (hospital_id, medicine_name, usage_date, units_used)
                VALUES (?, ?, ?, ?)
                """,
                (inv["hospital_id"], inv["medicine_name"], today_str, units_used),
            )
            new_qty = max(0, inv["quantity"] - units_used)
            conn.execute(
                "UPDATE inventory SET quantity = ?, updated_at = ? WHERE id = ?",
                (new_qty, today_str, inventory_id),
            )
            conn.commit()
            self._send_json({"logged": True, "new_quantity": new_qty}, HTTPStatus.CREATED)
        finally:
            conn.close()


def run_server() -> None:
    init_db()
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8080"))
    server = ThreadingHTTPServer((host, port), MediBridgeHandler)
    print(f"MediBridge AI running at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down MediBridge AI server...")
        server.server_close()


if __name__ == "__main__":
    run_server()
