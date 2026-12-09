MediBridge AI

Smart Medicine Inventory & Shortage Coordination Platform

1. Chosen Challenge Vertical

Healthcare Operations — Hospital Pharmacy and Medicine Supply Coordination.

2. Problem

Hospitals can run out of essential medicines while nearby healthcare facilities may have unused stock. Without a coordinated system, identifying available supplies and arranging transfers can take time.

3. Target Persona

Hospital administrators and pharmacy staff.

Their needs:

Monitor medicine inventory across facilities.

Identify low-stock and critical medicines.

Find available stock at other participating hospitals.

Request and coordinate medicine transfers.

Anticipate future shortages using consumption history.

4. Proposed Solution

MediBridge AI is a smart medicine inventory and shortage coordination MVP. It provides a shared dashboard to monitor stock, search availability across hospitals, identify shortages, manage transfer requests and estimate future medicine demand.

5. How the Solution Works

Inventory Management: Staff can add, edit, update and monitor medicine stock.

Medicine Search: Users search for a medicine and view its availability across participating hospitals, including available quantities and surplus stock.

Shortage Alerts: The system identifies medicines below their minimum stock threshold and highlights medicines approaching expiry.

Transfer Coordination: A hospital can request medicine from another facility. Requests can be pending, approved or rejected. Approving a transfer updates the donor and recipient inventory.

Smart Demand Forecasting: The system analyses historical consumption to estimate future demand, days until stockout and suggested reorder quantities.

6. Decision-Making Logic

Stock status is determined using available quantity and minimum stock thresholds.

Shortage alerts are generated when stock falls below the configured threshold.

Potential donor facilities are identified using available stock and surplus quantities.

Forecasting uses a weighted moving average: 60% recent 7-day average + 40% 14-day average, adjusted using the 7-day trend.

Forecast results include explanations so users can understand the estimates.

This is transparent rule-based forecasting, not a trained machine-learning model or external AI API.

7. Technology Stack

Backend: Python 3 and ThreadingHTTPServer

Database: SQLite

Frontend: HTML5, CSS3 and JavaScript

Charts: Inline SVG

The application uses Python's standard library and does not require external packages.

8. How to Run

Requirements: Python 3.

From the project directory:

python3 app.py

Open this address in your browser:

http://127.0.0.1:8080

9. Testing

Run the workflow test script:

python3 test_workflows.py

The main workflows to verify include inventory updates, medicine search, transfer requests and forecasting.

10. Assumptions and Limitations

All hospital names, medicine records and consumption histories are fictional demonstration data.

The MVP assumes participating hospitals share and maintain accurate inventory information.

No live hospital ERP, pharmacy or external inventory systems are connected.

The current version does not include user authentication or role-based access control.

Forecasting is rule-based and depends on the quality of historical consumption data.

It is a coordination and inventory-support tool, not a clinical decision-making system.

Real medicine transfers require authorised staff, stock verification and compliance with applicable healthcare regulations.

11. Responsible Use and Future Scope

Future improvements could include secure authentication, role-based permissions, verified hospital integrations, real-time inventory synchronisation and more advanced forecasting.

No real patient information is used or required.

Built as a hackathon MVP: MediBridge AI.