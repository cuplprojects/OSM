"""
Screenshot capture script:
- Serves the web app dist on a local port
- Uses Playwright (headless Chromium) to capture web app pages
- Also renders desktop app UI frames by launching the PyQt6 app
  with a special --screenshot flag

Screenshots saved to: s:/osmtest/screenshots/
"""

import os
import sys
import time
import threading
import http.server
import socketserver
from pathlib import Path

SCREENSHOT_DIR = Path("s:/osmtest/screenshots")
SCREENSHOT_DIR.mkdir(exist_ok=True)

DIST_DIR = Path("s:/osmtest/OnScreenMarking/UI/dist")
PORT = 8745

# ─── Serve static dist ───────────────────────────────────────────────────────
class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(DIST_DIR), **kwargs)
    def log_message(self, *args):
        pass

def serve():
    with socketserver.TCPServer(("127.0.0.1", PORT), QuietHandler) as httpd:
        httpd.serve_forever()

server_thread = threading.Thread(target=serve, daemon=True)
server_thread.start()
time.sleep(1)
print(f"Serving web app at http://127.0.0.1:{PORT}")

# ─── Playwright screenshots ───────────────────────────────────────────────────
from playwright.sync_api import sync_playwright

BASE_URL = f"http://127.0.0.1:{PORT}"

PAGES = [
    {
        "name": "web_login",
        "path": "/",
        "wait": 2000,
        "desc": "OSM Web Portal – Login Page"
    },
    {
        "name": "web_admin_dashboard",
        "path": "/#/admin/dashboard",
        "wait": 2500,
        "desc": "Admin Dashboard"
    },
    {
        "name": "web_script_allocation",
        "path": "/#/admin/allocation",
        "wait": 2000,
        "desc": "Script Allocation"
    },
    {
        "name": "web_project_dashboard",
        "path": "/#/project",
        "wait": 2000,
        "desc": "Project Dashboard"
    },
    {
        "name": "web_examiner_marking",
        "path": "/#/examiner/marking",
        "wait": 2000,
        "desc": "Examiner Marking"
    },
    {
        "name": "web_scripts",
        "path": "/#/admin/scripts",
        "wait": 2000,
        "desc": "Scripts Management"
    },
]

screenshots = {}

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    context = browser.new_context(
        viewport={"width": 1440, "height": 900},
        device_scale_factor=1.5,
    )
    page = context.new_page()

    for pg in PAGES:
        try:
            url = BASE_URL + pg["path"]
            print(f"  Capturing: {pg['name']} -> {url}")
            page.goto(url, wait_until="networkidle", timeout=15000)
            page.wait_for_timeout(pg["wait"])

            out_path = SCREENSHOT_DIR / f"{pg['name']}.png"
            page.screenshot(path=str(out_path), full_page=False)
            screenshots[pg["name"]] = str(out_path)
            size = out_path.stat().st_size
            print(f"    Saved: {out_path.name} ({size:,} bytes)")
        except Exception as e:
            print(f"    ERROR on {pg['name']}: {e}")

    browser.close()

print(f"\nWeb screenshots done. Captured: {len(screenshots)}")
print("Screenshots:", list(screenshots.keys()))
