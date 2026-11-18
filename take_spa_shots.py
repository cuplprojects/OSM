"""
Final correct approach: SPA fallback server + proper BrowserRouter navigation
"""
import json, time, threading
from pathlib import Path
from http.server import HTTPServer, SimpleHTTPRequestHandler

SCREENSHOT_DIR = Path("s:/osmtest/screenshots/final")
SCREENSHOT_DIR.mkdir(exist_ok=True, parents=True)
DIST_DIR = Path("s:/osmtest/OnScreenMarking/UI/dist")
PORT = 8755

class SPAHandler(SimpleHTTPRequestHandler):
    """Serve static files with SPA fallback to index.html"""
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(DIST_DIR), **kw)

    def do_GET(self):
        # Check if the file exists on disk
        path = self.path.split("?")[0]
        file_path = DIST_DIR / path.lstrip("/")
        if file_path.is_file():
            super().do_GET()
        else:
            # SPA fallback: always serve index.html
            self.path = "/index.html"
            super().do_GET()

    def log_message(self, *a): pass

server = HTTPServer(("127.0.0.1", PORT), SPAHandler)
threading.Thread(target=server.serve_forever, daemon=True).start()
time.sleep(1)
print(f"SPA server at :{PORT}")

def mock(url):
    u = url.lower()
    if "users/me" in u:
        return {"id":1,"email":"admin@osm.gov.in","name":"Admin User","userType":"admin","userName":"Admin","permissions":["*"],"universityId":1}
    if "my-permissions" in u:
        return {"success":True,"data":["*"]}
    if "stats" in u:
        return {"success":True,"data":{"totalUniversities":12,"totalUsers":847,"totalProjects":34,"totalScripts":15420,"completedScripts":11832}}
    if "universities" in u:
        return {"success":True,"data":[
            {"id":1,"name":"Central University of Technology","code":"CUT","totalProjects":8,"totalUsers":142},
            {"id":2,"name":"State Engineering College","code":"SEC","totalProjects":5,"totalUsers":98},
            {"id":3,"name":"Medical Sciences University","code":"MSU","totalProjects":6,"totalUsers":76},
            {"id":4,"name":"Commerce & Arts College","code":"CAC","totalProjects":4,"totalUsers":54},
        ],"totalCount":12,"totalPages":2,"page":1,"pageSize":10}
    if "scripts" in u:
        return {"success":True,"data":[
            {"id":1,"rollNumber":"2024-CSE-001","studentName":"Rahul Kumar","subject":"Data Structures","status":"Assigned","examinerName":"Dr. A. Sharma","batchId":"B-2024-01"},
            {"id":2,"rollNumber":"2024-CSE-002","studentName":"Priya Singh","subject":"Data Structures","status":"Evaluated","examinerName":"Dr. A. Sharma","marksAwarded":78,"batchId":"B-2024-01"},
            {"id":3,"rollNumber":"2024-CSE-003","studentName":"Amit Patel","subject":"Algorithms","status":"Uploaded","examinerName":None,"batchId":"B-2024-02"},
            {"id":4,"rollNumber":"2024-CSE-004","studentName":"Sunita Rao","subject":"Algorithms","status":"Assigned","examinerName":"Prof. R. Verma","batchId":"B-2024-02"},
            {"id":5,"rollNumber":"2024-CSE-005","studentName":"Vikram Nair","subject":"DBMS","status":"Evaluated","examinerName":"Prof. R. Verma","marksAwarded":85,"batchId":"B-2024-03"},
            {"id":6,"rollNumber":"2024-CSE-006","studentName":"Deepa Joshi","subject":"DBMS","status":"Pending","examinerName":None,"batchId":"B-2024-03"},
            {"id":7,"rollNumber":"2024-CSE-007","studentName":"Rohit Gupta","subject":"OS","status":"Assigned","examinerName":"Dr. P. Mehta","batchId":"B-2024-04"},
        ],"totalCount":15420,"totalPages":2571,"page":1}
    if "allocation" in u:
        return {"success":True,"data":[
            {"id":1,"examinerName":"Dr. A. Sharma","subject":"Data Structures","totalAssigned":48,"evaluated":32,"pending":16,"universityName":"CUT"},
            {"id":2,"examinerName":"Prof. R. Verma","subject":"Algorithms","totalAssigned":35,"evaluated":35,"pending":0,"universityName":"CUT"},
            {"id":3,"examinerName":"Dr. P. Mehta","subject":"DBMS","totalAssigned":52,"evaluated":10,"pending":42,"universityName":"CUT"},
            {"id":4,"examinerName":"Prof. S. Das","subject":"Biology","totalAssigned":29,"evaluated":29,"pending":0,"universityName":"SEC"},
            {"id":5,"examinerName":"Dr. K. Iyer","subject":"English","totalAssigned":41,"evaluated":20,"pending":21,"universityName":"SEC"},
        ],"totalCount":24,"totalPages":1}
    if "project" in u:
        return {"success":True,"data":[
            {"id":1,"name":"B.Tech CSE Sem-7 2024","subjectCount":8,"totalScripts":1240,"uploadedScripts":1240,"assignedScripts":980,"evaluatedScripts":720,"status":"Active","universityName":"CUT"},
            {"id":2,"name":"M.Sc Physics 2024","subjectCount":5,"totalScripts":480,"uploadedScripts":460,"assignedScripts":460,"evaluatedScripts":460,"status":"Completed","universityName":"SEC"},
            {"id":3,"name":"B.Com Final Year 2024","subjectCount":6,"totalScripts":820,"uploadedScripts":650,"assignedScripts":500,"evaluatedScripts":200,"status":"Active","universityName":"CAC"},
        ],"totalCount":34,"totalPages":2}
    if "users" in u:
        return {"success":True,"data":[
            {"id":1,"name":"Dr. A. Sharma","email":"sharma@gov.in","userType":"examiner","status":"Active","universityName":"CUT"},
            {"id":2,"name":"Prof. R. Verma","email":"verma@gov.in","userType":"examiner","status":"Active","universityName":"CUT"},
            {"id":3,"name":"Coord A","email":"coord@gov.in","userType":"coordinator","status":"Active","universityName":"SEC"},
            {"id":4,"name":"Dr. P. Mehta","email":"mehta@gov.in","userType":"examiner","status":"Active","universityName":"MSU"},
        ],"totalCount":847,"totalPages":85}
    return {"success":True,"data":[],"totalCount":0}

from playwright.sync_api import sync_playwright
BASE = f"http://127.0.0.1:{PORT}"
shots = {}

PAGES = [
    ("01_login",          "/login",             False, 2000),
    ("02_admin_dashboard","/admin/dashboard",   True,  4000),
    ("03_scripts",        "/admin/scripts",     True,  4000),
    ("04_allocation",     "/admin/allocation",  True,  4000),
    ("05_projects",       "/admin/projects",    True,  4000),
    ("06_users",          "/admin/users",       True,  3500),
]

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, args=["--disable-web-security","--no-sandbox"])
    ctx = browser.new_context(viewport={"width":1440,"height":900},device_scale_factor=1.5)
    ctx.route("**/api/**", lambda r: r.fulfill(status=200,content_type="application/json",body=json.dumps(mock(r.request.url))))

    for name, path, needs_auth, wait_ms in PAGES:
        try:
            pg = ctx.new_page()
            if needs_auth:
                # Navigate to login page first, inject token, then go to target
                pg.goto(f"{BASE}/login", wait_until="networkidle", timeout=15000)
                pg.wait_for_timeout(1000)
                pg.evaluate("""() => {
                    localStorage.setItem('token','mock-admin-tok');
                    sessionStorage.setItem('token','mock-admin-tok');
                }""")

            # Navigate directly to the page (SPA fallback handles it)
            pg.goto(f"{BASE}{path}", wait_until="networkidle", timeout=20000)
            pg.wait_for_timeout(wait_ms)

            out = SCREENSHOT_DIR / f"{name}.png"
            pg.screenshot(path=str(out))
            shots[name] = str(out)
            print(f"  {name}: {out.stat().st_size:,}b")
            pg.close()
        except Exception as e:
            print(f"  ERROR {name}: {e}")
            try: pg.close()
            except: pass

    ctx.close()
    browser.close()

print(f"\nCapture complete: {len(shots)} screenshots")
for k,v in shots.items():
    print(f"  {k}: {Path(v).stat().st_size:,}b")
