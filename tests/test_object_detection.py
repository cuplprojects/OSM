import os
import unittest

import cv2
import numpy as np

from czur_app.czur_image_processor import CZURImageProcessor


class TestObjectAndHandDetection(unittest.TestCase):
    def test_printed_omr_bubble_grid_not_flagged_as_object_or_hand(self):
        omr_page = np.full((720, 1080, 3), 240, dtype=np.uint8)
        for gy in range(380, 660, 16):
            for gx in range(740, 1000, 16):
                cv2.circle(omr_page, (gx, gy), 5, (140, 130, 195), 2)

        has_hand, _, _ = CZURImageProcessor.detect_hand_present(omr_page)
        has_any, kind, _, _ = CZURImageProcessor.detect_object_or_hand(omr_page)
        self.assertFalse(has_hand, "Printed OMR bubble grid should not trigger hand detection")
        self.assertFalse(has_any, f"Printed OMR grid triggered false {kind} warning")

    def test_clean_vksu_cover_screenshot_and_real_hand_distinction(self):
        vksu_cover = r"C:\Users\Sarvagya Singh\.gemini\antigravity\brain\1bb73421-3c65-45ed-b9d5-0bb08918e5b1\.user_uploaded\media_1796211592636_107431a3.jpg"
        if os.path.exists(vksu_cover):
            img = cv2.imread(vksu_cover)
            h, w = img.shape[:2]
            cam = img[int(h * 0.18):int(h * 0.97), int(w * 0.185):int(w * 0.99)]
            has_obj, kind, _, _ = CZURImageProcessor.detect_object_or_hand(cam)
            self.assertFalse(has_obj, f"Clean VKSU cover sheet false-triggered {kind}")

            # Printed VKSU pink OMR cover sheet must NOT be smeared/inpainted by remove_finger_cots
            finger_cleaned = CZURImageProcessor.remove_finger_cots(cam)
            self.assertEqual(
                np.count_nonzero(np.any(finger_cleaned != cam, axis=2)),
                0,
                "remove_finger_cots must not overwrite printed pink OMR bubbles",
            )

            # Solid dark foreign object placed on the sheet still triggers detection
            obstructed = cam.copy()
            oh, ow = obstructed.shape[:2]
            cv2.rectangle(obstructed, (int(ow * 0.65), int(oh * 0.30)), (int(ow * 0.80), int(oh * 0.55)), (20, 20, 20), -1)
            has_real_obj, real_kind, _, _ = CZURImageProcessor.detect_object_or_hand(obstructed)
            self.assertTrue(has_real_obj)
            self.assertEqual(real_kind, "object")

        real_hand = r"C:\Users\Sarvagya Singh\.gemini\antigravity\brain\1bb73421-3c65-45ed-b9d5-0bb08918e5b1\.user_uploaded\media_1794561077054_20b03b8c.jpg"
        if os.path.exists(real_hand):
            hand_img = cv2.imread(real_hand)
            has_hand, _, area = CZURImageProcessor.detect_hand_present(hand_img)
            self.assertTrue(has_hand)
            self.assertGreater(area, 2000)

    def test_synthetic_hand_still_detected(self):
        page = np.full((720, 1080, 3), 245, dtype=np.uint8)
        cv2.ellipse(page, (540, 450), (120, 220), 0, 0, 360, (110, 130, 195), -1)
        has_hand, _, area = CZURImageProcessor.detect_hand_present(page)
        self.assertTrue(has_hand)
        self.assertGreater(area, 500)


if __name__ == "__main__":
    unittest.main()
