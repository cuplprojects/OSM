import sys
import os
sys.path.insert(0, os.path.abspath('.'))

from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QPixmap
from czur_app.ui.visual_template_editor import VisualTemplateEditorDialog
from czur_app.theme import ThemeManager

app = QApplication(sys.argv)
theme_mgr = ThemeManager()
theme_mgr.apply_theme("light", app)

dialog = VisualTemplateEditorDialog()
dialog.resize(1320, 840)
dialog.show()

# Render full dialog
pix = QPixmap(dialog.size())
dialog.render(pix)
out_path = "C:/Users/Sarvagya Singh/.gemini/antigravity-ide/brain/9e53d9ac-c49e-4d04-bf7c-a5760b83d297/verified_checkbox_fixed.png"
pix.save(out_path)
print("Saved full screenshot to", out_path)

# Render just the barcode checkbox area
if hasattr(dialog, 'chk_has_barcode'):
    rect = dialog.chk_has_barcode.rect()
    chk_pix = QPixmap(rect.size())
    dialog.chk_has_barcode.render(chk_pix)
    chk_out = "C:/Users/Sarvagya Singh/.gemini/antigravity-ide/brain/9e53d9ac-c49e-4d04-bf7c-a5760b83d297/verified_checkbox_zoom.png"
    chk_pix.save(chk_out)
    print("Saved zoom screenshot to", chk_out)
