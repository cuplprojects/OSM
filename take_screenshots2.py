"""
Advanced screenshot capture with full API mocking via Playwright route interception.
Captures all web app pages with realistic mock data injected.
Also captures desktop app UI by launching main.py with a special patched mode.
"""

import os, sys, json, time, threading, http.server, socketserver
from pathlib import Path

SCREENSHOT_DIR = Path("s:/osmtest/screenshots")
SCREENSHOT_DIR.mkdir(exist_ok=True)

DIST_DIR = Path("s:/osmtest/OnScreenMarking/UI/dist")
PORT = 8746

# ─── Static server ────────────────────────────────────────────────────────────
class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(DIST_DIR), **kw)
    def log_message(self, *a): pass

threading.Thread(target=lambda: socketserver.TCPServer(("127.0.0.1", PORT), QuietHandler).serve_forever(), daemon=True).start()
time.sleep(1)
print(f"Serving at http://127.0.0.1:{PORT}")

# ─── Mock API responses ────────────────────────────────────────────────────────
MOCK_USER = {
    "id": 1, "email": "admin@osm.gov.in", "name": "Admin User",
    "userType": "admin", "userName": "admin",
    "permissions": ["*"],
    "universityId": 1, "universityName": "Central University"
}

MOCK_STATS = {
    "totalUniversities": 12, "totalUsers": 847, "totalProjects": 34,
    "totalScripts": 15420, "completedScripts": 11832, "unassignedScripts": 1247
}

MOCK_UNIVERSITIES = {
    "success": True,
    "data": [
        {"id": 1, "name": "Central University of Technology", "code": "CUT", "totalProjects": 8, "totalUsers": 142},
        {"id": 2, "name": "State Engineering College", "code": "SEC", "totalProjects": 5, "totalUsers": 98},
        {"id": 3, "name": "Medical Sciences University", "code": "MSU", "totalProjects": 6, "totalUsers": 76},
        {"id": 4, "name": "Commerce & Arts College", "code": "CAC", "totalProjects": 4, "totalUsers": 54},
        {"id": 5, "name": "Law & Social Sciences Inst.", "code": "LSI", "totalProjects": 3, "totalUsers": 41},
    ],
    "totalCount": 12, "totalPages": 3, "page": 1, "pageSize": 10
}

MOCK_SCRIPTS = {
    "success": True,
    "data": [
        {"id": 1, "rollNumber": "2024-CSE-001", "studentName": "Rahul Kumar", "subject": "Data Structures", "status": "Assigned", "examinerName": "Dr. A. Sharma", "marksAwarded": None},
        {"id": 2, "rollNumber": "2024-CSE-002", "studentName": "Priya Singh", "subject": "Data Structures", "status": "Evaluated", "examinerName": "Dr. A. Sharma", "marksAwarded": 78},
        {"id": 3, "rollNumber": "2024-CSE-003", "studentName": "Amit Patel", "subject": "Data Structures", "status": "Uploaded", "examinerName": None, "marksAwarded": None},
        {"id": 4, "rollNumber": "2024-CSE-004", "studentName": "Sunita Rao", "subject": "Algorithms", "status": "Assigned", "examinerName": "Prof. R. Verma", "marksAwarded": None},
        {"id": 5, "rollNumber": "2024-CSE-005", "studentName": "Vikram Nair", "subject": "Algorithms", "status": "Evaluated", "examinerName": "Prof. R. Verma", "marksAwarded": 85},
        {"id": 6, "rollNumber": "2024-CSE-006", "studentName": "Deepa Joshi", "subject": "DBMS", "status": "Pending", "examinerName": None, "marksAwarded": None},
        {"id": 7, "rollNumber": "2024-CSE-007", "studentName": "Rohit Gupta", "subject": "DBMS", "status": "Assigned", "examinerName": "Dr. P. Mehta", "marksAwarded": None},
        {"id": 8, "rollNumber": "2024-CSE-008", "studentName": "Anita Sharma", "subject": "OS", "status": "Evaluated", "examinerName": "Dr. P. Mehta", "marksAwarded": 72},
    ],
    "totalCount": 15420, "totalPages": 1928, "page": 1, "pageSize": 8
}

MOCK_ALLOCATION = {
    "success": True,
    "data": [
        {"examinerId": 1, "examinerName": "Dr. A. Sharma", "subject": "Data Structures", "totalAssigned": 48, "evaluated": 32, "pending": 16},
        {"examinerId": 2, "examinerName": "Prof. R. Verma", "subject": "Algorithms", "totalAssigned": 35, "evaluated": 35, "pending": 0},
        {"examinerId": 3, "examinerName": "Dr. P. Mehta", "subject": "DBMS", "totalAssigned": 52, "evaluated": 10, "pending": 42},
        {"examinerId": 4, "examinerName": "Prof. S. Das", "subject": "Biology", "totalAssigned": 29, "evaluated": 29, "pending": 0},
        {"examinerId": 5, "examinerName": "Dr. K. Iyer", "subject": "English", "totalAssigned": 41, "evaluated": 20, "pending": 21},
    ],
    "totalCount": 24, "totalPages": 1, "page": 1
}

MOCK_PROJECTS = {
    "success": True,
    "data": [
        {"id": 1, "name": "B.Tech CSE Sem-7 2024", "subjectCount": 8, "totalScripts": 1240, "uploadedScripts": 1240, "assignedScripts": 980, "evaluatedScripts": 720, "status": "Active"},
        {"id": 2, "name": "M.Sc Physics 2024", "subjectCount": 5, "totalScripts": 480, "uploadedScripts": 460, "assignedScripts": 460, "evaluatedScripts": 460, "status": "Completed"},
        {"id": 3, "name": "B.Com Final Year 2024", "subjectCount": 6, "totalScripts": 820, "uploadedScripts": 650, "assignedScripts": 500, "evaluatedScripts": 200, "status": "Active"},
        {"id": 4, "name": "MBA Sem-4 2024", "subjectCount": 4, "totalScripts": 340, "uploadedScripts": 200, "assignedScripts": 150, "evaluatedScripts": 80, "status": "Active"},
    ],
    "totalCount": 34, "totalPages": 2
}

MOCK_USERS_ME = MOCK_USER

MOCK_PERMISSIONS = {"success": True, "data": ["*"]}

def get_mock_response(url: str):
    """Return (status, body) for intercepted API calls."""
    path = url.split("/api")[-1].split("?")[0].rstrip("/")
    
    if "/users/me" in path:
        return 200, MOCK_USERS_ME
    if "/role/my-permissions" in path:
        return 200, MOCK_PERMISSIONS
    if "/stats" in path or "/dashboard" in path:
        return 200, {"success": True, "data": MOCK_STATS}
    if "/universities" in path:
        return 200, MOCK_UNIVERSITIES
    if "/scripts" in path:
        return 200, MOCK_SCRIPTS
    if "/allocation" in path:
        return 200, MOCK_ALLOCATION
    if "/project" in path:
        return 200, MOCK_PROJECTS
    if "/papers" in path:
        return 200, {"success": True, "data": [], "totalCount": 0}
    if "/users" in path:
        return 200, {"success": True, "data": [], "totalCount": 0}
    if "/subjects" in path:
        return 200, {"success": True, "data": [], "totalCount": 0}
    if "/sections" in path:
        return 200, {"success": True, "data": [], "totalCount": 0}
    if "/marking" in path:
        return 200, {"success": True, "data": {"status": "Assigned", "marks": None, "sections": []}}

    return 200, {"success": True, "data": [], "totalCount": 0, "message": "OK"}


# ─── Playwright capture ────────────────────────────────────────────────────────
from playwright.sync_api import sync_playwright, Route

BASE_URL = f"http://127.0.0.1:{PORT}"

CAPTURE_PLAN = [
    {
        "name": "web_01_login",
        "url": f"{BASE_URL}/",
        "needs_auth": False,
        "wait_ms": 2000,
        "desc": "Login Page",
        "scroll_y": 0,
    },
    {
        "name": "web_02_admin_dashboard",
        "url": f"{BASE_URL}/#/admin/dashboard",
        "needs_auth": True,
        "wait_ms": 3000,
        "desc": "Admin Dashboard",
    },
    {
        "name": "web_03_scripts",
        "url": f"{BASE_URL}/#/admin/scripts",
        "needs_auth": True,
        "wait_ms": 3000,
        "desc": "Scripts / Answer Booklets Management",
    },
    {
        "name": "web_04_allocation",
        "url": f"{BASE_URL}/#/admin/allocation",
        "needs_auth": True,
        "wait_ms": 3000,
        "desc": "Script Allocation to Examiners",
    },
    {
        "name": "web_05_project_dashboard",
        "url": f"{BASE_URL}/#/project/1",
        "needs_auth": True,
        "wait_ms": 3000,
        "desc": "Project Dashboard",
    },
    {
        "name": "web_06_users",
        "url": f"{BASE_URL}/#/admin/users",
        "needs_auth": True,
        "wait_ms": 2500,
        "desc": "User Management",
    },
]

def intercept_api(route: Route):
    url = route.request.url
    if "/api/" in url:
        status, body = get_mock_response(url)
        route.fulfill(
            status=status,
            content_type="application/json",
            body=json.dumps(body)
        )
    else:
        route.continue_()

screenshots = {}

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, args=["--disable-web-security"])
    
    for plan in CAPTURE_PLAN:
        try:
            context = browser.new_context(
                viewport={"width": 1440, "height": 900},
                device_scale_factor=1.5,
            )
            pg = context.new_page()
            
            # Intercept API calls
            pg.route("**/api/**", intercept_api)
            
            print(f"  Capturing: {plan['name']}")
            pg.goto(plan["url"], wait_until="domcontentloaded", timeout=20000)
            pg.wait_for_timeout(plan.get("wait_ms", 2000))
            
            # Additional wait for any network calls
            try:
                pg.wait_for_load_state("networkidle", timeout=5000)
            except Exception:
                pass
            pg.wait_for_timeout(1000)
            
            out = SCREENSHOT_DIR / f"{plan['name']}.png"
            pg.screenshot(path=str(out), full_page=False)
            screenshots[plan["name"]] = str(out)
            size = out.stat().st_size
            print(f"    Saved: {out.name}  ({size:,} bytes)")
            context.close()
        except Exception as e:
            print(f"    ERROR: {plan['name']}: {e}")
            try: context.close()
            except: pass
    
    browser.close()

print(f"\nDone. {len(screenshots)} screenshots captured:")
for k,v in screenshots.items():
    print(f"  {k}: {Path(v).stat().st_size:,} bytes")
