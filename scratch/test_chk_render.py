import os
import sys
from PyQt6.QtWidgets import QApplication, QCheckBox, QWidget, QVBoxLayout
from PyQt6.QtGui import QPixmap
from PyQt6.QtCore import Qt

app = QApplication(sys.argv)

svg_check = """<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 16 16" fill="none">
  <path d="M3.5 8.5L6.5 11.5L12.5 4.5" stroke="#ffffff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>
</svg>"""

os.makedirs('czur_app/assets', exist_ok=True)
check_path = os.path.abspath('czur_app/assets/check_white.svg').replace('\\', '/')
with open(check_path, 'w', encoding='utf-8') as f:
    f.write(svg_check)

w = QWidget()
w.setStyleSheet(f"""
    QWidget {{ background-color: #f8fafc; color: #0f172a; font-family: Segoe UI; }}
    QCheckBox {{ spacing: 8px; font-size: 13px; font-weight: 600; color: #0f172a; }}
    QCheckBox::indicator {{
        width: 18px;
        height: 18px;
        background-color: #ffffff;
        border: 1.5px solid #94a3b8;
        border-radius: 4px;
    }}
    QCheckBox::indicator:hover {{
        border-color: #0284c7;
    }}
    QCheckBox::indicator:checked {{
        background-color: #0284c7;
        border-color: #0284c7;
        image: url("{check_path}");
    }}
""")
lay = QVBoxLayout(w)
chk1 = QCheckBox("Barcode Available (5e)")
chk1.setChecked(True)
chk2 = QCheckBox("Unchecked Option")
chk2.setChecked(False)
lay.addWidget(chk1)
lay.addWidget(chk2)
w.resize(260, 100)
w.show()

pix = QPixmap(w.size())
w.render(pix)
out_path = 'C:/Users/Sarvagya Singh/.gemini/antigravity-ide/brain/9e53d9ac-c49e-4d04-bf7c-a5760b83d297/test_checkbox_render.png'
pix.save(out_path)
print("Rendered successfully to", out_path)
