"""End-to-end API workflow tests for MediBridge AI."""

import json
import os
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import db
from app import MediBridgeHandler

TEST_ADMIN_TOKEN = "test-only-medi-bridge-token"


def request_json(base_url: str, method: str, path: str, body: dict | None = None, authorized: bool = True):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if data else {}
    if authorized:
        headers["Authorization"] = f"Bearer {TEST_ADMIN_TOKEN}"

    req = urllib.request.Request(
        f"{base_url}{path}",
        data=data,
        method=method,
        headers=headers,
    )
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def run_tests():
    # Use a dedicated test database file so medibridge.db stays clean
    test_db = db.DB_PATH.parent / "test_medibridge.db"
    if test_db.exists():
        test_db.unlink()
    db.DB_PATH = test_db
    db.init_db()

    previous_admin_token = os.environ.get("ADMIN_API_TOKEN")
    os.environ["ADMIN_API_TOKEN"] = TEST_ADMIN_TOKEN
    server = ThreadingHTTPServer(("127.0.0.1", 0), MediBridgeHandler)
    port = server.server_address[1]
    base_url = f"http://127.0.0.1:{port}"
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()

    try:
        # Security: public reads work, but unauthenticated writes are rejected.
        st, _ = request_json(base_url, "GET", "/api/dashboard", authorized=False)
        assert st == 200
        st, _ = request_json(
            base_url, "POST", "/api/inventory",
            {"hospital_id": 1, "medicine_name": "Test Medicine"},
            authorized=False,
        )
        assert st == 401, f"Expected 401 for unauthenticated write, got {st}"

        # 1. Dashboard KPIs
        st, dash = request_json(base_url, "GET", "/api/dashboard")
        assert st == 200, dash
        assert dash["kpis"]["connected_hospitals"] == 4
        assert dash["kpis"]["low_stock_medicines"] >= 4
        assert dash["kpis"]["pending_requests"] == 2

        # 2. Inventory add, validation, edit, stock adjust, delete
        st, bad = request_json(
            base_url,
            "POST",
            "/api/inventory",
            {"hospital_id": 1, "medicine_name": "A", "quantity": -5, "min_threshold": 10, "expiry_date": "2027-01-01"},
        )
        assert st == 400, "Should reject invalid medicine name/negative qty"

        st, created = request_json(
            base_url,
            "POST",
            "/api/inventory",
            {
                "hospital_id": 1,
                "medicine_name": "Azithromycin 250mg",
                "category": "Antibiotic",
                "unit": "tablets",
                "quantity": 100,
                "min_threshold": 40,
                "expiry_date": "2027-06-30",
            },
        )
        assert st == 201, created
        item_id = created["item"]["id"]

        st, patched = request_json(base_url, "PATCH", f"/api/inventory/{item_id}/stock", {"delta": -70})
        assert st == 200 and patched["item"]["quantity"] == 30
        assert patched["item"]["stock_status"] == "Low Stock"

        st, updated = request_json(
            base_url,
            "PUT",
            f"/api/inventory/{item_id}",
            {
                "medicine_name": "Azithromycin 250mg",
                "category": "Antibiotic",
                "unit": "tablets",
                "quantity": 120,
                "min_threshold": 40,
                "expiry_date": "2027-06-30",
            },
        )
        assert st == 200 and updated["item"]["stock_status"] == "In Stock"

        st, deleted = request_json(base_url, "DELETE", f"/api/inventory/{item_id}")
        assert st == 200 and deleted["deleted"] is True

        # 3. Search & Alerts
        st, search = request_json(base_url, "GET", "/api/search?q=Amoxicillin")
        assert st == 200 and len(search["results"]) == 3

        st, alerts = request_json(base_url, "GET", "/api/alerts")
        assert st == 200 and len(alerts["alerts"]) >= 4
        assert any(a["suggested_donors"] for a in alerts["alerts"])

        # 4. Transfer request creation & approval atomic stock movement
        st, bad_tr = request_json(
            base_url,
            "POST",
            "/api/transfers",
            {"medicine_name": "Amoxicillin 500mg", "from_hospital_id": 1, "to_hospital_id": 1, "quantity": 10},
        )
        assert st == 400

        st, tr = request_json(
            base_url,
            "POST",
            "/api/transfers",
            {
                "medicine_name": "Amoxicillin 500mg",
                "from_hospital_id": 2,
                "to_hospital_id": 1,
                "quantity": 50,
                "urgency": "urgent",
                "notes": "Test transfer",
            },
        )
        assert st == 201, tr
        tr_id = tr["transfer"]["id"]

        st, approved = request_json(base_url, "PATCH", f"/api/transfers/{tr_id}", {"status": "approved"})
        assert st == 200 and approved["transfer"]["status"] == "approved"

        # Verify stock moved (Metro General started with 45 -> now 95)
        st, search_after = request_json(base_url, "GET", "/api/search?q=Amoxicillin")
        metro = [r for r in search_after["results"] if r["hospital_id"] == 1][0]
        assert metro["quantity"] == 95, f"Expected 95, got {metro['quantity']}"

        # 5. Forecasting & live usage logging
        st, fc = request_json(base_url, "GET", "/api/forecast")
        assert st == 200 and len(fc["forecasts"]) > 0
        first_fc = fc["forecasts"][0]
        assert "explanation" in first_fc and first_fc["projected_daily_rate"] > 0

        st, logged = request_json(
            base_url, "POST", "/api/forecast/log", {"inventory_id": first_fc["inventory_id"], "units_used": 5}
        )
        assert st == 201 and logged["logged"] is True

        # 6. Static HTML served
        with urllib.request.urlopen(f"{base_url}/") as resp:
            html = resp.read().decode("utf-8")
            assert resp.status == 200 and "MediBridge AI" in html

        print("ALL_WORKFLOW_TESTS_PASSED")
    finally:
        server.shutdown()
        server.server_close()
        if test_db.exists():
            test_db.unlink()
        if previous_admin_token is None:
            os.environ.pop("ADMIN_API_TOKEN", None)
        else:
            os.environ["ADMIN_API_TOKEN"] = previous_admin_token


if __name__ == "__main__":
    run_tests()
