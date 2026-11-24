import os
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QPainter, QPen, QColor
from PyQt6.QtCore import Qt, QPointF

os.environ["QT_QPA_PLATFORM"] = "offscreen"
app = QApplication([])

assets_dir = os.path.abspath("czur_app/assets")
os.makedirs(assets_dir, exist_ok=True)

# 1. SVGs
svgs = {
    "chevron_down.svg": (
        '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 20 20" fill="none">\n'
        '  <path d="M5.5 7.5L10 12L14.5 7.5" stroke="#94a3b8" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>\n'
        '</svg>'
    ),
    "chevron_down_hover.svg": (
        '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 20 20" fill="none">\n'
        '  <path d="M5.5 7.5L10 12L14.5 7.5" stroke="#38bdf8" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>\n'
        '</svg>'
    ),
    "chevron_down_disabled.svg": (
        '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 20 20" fill="none">\n'
        '  <path d="M5.5 7.5L10 12L14.5 7.5" stroke="#475569" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>\n'
        '</svg>'
    ),
    "chevron_down_light.svg": (
        '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 20 20" fill="none">\n'
        '  <path d="M5.5 7.5L10 12L14.5 7.5" stroke="#475569" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>\n'
        '</svg>'
    ),
    "chevron_down_light_hover.svg": (
        '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 20 20" fill="none">\n'
        '  <path d="M5.5 7.5L10 12L14.5 7.5" stroke="#0284c7" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>\n'
        '</svg>'
    ),
    "chevron_down_light_disabled.svg": (
        '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 20 20" fill="none">\n'
        '  <path d="M5.5 7.5L10 12L14.5 7.5" stroke="#94a3b8" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>\n'
        '</svg>'
    ),
}

for name, content in svgs.items():
    p = os.path.join(assets_dir, name)
    with open(p, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"Wrote {p}")

# 2. Also generate companion PNGs for guaranteed native rendering
def draw_chevron(filename, color_hex, stroke_w=2.0, size=24):
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(QColor(color_hex))
    pen.setWidthF(stroke_w)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    
    cx, cy = size / 2.0, size / 2.0
    p.drawLine(QPointF(cx - 5.0, cy - 2.5), QPointF(cx, cy + 2.5))
    p.drawLine(QPointF(cx, cy + 2.5), QPointF(cx + 5.0, cy - 2.5))
    p.end()
    img.save(filename)

draw_chevron(os.path.join(assets_dir, "chevron_down.png"), "#94a3b8", stroke_w=2.0)
draw_chevron(os.path.join(assets_dir, "chevron_down_hover.png"), "#38bdf8", stroke_w=2.2)
draw_chevron(os.path.join(assets_dir, "chevron_down_disabled.png"), "#475569", stroke_w=1.8)
draw_chevron(os.path.join(assets_dir, "chevron_down_light.png"), "#475569", stroke_w=2.0)
draw_chevron(os.path.join(assets_dir, "chevron_down_light_hover.png"), "#0284c7", stroke_w=2.2)
draw_chevron(os.path.join(assets_dir, "chevron_down_light_disabled.png"), "#94a3b8", stroke_w=1.8)
print("Companion PNGs generated successfully in", assets_dir)
