"""
Advanced: Intercept ALL API calls + set auth cookie BEFORE navigation.
Renders the React SPA with full authenticated state.
"""
import os, sys, json, time, threading, http.server, socketserver
from pathlib import Path

SCREENSHOT_DIR = Path("s:/osmtest/screenshots")
SCREENSHOT_DIR.mkdir(exist_ok=True)
DIST_DIR = Path("s:/osmtest/OnScreenMarking/UI/dist")
PORT = 8747

class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw): super().__init__(*a, directory=str(DIST_DIR), **kw)
    def log_message(self, *a): pass

threading.Thread(target=lambda: socketserver.TCPServer(("127.0.0.1", PORT), QuietHandler).serve_forever(), daemon=True).start()
time.sleep(1)

MOCK_DATA = {
    "/api/users/me": {
        "id": 1, "email": "admin@osm.gov.in", "name": "Admin User",
        "userType": "admin", "userName": "Admin",
        "permissions": ["*"], "universityId": 1
    },
    "/api/role/my-permissions": {"success": True, "data": ["view_all","edit_all","assign_scripts","manage_users","view_reports"]},
    "/api/stats": {"success": True, "data": {
        "totalUniversities": 12, "totalUsers": 847, "totalProjects": 34,
        "totalScripts": 15420, "completedScripts": 11832, "unassignedScripts": 1247
    }},
    "/api/universities": {"success": True, "data": [
        {"id":1,"name":"Central University of Technology","code":"CUT","totalProjects":8,"totalUsers":142,"status":"Active"},
        {"id":2,"name":"State Engineering College","code":"SEC","totalProjects":5,"totalUsers":98,"status":"Active"},
        {"id":3,"name":"Medical Sciences University","code":"MSU","totalProjects":6,"totalUsers":76,"status":"Active"},
        {"id":4,"name":"Commerce & Arts College","code":"CAC","totalProjects":4,"totalUsers":54,"status":"Active"},
        {"id":5,"name":"Law & Social Sciences Inst.","code":"LSI","totalProjects":3,"totalUsers":41,"status":"Active"},
    ], "totalCount":12,"totalPages":3,"page":1,"pageSize":10},
    "/api/scripts": {"success": True, "data": [
        {"id":1,"rollNumber":"2024-CSE-001","studentName":"Rahul Kumar","subject":"Data Structures","status":"Assigned","examinerName":"Dr. A. Sharma","marksAwarded":None,"batchId":"B-2024-01"},
        {"id":2,"rollNumber":"2024-CSE-002","studentName":"Priya Singh","subject":"Data Structures","status":"Evaluated","examinerName":"Dr. A. Sharma","marksAwarded":78,"batchId":"B-2024-01"},
        {"id":3,"rollNumber":"2024-CSE-003","studentName":"Amit Patel","subject":"Data Structures","status":"Uploaded","examinerName":None,"marksAwarded":None,"batchId":"B-2024-01"},
        {"id":4,"rollNumber":"2024-CSE-004","studentName":"Sunita Rao","subject":"Algorithms","status":"Assigned","examinerName":"Prof. R. Verma","marksAwarded":None,"batchId":"B-2024-02"},
        {"id":5,"rollNumber":"2024-CSE-005","studentName":"Vikram Nair","subject":"Algorithms","status":"Evaluated","examinerName":"Prof. R. Verma","marksAwarded":85,"batchId":"B-2024-02"},
        {"id":6,"rollNumber":"2024-CSE-006","studentName":"Deepa Joshi","subject":"DBMS","status":"Pending","examinerName":None,"marksAwarded":None,"batchId":"B-2024-03"},
        {"id":7,"rollNumber":"2024-CSE-007","studentName":"Rohit Gupta","subject":"DBMS","status":"Assigned","examinerName":"Dr. P. Mehta","marksAwarded":None,"batchId":"B-2024-03"},
        {"id":8,"rollNumber":"2024-CSE-008","studentName":"Anita Sharma","subject":"OS","status":"Evaluated","examinerName":"Dr. P. Mehta","marksAwarded":72,"batchId":"B-2024-04"},
    ],"totalCount":15420,"totalPages":1928,"page":1,"pageSize":8},
    "/api/projects": {"success": True, "data": [
        {"id":1,"name":"B.Tech CSE Sem-7 2024","subjectCount":8,"totalScripts":1240,"uploadedScripts":1240,"assignedScripts":980,"evaluatedScripts":720,"status":"Active","university":"Central University"},
        {"id":2,"name":"M.Sc Physics 2024","subjectCount":5,"totalScripts":480,"uploadedScripts":460,"assignedScripts":460,"evaluatedScripts":460,"status":"Completed","university":"State Engineering College"},
        {"id":3,"name":"B.Com Final Year 2024","subjectCount":6,"totalScripts":820,"uploadedScripts":650,"assignedScripts":500,"evaluatedScripts":200,"status":"Active","university":"Commerce & Arts College"},
    ],"totalCount":34,"totalPages":2,"page":1},
    "/api/users": {"success": True, "data": [
        {"id":1,"name":"Dr. A. Sharma","email":"sharma@osm.gov.in","userType":"examiner","status":"Active","universityName":"Central University"},
        {"id":2,"name":"Prof. R. Verma","email":"verma@osm.gov.in","userType":"examiner","status":"Active","universityName":"Central University"},
        {"id":3,"name":"Dr. P. Mehta","email":"mehta@osm.gov.in","userType":"examiner","status":"Active","universityName":"Central University"},
        {"id":4,"name":"Coordinator A","email":"coord@osm.gov.in","userType":"coordinator","status":"Active","universityName":"State Eng. College"},
    ],"totalCount":847,"totalPages":85,"page":1,"pageSize":10},
    "/api/allocation": {"success": True, "data": [
        {"examinerId":1,"examinerName":"Dr. A. Sharma","subject":"Data Structures","totalAssigned":48,"evaluated":32,"pending":16},
        {"examinerId":2,"examinerName":"Prof. R. Verma","subject":"Algorithms","totalAssigned":35,"evaluated":35,"pending":0},
        {"examinerId":3,"examinerName":"Dr. P. Mehta","subject":"DBMS","totalAssigned":52,"evaluated":10,"pending":42},
        {"examinerId":4,"examinerName":"Prof. S. Das","subject":"Biology","totalAssigned":29,"evaluated":29,"pending":0},
        {"examinerId":5,"examinerName":"Dr. K. Iyer","subject":"English","totalAssigned":41,"evaluated":20,"pending":21},
    ],"totalCount":24,"totalPages":1},
}

def mock_response(url: str):
    for key in MOCK_DATA:
        if key in url:
            return MOCK_DATA[key]
    return {"success": True, "data": [], "totalCount": 0}

from playwright.sync_api import sync_playwright

BASE = f"http://127.0.0.1:{PORT}"

PAGES = [
    {"name": "web_02_admin_dashboard",   "hash": "/admin/dashboard",  "wait": 4000},
    {"name": "web_03_scripts",           "hash": "/admin/scripts",    "wait": 3500},
    {"name": "web_04_allocation",        "hash": "/admin/allocation", "wait": 3500},
    {"name": "web_05_projects",          "hash": "/admin/projects",   "wait": 3500},
    {"name": "web_06_users",             "hash": "/admin/users",      "wait": 3000},
]

shots = {}

with sync_playwright() as p:
    # Create ONE browser and ONE persistent context (keeps cookies/session)
    browser = p.chromium.launch(headless=True, args=["--disable-web-security", "--no-sandbox"])
    context = browser.new_context(
        viewport={"width": 1440, "height": 900},
        device_scale_factor=1.5,
    )

    def handle_route(route):
        req = route.request
        url = req.url
        if "/api/" in url:
            data = mock_response(url)
            route.fulfill(status=200, content_type="application/json", body=json.dumps(data))
        else:
            route.continue_()

    context.route("**/api/**", handle_route)

    pg = context.new_page()

    # Step 1: load the app first (GET /)
    print("Loading app to initialize...")
    pg.goto(BASE + "/", wait_until="domcontentloaded", timeout=15000)
    pg.wait_for_timeout(2000)

    # Inject auth state into sessionStorage before router runs
    # so the AuthContext believes we're logged in
    pg.evaluate("""() => {
        sessionStorage.setItem('token', 'mock-admin-token-2024');
        sessionStorage.setItem('user', JSON.stringify({
            id: 1, email: 'admin@osm.gov.in', name: 'Admin User',
            userType: 'admin', userName: 'Admin',
            permissions: ['*'], universityId: 1
        }));
        sessionStorage.setItem('userType', 'admin');
        sessionStorage.setItem('userName', 'Admin User');
        sessionStorage.setItem('userId', '1');
        sessionStorage.setItem('userEmail', 'admin@osm.gov.in');
        localStorage.setItem('token', 'mock-admin-token-2024');
    }""")
    pg.wait_for_timeout(500)

    # Step 2: Take login screenshot first
    out = SCREENSHOT_DIR / "web_01_login.png"
    pg.screenshot(path=str(out))
    shots["web_01_login"] = str(out)
    print(f"  Login: {out.stat().st_size:,} bytes")

    # Step 3: Navigate to each internal page
    for plan in PAGES:
        try:
            url = f"{BASE}/#{plan['hash']}"
            print(f"  Navigating to: {plan['name']} -> {url}")
            pg.goto(url, wait_until="domcontentloaded", timeout=20000)

            # Re-inject auth (SPA may clear on navigation)
            pg.evaluate("""() => {
                sessionStorage.setItem('token', 'mock-admin-token-2024');
                localStorage.setItem('token', 'mock-admin-token-2024');
            }""")

            pg.wait_for_timeout(plan["wait"])

            out = SCREENSHOT_DIR / f"{plan['name']}.png"
            pg.screenshot(path=str(out))
            shots[plan["name"]] = str(out)
            size = out.stat().st_size
            print(f"    Saved: {out.name}  ({size:,} bytes)")
        except Exception as e:
            print(f"    ERROR: {e}")

    context.close()
    browser.close()

print(f"\nDone. {len(shots)} screenshots.")
for k,v in shots.items():
    print(f"  {k}: {Path(v).stat().st_size:,} bytes")
