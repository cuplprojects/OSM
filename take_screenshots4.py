"""
Fix web screenshots - use direct URL navigation + wait for page-specific elements
"""
import os, json, time, threading, http.server, socketserver
from pathlib import Path

SCREENSHOT_DIR = Path("s:/osmtest/screenshots")
DIST_DIR = Path("s:/osmtest/OnScreenMarking/UI/dist")
PORT = 8749

class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw): super().__init__(*a, directory=str(DIST_DIR), **kw)
    def log_message(self, *a): pass

threading.Thread(target=lambda: socketserver.TCPServer(("127.0.0.1", PORT), QuietHandler).serve_forever(), daemon=True).start()
time.sleep(1)

MOCK_ME = {"id":1,"email":"admin@osm.gov.in","name":"Admin User","userType":"admin","userName":"Admin","permissions":["*"],"universityId":1}

def mock_resp(url):
    u = url.lower()
    if "users/me" in u: return MOCK_ME
    if "my-permissions" in u: return {"success":True,"data":["*"]}
    if "stats" in u: return {"success":True,"data":{"totalUniversities":12,"totalUsers":847,"totalProjects":34,"totalScripts":15420,"completedScripts":11832}}
    if "universities" in u: return {"success":True,"data":[
        {"id":1,"name":"Central University of Technology","code":"CUT","totalProjects":8,"totalUsers":142},
        {"id":2,"name":"State Engineering College","code":"SEC","totalProjects":5,"totalUsers":98},
        {"id":3,"name":"Medical Sciences University","code":"MSU","totalProjects":6,"totalUsers":76},
    ],"totalCount":12,"totalPages":2,"page":1}
    if "scripts" in u: return {"success":True,"data":[
        {"id":1,"rollNumber":"2024-CSE-001","studentName":"Rahul Kumar","subject":"Data Structures","status":"Assigned","examinerName":"Dr. A. Sharma"},
        {"id":2,"rollNumber":"2024-CSE-002","studentName":"Priya Singh","subject":"Data Structures","status":"Evaluated","examinerName":"Dr. A. Sharma","marksAwarded":78},
        {"id":3,"rollNumber":"2024-CSE-003","studentName":"Amit Patel","subject":"Algorithms","status":"Uploaded","examinerName":None},
        {"id":4,"rollNumber":"2024-CSE-004","studentName":"Sunita Rao","subject":"Algorithms","status":"Assigned","examinerName":"Prof. R. Verma"},
        {"id":5,"rollNumber":"2024-CSE-005","studentName":"Vikram Nair","subject":"DBMS","status":"Evaluated","examinerName":"Prof. R. Verma","marksAwarded":85},
        {"id":6,"rollNumber":"2024-CSE-006","studentName":"Deepa Joshi","subject":"DBMS","status":"Pending","examinerName":None},
    ],"totalCount":15420,"totalPages":2571,"page":1}
    if "allocation" in u or "assignment" in u: return {"success":True,"data":[
        {"id":1,"examinerName":"Dr. A. Sharma","subject":"Data Structures","totalAssigned":48,"evaluated":32,"pending":16,"universityName":"CUT"},
        {"id":2,"examinerName":"Prof. R. Verma","subject":"Algorithms","totalAssigned":35,"evaluated":35,"pending":0,"universityName":"CUT"},
        {"id":3,"examinerName":"Dr. P. Mehta","subject":"DBMS","totalAssigned":52,"evaluated":10,"pending":42,"universityName":"CUT"},
        {"id":4,"examinerName":"Prof. S. Das","subject":"Biology","totalAssigned":29,"evaluated":29,"pending":0,"universityName":"SEC"},
        {"id":5,"examinerName":"Dr. K. Iyer","subject":"English","totalAssigned":41,"evaluated":20,"pending":21,"universityName":"SEC"},
    ],"totalCount":24,"totalPages":1}
    if "project" in u: return {"success":True,"data":[
        {"id":1,"name":"B.Tech CSE Sem-7 2024","subjectCount":8,"totalScripts":1240,"uploadedScripts":1240,"assignedScripts":980,"evaluatedScripts":720,"status":"Active"},
        {"id":2,"name":"M.Sc Physics 2024","subjectCount":5,"totalScripts":480,"uploadedScripts":460,"assignedScripts":460,"evaluatedScripts":460,"status":"Completed"},
        {"id":3,"name":"B.Com Final Year 2024","subjectCount":6,"totalScripts":820,"uploadedScripts":650,"assignedScripts":500,"evaluatedScripts":200,"status":"Active"},
    ],"totalCount":34,"totalPages":2}
    if "users" in u: return {"success":True,"data":[
        {"id":1,"name":"Dr. A. Sharma","email":"sharma@gov.in","userType":"examiner","status":"Active"},
        {"id":2,"name":"Prof. R. Verma","email":"verma@gov.in","userType":"examiner","status":"Active"},
        {"id":3,"name":"Dr. P. Mehta","email":"mehta@gov.in","userType":"coordinator","status":"Active"},
    ],"totalCount":847,"totalPages":85}
    return {"success":True,"data":[],"totalCount":0}

from playwright.sync_api import sync_playwright

BASE = f"http://127.0.0.1:{PORT}"
shots = {}

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, args=["--disable-web-security","--no-sandbox","--disable-features=IsolateOrigins"])
    ctx = browser.new_context(viewport={"width":1440,"height":900},device_scale_factor=1.5)
    ctx.route("**/api/**", lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(mock_resp(route.request.url))))

    page = ctx.new_page()

    # ── Login page ─────────────────────────────────────────────────────────────
    page.goto(BASE+"/", wait_until="networkidle", timeout=15000)
    page.wait_for_timeout(1500)
    out = SCREENSHOT_DIR/"web_01_login.png"
    page.screenshot(path=str(out))
    shots["web_01_login"] = str(out)
    print(f"  web_01_login: {out.stat().st_size:,} bytes")

    # ── Inject auth and go to each page ────────────────────────────────────────
    INJECT = """() => {
        localStorage.setItem('token', 'mock-token');
        sessionStorage.setItem('token', 'mock-token');
        sessionStorage.setItem('userType','admin');
        sessionStorage.setItem('userName','Admin User');
        sessionStorage.setItem('userId','1');
        sessionStorage.setItem('userEmail','admin@osm.gov.in');
    }"""

    INNER_PAGES = [
        ("web_02_admin_dashboard",   "admin/dashboard",  "OSM Admin Console"),
        ("web_03_scripts",           "admin/scripts",    None),
        ("web_04_allocation",        "admin/allocation", None),
        ("web_05_projects",          "admin/projects",   None),
        ("web_06_users",             "admin/users",      None),
    ]

    for name, hash_path, wait_text in INNER_PAGES:
        try:
            # Fresh page each time for clean navigation
            pg2 = ctx.new_page()
            pg2.evaluate(INJECT) if False else None

            # Navigate
            target = f"{BASE}/#{hash_path}"
            pg2.goto(target, wait_until="networkidle", timeout=20000)
            pg2.evaluate(INJECT)
            pg2.wait_for_timeout(3500)
            pg2.evaluate(INJECT)

            out = SCREENSHOT_DIR/f"{name}.png"
            pg2.screenshot(path=str(out))
            shots[name] = str(out)
            print(f"  {name}: {out.stat().st_size:,} bytes")
            pg2.close()
        except Exception as e:
            print(f"  ERROR {name}: {e}")
            try: pg2.close()
            except: pass

    ctx.close()
    browser.close()

print(f"\nWeb done: {len(shots)} screenshots")
for k,v in shots.items():
    print(f"  {k}: {Path(v).stat().st_size:,}b")
