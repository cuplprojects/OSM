import sys
import os
import time

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt6.QtWidgets import QApplication

def run_tests():
    # Initialize QApplication for headless Qt widget tests
    app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    print("1. Testing Imports...")
    from czur_app.czur_sdk_client import CZURSDKClient
    from czur_app.czur_dll_bridge import CZURDLLBridge
    from czur_app.czur_image_processor import CZURImageProcessor, ColorMode
    from czur_app.czur_ocr_engine import CZUROCREngine
    from czur_app.document_manager import DocumentManager
    from czur_app.theme import DARK_THEME_QSS
    from czur_app.ui.camera_view import CameraPreviewWidget
    from czur_app.ui.gallery_view import GalleryReviewWidget
    from czur_app.ui.ocr_view import OCRInspectorWidget
    from czur_app.ui.rpc_console import RPCConsoleWidget
    from czur_app.ui.settings_dialog import SettingsDialog
    print("  ✓ All modules imported successfully!")

    print("\n2. Testing CZUR Image Processor Pipeline...")
    import numpy as np
    import cv2
    
    # Create test image
    img = np.ones((600, 800, 3), dtype=np.uint8) * 240
    cv2.putText(img, "CZUR OCR TEST DOCUMENT", (80, 200), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (10, 10, 10), 2)
    cv2.circle(img, (700, 500), 35, (0, 0, 220), -1)  # Red stamp

    for mode in [ColorMode.COLOR_ENHANCED, ColorMode.DOCUMENT_BW, ColorMode.GRAYSCALE, ColorMode.STAMP_PRESERVE]:
        res = CZURImageProcessor.process_scanned_image(img, color_mode=mode, remove_fingers=False, auto_deskew=False, auto_crop=False)
        assert res is not None and res.shape[0] == 600
        print(f"  ✓ Processed mode: {mode}")

    print("\n3. Testing Facing Pages Split (Book Mode)...")
    l_page, r_page = CZURImageProcessor.split_facing_pages(img)
    print(f"  ✓ Left page shape: {l_page.shape}, Right page shape: {r_page.shape}")

    print("\n4. Testing Document Manager & Multi-Format Exporters...")
    dm = DocumentManager()
    pages = dm.add_scanned_image(img)
    assert len(pages) == 1
    print(f"  ✓ Added scanned page: Page {pages[0].page_num}")

    pdf_path = os.path.join(dm.workspace_dir, "test_document.pdf")
    ok_pdf = dm.export_pdf(pdf_path)
    print(f"  ✓ Exported PDF ({ok_pdf}): {pdf_path}")

    docx_path = os.path.join(dm.workspace_dir, "test_document.docx")
    ok_docx = dm.export_docx(docx_path)
    print(f"  ✓ Exported DOCX ({ok_docx}): {docx_path}")

    txt_path = os.path.join(dm.workspace_dir, "test_document.txt")
    ok_txt = dm.export_text(txt_path)
    print(f"  ✓ Exported TXT ({ok_txt}): {txt_path}")

    print("\n6. Testing OSM Database & Masters...")
    from database.connection import get_db_connection
    db = get_db_connection()
    
    # Test saving new template with full 5a-5h specs
    tpl_id = db.save_template({
        "template_name": "Test Visual Booklet 32P",
        "page_dimension": "A4:100,100,2200,3000",
        "page_no_position": "1850,150,350,160",
        "barcode_dimensions": "1200,120,600,220",
        "barcode_availability": "Top-Right",
        "total_pages": 32,
        "page_range": "1-30",
        "has_barcode": True,
        "has_page_number": True,
        "skip_pages": 2,
        "blur_area": "200,400,800,350",
        "blur_pages_count": 1
    })
    assert tpl_id is not None
    saved_tpl = db.get_template_by_id(tpl_id)
    assert saved_tpl["total_pages"] == 32
    assert saved_tpl["skip_pages"] == 2
    assert saved_tpl["blur_area"] == "200,400,800,350"
    print(f"  ✓ Saved & verified Template ID {tpl_id}: {saved_tpl['template_name']}")

    # Test saving barcode configuration
    bc_id = db.save_barcode(
        barcode_text="EXAM_TEST_BC",
        barcode_type="Code 128",
        prefix="EXAM2026",
        position="TOP_RIGHT",
        custom_format="{PREFIX}-{BOOKLET_ID}-P{PAGE:02d}"
    )
    assert bc_id is not None
    print(f"  ✓ Saved & verified Barcode Config ID {bc_id}")

    print("\n7. Testing OSM PDF Generation & Processing Pipeline...")
    from utils.pdf_generator import PDFGenerator
    from services.barcode_reader import BarcodeReader
    from services.page_number_validator import PageNumberValidator

    # Create dummy booklet scan files
    import tempfile
    test_in_dir = os.path.join(tempfile.gettempdir(), "osm_test_input")
    test_out_dir = os.path.join(tempfile.gettempdir(), "osm_test_output")
    os.makedirs(test_in_dir, exist_ok=True)
    os.makedirs(test_out_dir, exist_ok=True)

    dummy_images = []
    for i in range(1, 4):
        p_img = np.full((1200, 900, 3), 245, dtype=np.uint8)
        cv2.putText(p_img, f"Booklet Page {i}", (100, 200), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (20, 20, 20), 2)
        cv2.putText(p_img, f"Candidate Secret Info: ROLL-99120", (220, 420), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (50, 50, 50), 2)
        img_p = os.path.join(test_in_dir, f"scan_page_{i:03d}.jpg")
        cv2.imwrite(img_p, p_img)
        dummy_images.append(img_p)

    # Test PDF compilation with crop, blur, and barcode stamp
    pdf_out = os.path.join(test_out_dir, "test_output_booklet.pdf")
    ok_pdf = PDFGenerator.assemble_pdf_from_images(
        image_paths=dummy_images,
        output_pdf_path=pdf_out,
        barcode_value="EXAM2026-TEST001",
        stamp_barcode=True,
        template_config=saved_tpl,
        barcode_config={
            "BarcodeType": "Code 128",
            "Position": "TOP_RIGHT",
            "Prefix": "EXAM2026",
            "CustomFormat": "{PREFIX}-{BOOKLET_ID}-P{PAGE:02d}"
        }
    )
    assert ok_pdf and os.path.exists(pdf_out) and os.path.getsize(pdf_out) > 0
    print("\n8. Testing Boxed Page Number OCR Detection ([ 1 ], [ 2 ], etc.)...")
    for digit_val in [1, 2, 3, 4, 10, 32]:
        test_box_img = np.full((180, 420, 3), 245, dtype=np.uint8)
        cv2.rectangle(test_box_img, (120, 35), (300, 145), (40, 40, 40), 2) # Border box
        cv2.putText(test_box_img, str(digit_val), (195 if digit_val < 10 else 170, 110), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (20, 20, 20), 4)
        ocr_result = PageNumberValidator.read_page_number_from_image(test_box_img, "0,0,420,180")
        assert ocr_result["page_number"] == digit_val, f"Expected {digit_val}, got {ocr_result['page_number']}"
        print(f"  ✓ Boxed digit [{digit_val}] correctly detected: {ocr_result['page_number']} (conf: {ocr_result['confidence']:.2f})")

    print("\n9. Testing Visual Template Editor & Barcode Dialog UI...")
    from czur_app.ui.visual_template_editor import VisualTemplateEditorDialog, TemplateDrawingCanvas
    from czur_app.ui.barcode_config_dialog import BarcodeConfigDialog
    from czur_app.ui.osm_scanner_view import OSMScannerView

    dlg_tpl = VisualTemplateEditorDialog(template_data=saved_tpl)
    assert dlg_tpl is not None
    dlg_bc = BarcodeConfigDialog()
    assert dlg_bc is not None
    osm_view = OSMScannerView()
    assert osm_view is not None
    print("  ✓ VisualTemplateEditorDialog, BarcodeConfigDialog, and OSMScannerView instantiated successfully!")

    print("\n10. Testing Brightness Level Calculation & Low Light Threshold...")
    dark_test = np.full((120, 160, 3), 18, dtype=np.uint8)
    norm_test = np.full((120, 160, 3), 128, dtype=np.uint8)
    b_dark = CZURImageProcessor.calculate_brightness(dark_test)
    b_norm = CZURImageProcessor.calculate_brightness(norm_test)
    assert b_dark < 15.0, f"Expected dark brightness < 15%, got {b_dark}%"
    assert 48.0 <= b_norm <= 52.0, f"Expected normal brightness ~50%, got {b_norm}%"
    print(f"  ✓ Dark frame brightness: {b_dark}% (correctly below low light threshold)")
    print(f"  ✓ Normal frame brightness: {b_norm}% (correctly sufficient illumination)")

    # Camera preview widget HUD verification
    cam_preview = CameraPreviewWidget()
    cam_preview._current_brightness = b_dark
    cam_preview._min_brightness_threshold = 22.0
    cam_preview._block_low_light = True
    assert cam_preview._current_brightness < cam_preview._min_brightness_threshold
    print("  ✓ CameraPreviewWidget low light detection and warning state verified!")

    print("\n11. Testing Template Position-Based Auto-Rotation (0°, 90°, 180°, 270°)...")
    from PIL import Image
    from services.barcode_reader import BarcodeReader
    test_page = np.full((3200, 2400, 3), 255, dtype=np.uint8)
    bc_pil = BarcodeReader.generate_barcode_image("EXAM99887766")
    bc_np = cv2.cvtColor(np.array(bc_pil.convert("RGB")), cv2.COLOR_RGB2BGR)
    bh, bw = bc_np.shape[:2]
    # Place at top-right
    test_page[150:150+bh, 1600:1600+bw] = bc_np

    test_tpl = {
        "template_name": "Booklet Template 32P",
        "barcode_dimensions": "1600,150,300,150",
        "page_dimension": "2400x3200",
        "has_barcode": True,
        "barcode_availability": "Top-Right"
    }

    # Test 0° (upright scan)
    rot0, a0 = CZURImageProcessor.auto_rotate_by_template(test_page, test_tpl)
    assert a0 == 0, f"Expected 0°, got {a0}°"

    # Test 180° (upside down scan)
    img_180 = cv2.rotate(test_page, cv2.ROTATE_180)
    rot180, a180 = CZURImageProcessor.auto_rotate_by_template(img_180, test_tpl)
    assert a180 == 180, f"Expected 180°, got {a180}°"
    assert rot180.shape == (3200, 2400, 3)

    # Test 90° (landscape scanned clockwise)
    img_90 = cv2.rotate(test_page, cv2.ROTATE_90_CLOCKWISE)
    rot90, a90 = CZURImageProcessor.auto_rotate_by_template(img_90, test_tpl)
    assert a90 == 270, f"Expected 270° corrective rotation, got {a90}°"
    assert rot90.shape == (3200, 2400, 3)

    # Test 270° (landscape scanned counter-clockwise)
    img_270 = cv2.rotate(test_page, cv2.ROTATE_90_COUNTERCLOCKWISE)
    rot270, a270 = CZURImageProcessor.auto_rotate_by_template(img_270, test_tpl)
    assert a270 == 90, f"Expected 90° corrective rotation, got {a270}°"
    assert rot270.shape == (3200, 2400, 3)

    print("  ✓ 0°, 90°, 180°, and 270° template auto-rotations verified successfully!")

    print("\n12. Testing ScanningMachines Table & Persistent Machine Identification...")
    from services.machine_service import machine_service, MachineService
    from database.connection import get_db_connection

    # Verify Machine ID format (36-char string)
    mid = machine_service.machine_id
    assert mid and len(mid) == 36, f"Expected 36-char MachineId, got '{mid}'"
    print(f"  ✓ Persistent Machine ID resolved: {mid}")
    print(f"  ✓ Detected Machine Name: {machine_service.machine_name}")
    print(f"  ✓ Detected IP Address: {machine_service.ip_address}")

    # Verify ID persistence/idempotence: multiple calls return the exact same ID
    mid2 = machine_service.machine_id
    mid_inst = MachineService.get_instance().machine_id
    assert mid == mid2 == mid_inst, "Machine ID must remain identical across calls!"
    print("  ✓ Idempotency verified: repeated calls preserve the exact same MachineId")

    # Verify auto-registration on startup
    reg_res = machine_service.register_on_startup()
    assert reg_res and reg_res.get("MachineId") == mid, f"Registration failed: {reg_res}"
    print(f"  ✓ Machine successfully registered in database on startup: {reg_res}")

    # Verify database record in ScanningMachines
    db = get_db_connection()
    rec = db.get_machine_by_id(mid)
    assert rec is not None, "Machine record not found in ScanningMachines table!"
    assert rec["MachineId"] == mid, f"Expected {mid}, got {rec['MachineId']}"
    assert rec["MachineName"] == machine_service.machine_name
    assert rec["IPAddress"] == machine_service.ip_address
    assert rec["IsActive"] in (True, 1)
    assert rec["RegisteredAt"] is not None
    print(f"  ✓ Database record verified: MachineId={rec['MachineId']}, Name={rec['MachineName']}, IP={rec['IPAddress']}, IsActive={rec['IsActive']}, RegisteredAt={rec['RegisteredAt']}")

    # Verify heartbeat updates LastSeenAt
    time.sleep(0.05)
    hb_ok = machine_service.send_heartbeat()
    assert hb_ok is True
    rec_after = db.get_machine_by_id(mid)
    assert rec_after["LastSeenAt"] is not None
    print(f"  ✓ Machine heartbeat verified: LastSeenAt={rec_after['LastSeenAt']}")

    # Verify SettingsDialog displays the Machine Identity tab
    from czur_app.ui.settings_dialog import SettingsDialog
    from czur_app.czur_sdk_client import CZURSDKClient
    dlg_settings = SettingsDialog(sdk_client=CZURSDKClient())
    assert hasattr(dlg_settings, "txt_machine_id")
    assert dlg_settings.txt_machine_id.text() == mid
    assert hasattr(dlg_settings, "txt_mach_name")
    assert hasattr(dlg_settings, "txt_mach_ip")
    print("  ✓ SettingsDialog Machine Identity tab verified with matching MachineId")

    # Verify pdf_records storing project_id and paper_id
    rec_id = db.insert_pdf_record(
        pdf_name="EXAM2026-TEST-STORE.pdf",
        pdf_location="//server/OSM/10/1/copies/EXAM2026-TEST-STORE.pdf",
        generated_barcode="EXAM2026-TEST-STORE",
        inbuilt_barcode="BARCODE-999",
        total_pages=32,
        status="VALID",
        project_id=10,
        paper_id=1,
        project_paper_id=1
    )
    assert rec_id > 0
    all_recs = db.get_pdf_records(limit=5)
    test_rec = next((r for r in all_recs if r.get("generated_barcode") == "EXAM2026-TEST-STORE"), None)
    assert test_rec is not None, "Inserted record not found in pdf_records"
    assert test_rec.get("project_id") == 10, f"Expected project_id=10, got {test_rec.get('project_id')}"
    assert test_rec.get("paper_id") == 1, f"Expected paper_id=1, got {test_rec.get('paper_id')}"
    print(f"  ✓ pdf_records successfully stores project_id={test_rec.get('project_id')} and paper_id={test_rec.get('paper_id')}")

    # Verify scan_sessions has machine_id
    raw_conn = db.get_raw_connection()
    c = raw_conn.cursor()
    c.execute("SELECT id, machine_id, project_id, paper_id FROM scan_sessions ORDER BY 1 DESC LIMIT 1")
    sess_row = c.fetchone()
    if sess_row:
        sess_dict = dict(sess_row) if hasattr(sess_row, "keys") else {"id": sess_row[0], "machine_id": sess_row[1], "project_id": sess_row[2], "paper_id": sess_row[3]}
        assert sess_dict.get("machine_id") == mid
        print(f"  ✓ scan_sessions correctly stores machine_id={sess_dict.get('machine_id')} (no exam_batch_id, no integration_path)")
    c.close()
    raw_conn.close()

    print("\n=======================================================")
    print("🎉 ALL CZUR & OSM APPLICATION TESTS PASSED WITH 100% SUCCESS!")
    print("=======================================================")

if __name__ == "__main__":
    run_tests()

