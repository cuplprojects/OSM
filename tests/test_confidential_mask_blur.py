import os
import sys
import unittest

import cv2
import numpy as np
from PyQt6.QtWidgets import QApplication

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

app = QApplication.instance() or QApplication(sys.argv)

from czur_app.document_manager import DocumentManager
from utils.pdf_generator import PDFGenerator


def _make_cover_with_text(w: int = 880, h: int = 1050) -> np.ndarray:
    img = np.full((h, w, 3), 245, dtype=np.uint8)
    for y in range(120, h - 80, 40):
        cv2.line(img, (40, y), (w - 40, y), (160, 140, 210), 2)
    cv2.putText(img, "SERIAL 610255", (120, 220), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (20, 20, 20), 5)
    cv2.putText(img, "ROLL 2026-8910", (120, 420), cv2.FONT_HERSHEY_SIMPLEX, 1.8, (20, 20, 20), 4)
    return img


def _sharpness(img: np.ndarray) -> float:
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


class TestConfidentialMaskBlur(unittest.TestCase):
    def setUp(self):
        self.test_dir = "scratch/test_confidential_mask"
        os.makedirs(self.test_dir, exist_ok=True)
        self.dm = DocumentManager(os.path.join(self.test_dir, "dm"))

    def test_assemble_pdf_blurs_preprocessed_proc_first_page_only(self):
        cover_path = os.path.join(self.test_dir, "proc_cover_p1.jpg").replace("\\", "/")
        content_path = os.path.join(self.test_dir, "proc_page_p2.jpg").replace("\\", "/")
        cover_img = _make_cover_with_text()
        content_img = _make_cover_with_text()
        cv2.imwrite(cover_path, cover_img)
        cv2.imwrite(content_path, content_img)

        out_pdf = os.path.join(self.test_dir, "masked_live.pdf").replace("\\", "/")
        tpl = {
            "template_name": "Mask Cover Tpl",
            "total_pages": 2,
            "skip_pages": 1,
            "has_barcode": False,
            "has_page_number": False,
            "blur_area": "FULL",
            "blur_pages_count": 1,
        }

        rendered_imgs = []
        orig_draw = None
        from reportlab.pdfgen.canvas import Canvas
        orig_draw = Canvas.drawImage

        def capture_draw(c_self, image, x, y, width=None, height=None, **kw):
            rendered_imgs.append(image)
            return orig_draw(c_self, image, x, y, width=width, height=height, **kw)

        from unittest.mock import patch
        with patch.object(Canvas, "drawImage", capture_draw):
            ok = PDFGenerator.assemble_pdf_from_images(
                [cover_path, content_path],
                out_pdf,
                stamp_barcode=False,
                template_config=tpl,
            )
        self.assertTrue(ok)
        self.assertTrue(os.path.exists(out_pdf))
        self.assertEqual(len(rendered_imgs), 2)

        # Page 1 must NOT be passed through as raw path — it must be blurred in-memory via ImageReader
        self.assertNotIsInstance(rendered_imgs[0], str)
        self.assertIsInstance(rendered_imgs[1], str)
        p1_arr = cv2.cvtColor(np.array(rendered_imgs[0]._image), cv2.COLOR_RGB2BGR)
        self.assertLess(_sharpness(p1_arr), 0.35 * _sharpness(cover_img))

    def test_roi_box_mask_from_sample_blurs_cropped_and_uncropped_cover(self):
        # Sample image has dark table margin on left [0..211] and cover sheet at (211, 29, 881, 1051)
        sample_path = os.path.join(self.test_dir, "sample_p1.jpg").replace("\\", "/")
        sample_img = np.full((1100, 1280, 3), 20, dtype=np.uint8)
        sample_img[29:1080, 211:1092] = cv2.resize(_make_cover_with_text(881, 1051), (881, 1051))
        cv2.imwrite(sample_path, sample_img)

        tpl_roi = {
            "blur_area": "211,29,881,1051",
            "blur_pages_count": 1,
            "sample_images": f'["{sample_path}"]',
        }

        # Case 1: Cropped scan (auto_crop removed table margins) -> entire cropped sheet blurred
        cropped_cover = _make_cover_with_text(881, 1051)
        blurred_cropped = PDFGenerator.apply_confidential_blur(cropped_cover, tpl_roi, page_idx=1)
        self.assertLess(_sharpness(blurred_cropped[:, :211]), 0.35 * _sharpness(cropped_cover[:, :211]))
        self.assertLess(_sharpness(blurred_cropped[:, 211:]), 0.35 * _sharpness(cropped_cover[:, 211:]))

        # Case 2: Page 2 must remain unblurred
        page2 = PDFGenerator.apply_confidential_blur(cropped_cover, tpl_roi, page_idx=2)
        self.assertTrue(np.array_equal(page2, cropped_cover))

        # Case 3: Small sub-box ROI blurs only the targeted box, leaving top area sharp
        tpl_small = {"blur_area": "100,360,500,120", "blur_pages_count": 1, "sample_images": f'["{sample_path}"]'}
        # Wait: make sample same size as cropped_cover so proportional scale is 1:1
        small_ref = os.path.join(self.test_dir, "small_ref.jpg").replace("\\", "/")
        cv2.imwrite(small_ref, cropped_cover)
        tpl_small["sample_images"] = f'["{small_ref}"]'
        sub_blurred = PDFGenerator.apply_confidential_blur(cropped_cover, tpl_small, page_idx=1)
        self.assertLess(_sharpness(sub_blurred[360:480, 100:600]), 0.35 * _sharpness(cropped_cover[360:480, 100:600]))
        self.assertTrue(np.array_equal(sub_blurred[100:260, :], cropped_cover[100:260, :]))

        # Case 4: blur_area="NONE" disables blur even when skip_pages=1
        tpl_none = {"blur_area": "NONE", "blur_pages_count": 0, "skip_pages": 1}
        self.assertFalse(PDFGenerator._should_blur_page(tpl_none, 1)[0])

    def test_document_manager_export_pdf_blurs_first_page_with_template(self):
        cover_img = _make_cover_with_text()
        p2_img = _make_cover_with_text()
        self.dm.add_scanned_image(cover_img, auto_deskew=False, auto_crop=False)
        self.dm.add_scanned_image(p2_img, auto_deskew=False, auto_crop=False)

        out_pdf = os.path.join(self.test_dir, "dm_export_masked.pdf").replace("\\", "/")
        tpl = {"blur_area": "FULL", "blur_pages_count": 1}

        captured = []
        from reportlab.pdfgen.canvas import Canvas
        orig_draw = Canvas.drawImage

        def capture_draw(c_self, image, x, y, width=None, height=None, **kw):
            arr = cv2.cvtColor(np.array(image._image), cv2.COLOR_RGB2BGR)
            captured.append(arr)
            return orig_draw(c_self, image, x, y, width=width, height=height, **kw)

        from unittest.mock import patch
        with patch.object(Canvas, "drawImage", capture_draw):
            ok = self.dm.export_pdf(out_pdf, include_ocr=False, template_config=tpl)

        self.assertTrue(ok)
        self.assertEqual(len(captured), 2)
        self.assertLess(_sharpness(captured[0]), 0.35 * _sharpness(cover_img))
        self.assertGreater(_sharpness(captured[1]), 0.7 * _sharpness(p2_img))

    def test_editor_preserves_custom_blur_box_when_changing_pages_count(self):
        from czur_app.ui.visual_template_editor import TemplateDrawingCanvas, VisualTemplateEditorDialog

        sample_path = os.path.join(self.test_dir, "tpl_sample.jpg").replace("\\", "/")
        cv2.imwrite(sample_path, _make_cover_with_text())
        dlg = VisualTemplateEditorDialog(parent=None)
        try:
            dlg._on_canvas_roi_changed(TemplateDrawingCanvas.MODE_BLUR, (211, 29, 881, 1051))
            self.assertEqual(dlg.txt_blur_pos.text().strip(), "211,29,881,1051")
            self.assertEqual(dlg.spin_blur_pages.value(), 1)
            dlg.spin_blur_pages.setValue(2)
            self.assertEqual(dlg.txt_blur_pos.text().strip(), "211,29,881,1051")
        finally:
            dlg.close()


if __name__ == "__main__":
    unittest.main()
