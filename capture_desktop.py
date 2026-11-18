"""
Capture desktop app (PyQt6) and web app screenshots.
Desktop: launch main window with mocked auth using a patched startup
Web: use Playwright to navigate correctly
"""
import os, sys, json, time, threading, http.server, socketserver
from pathlib import Path

SCREENSHOT_DIR = Path("s:/osmtest/screenshots")
SCREENSHOT_DIR.mkdir(exist_ok=True)

# ════════════════════════════════════════════════════════════
# Part 1: Desktop App - launch login dialog and main window
# ════════════════════════════════════════════════════════════
sys.path.insert(0, "s:/osmtest")

print("=== Capturing Desktop App Screenshots ===")
try:
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtGui import QFont, QScreen, QPixmap
    from czur_app.app_icon import get_app_icon, set_windows_app_id
    from czur_app.theme import theme_manager

    set_windows_app_id()

    if hasattr(Qt.ApplicationAttribute, "AA_EnableHighDpiScaling"):
        QApplication.setAttribute(Qt.ApplicationAttribute.AA_EnableHighDpiScaling, True)

    app = QApplication(sys.argv[:1])
    app.setApplicationName("OSM Scanner Studio")
    app.setWindowIcon(get_app_icon())
    app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet(theme_manager.get_theme_qss())

    # --- Screenshot 1: Login Dialog ---
    from czur_app.ui.login_dialog import LoginDialog
    login = LoginDialog()
    login.show()
    app.processEvents()
    time.sleep(0.5)
    app.processEvents()

    # Grab login widget as pixmap
    login_px = login.grab()
    login_px.save(str(SCREENSHOT_DIR / "desktop_01_login.png"))
    print(f"  desktop_01_login.png saved  ({(SCREENSHOT_DIR/'desktop_01_login.png').stat().st_size:,} bytes)")
    login.hide()

    # --- Screenshot 2: Main Window ---
    from czur_app.ui.main_window import MainWindow
    win = MainWindow()
    win.showMaximized()
    app.processEvents()
    time.sleep(1.0)
    app.processEvents()

    # Navigate to OSM Scanner tab (tab index 0 or find it)
    win_px = win.grab()
    win_px.save(str(SCREENSHOT_DIR / "desktop_02_main_window.png"))
    print(f"  desktop_02_main_window.png saved  ({(SCREENSHOT_DIR/'desktop_02_main_window.png').stat().st_size:,} bytes)")

    # Try to click on different tabs and capture them
    # Find tab widget children
    from PyQt6.QtWidgets import QTabWidget, QStackedWidget
    tabs = win.findChildren(QTabWidget)
    stacks = win.findChildren(QStackedWidget)
    print(f"  Found {len(tabs)} tab widgets, {len(stacks)} stacked widgets")

    if tabs:
        tw = tabs[0]
        n = tw.count()
        print(f"  Tab widget has {n} tabs")
        for i in range(min(n, 4)):
            tw.setCurrentIndex(i)
            app.processEvents()
            time.sleep(0.5)
            app.processEvents()
            tab_name = tw.tabText(i).replace(" ", "_").replace("/", "-")
            fname = f"desktop_tab_{i:02d}_{tab_name}.png"
            px = win.grab()
            px.save(str(SCREENSHOT_DIR / fname))
            print(f"  {fname} saved  ({(SCREENSHOT_DIR/fname).stat().st_size:,} bytes)")

    win.close()
    app.quit()
    print("Desktop app screenshots done.")

except Exception as e:
    print(f"Desktop app ERROR: {e}")
    import traceback
    traceback.print_exc()
