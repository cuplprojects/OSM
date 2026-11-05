import os
import sys
from PyQt6.QtWidgets import QApplication, QCheckBox, QRadioButton, QWidget, QVBoxLayout
from PyQt6.QtGui import QPixmap
from PyQt6.QtCore import Qt

app = QApplication(sys.argv)

assets_dir = os.path.abspath('czur_app/assets').replace('\\', '/')
os.makedirs(assets_dir, exist_ok=True)

svg_check = """<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 16 16" fill="none">
  <path d="M3.5 8.5L6.5 11.5L12.5 4.5" stroke="#ffffff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>
</svg>"""

svg_dash = """<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 16 16" fill="none">
  <path d="M4 8H12" stroke="#ffffff" stroke-width="2.5" stroke-linecap="round"/>
</svg>"""

svg_radio = """<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 16 16" fill="none">
  <circle cx="8" cy="8" r="4" fill="#ffffff"/>
</svg>"""

with open(f"{assets_dir}/checkbox_checked.svg", "w", encoding="utf-8") as f:
    f.write(svg_check)

with open(f"{assets_dir}/checkbox_indeterminate.svg", "w", encoding="utf-8") as f:
    f.write(svg_dash)

with open(f"{assets_dir}/radio_checked.svg", "w", encoding="utf-8") as f:
    f.write(svg_radio)

w = QWidget()
w.setStyleSheet(f"""
    QWidget {{ background-color: #f8fafc; color: #0f172a; font-family: 'Segoe UI', sans-serif; }}
    QCheckBox, QRadioButton {{ spacing: 8px; font-size: 13px; font-weight: 600; color: #0f172a; min-height: 24px; }}
    QCheckBox::indicator, QRadioButton::indicator {{
        width: 18px;
        height: 18px;
        background-color: #ffffff;
        border: 1.5px solid #94a3b8;
        border-radius: 4px;
    }}
    QRadioButton::indicator {{
        border-radius: 9px;
    }}
    QCheckBox::indicator:hover, QRadioButton::indicator:hover {{
        border-color: #0284c7;
    }}
    QCheckBox::indicator:checked {{
        background-color: #0284c7;
        border-color: #0284c7;
        image: url("{assets_dir}/checkbox_checked.svg");
    }}
    QCheckBox::indicator:indeterminate {{
        background-color: #0284c7;
        border-color: #0284c7;
        image: url("{assets_dir}/checkbox_indeterminate.svg");
    }}
    QRadioButton::indicator:checked {{
        background-color: #0284c7;
        border-color: #0284c7;
        image: url("{assets_dir}/radio_checked.svg");
    }}
""")
lay = QVBoxLayout(w)

chk1 = QCheckBox("Checked Option (e.g. Barcode Available)")
chk1.setChecked(True)

chk2 = QCheckBox("Indeterminate (Partially Checked)")
chk2.setTristate(True)
chk2.setCheckState(Qt.CheckState.PartiallyChecked)

chk3 = QCheckBox("Unchecked Option")
chk3.setChecked(False)

rb1 = QRadioButton("Radio Selected")
rb1.setChecked(True)

rb2 = QRadioButton("Radio Unselected")
rb2.setChecked(False)

lay.addWidget(chk1)
lay.addWidget(chk2)
lay.addWidget(chk3)
lay.addWidget(rb1)
lay.addWidget(rb2)

w.resize(340, 180)
w.show()

pix = QPixmap(w.size())
w.render(pix)
out_path = 'C:/Users/Sarvagya Singh/.gemini/antigravity-ide/brain/9e53d9ac-c49e-4d04-bf7c-a5760b83d297/test_all_checkbox_render.png'
pix.save(out_path)
print("Rendered all controls to", out_path)
