import sys
import os
sys.path.insert(0, os.path.abspath('.'))

from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QPixmap
from czur_app.ui.osm_scanner_view import OSMScannerView
from czur_app.theme import ThemeManager

app = QApplication(sys.argv)
theme_mgr = ThemeManager()
theme_mgr.apply_theme("light", app)

view = OSMScannerView()
view.resize(1100, 750)
view.show()

# Switch to batch tab
view.switch_to_page(view.tab_batch)

# Render batch tab
pix = QPixmap(view.tab_batch.size())
view.tab_batch.render(pix)
out_path = "C:/Users/Sarvagya Singh/.gemini/antigravity-ide/brain/9e53d9ac-c49e-4d04-bf7c-a5760b83d297/verified_batch_tab_back_btn.png"
pix.save(out_path)
print("Saved batch tab screenshot to", out_path)

# Test back button click
print("Testing Back Button click...")
assert hasattr(view, "btn_batch_back"), "view must have btn_batch_back"
view.btn_batch_back.click()
assert view.currentWidget() == view.tab_config, f"Expected tab_config, got {view.currentWidget()}"
print("Back button successfully returned to Project Dashboard!")
