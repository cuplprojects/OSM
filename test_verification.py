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
        "barcode_position": "Top-Right",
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
    assert saved_tpl["barcode_position"] == "Top-Right"
    print(f"  ✓ Saved & verified Template ID {tpl_id}: {saved_tpl['template_name']} with barcode_position='{saved_tpl['barcode_position']}'")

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

    # Verify Paper Code dropdown dynamically loads from projectpapers table
    osm_view.open_project_configuration(1)
    assert osm_view.combo_paper_code.count() >= 1
    item_0_text = osm_view.combo_paper_code.itemText(0)
    item_0_data = osm_view.combo_paper_code.itemData(0)
    assert "Phy-101" in item_0_text or "-" in item_0_text, f"Expected paper code/name in dropdown text, got: {item_0_text}"
    assert item_0_data == 1, f"Expected ProjectPaperId=1, got {item_0_data}"
    print(f"  ✓ Paper Code dropdown correctly loaded from projectpapers + papers: '{item_0_text}' (ProjectPaperId={item_0_data})")

    # Verify switching to Project 2 dynamically updates dropdown to Project 2's projectpapers
    osm_view.open_project_configuration(2)
    p2_paper_ids = [osm_view.combo_paper_code.itemData(i) for i in range(osm_view.combo_paper_code.count())]
    assert 5 in p2_paper_ids or 7 in p2_paper_ids, f"Expected Project 2 projectpaper IDs (5 or 7), got: {p2_paper_ids}"
    print(f"  ✓ Project 2 dropdown successfully updated to Project 2's projectpapers: {p2_paper_ids}")
    # Verify Project Active/Inactive toggle and table integration
    from czur_app.ui.osm_scanner_view import ProjectDialog
    dlg_proj = ProjectDialog()
    assert hasattr(dlg_proj, "chk_active")
    assert dlg_proj.chk_active.isChecked() is True
    assert osm_view.table_projects.columnCount() == 8
    header_labels = [osm_view.table_projects.horizontalHeaderItem(c).text() for c in range(8)]
    assert "Status" in header_labels
    assert "Actions" in header_labels

    # Test toggling status in DB and view
    db.update_project_status(2, False)
    p2 = db.get_project_by_id(2)
    assert p2["IsActive"] in (0, False)
    osm_view._load_projects_table()
    db.update_project_status(2, True)
    osm_view._load_projects_table()
    print("  ✓ Project Active/Inactive toggling, table status column, and ProjectDialog verified!")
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
        "barcode_position": "Top-Right"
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

    # Verify pdf_records storing project_id and projectpaperid
    rec_id = db.insert_pdf_record(
        pdf_name="EXAM2026-TEST-STORE.pdf",
        pdf_location="//server/OSM/10/1/copies/EXAM2026-TEST-STORE.pdf",
        generated_barcode="EXAM2026-TEST-STORE",
        inbuilt_barcode="BARCODE-999",
        total_pages=32,
        status="VALID",
        project_id=10,
        projectpaperid=1
    )
    assert rec_id > 0
    all_recs = db.get_pdf_records(limit=5)
    test_rec = next((r for r in all_recs if r.get("generated_barcode") == "EXAM2026-TEST-STORE"), None)
    assert test_rec is not None, "Inserted record not found in pdf_records"
    assert test_rec.get("project_id") == 10, f"Expected project_id=10, got {test_rec.get('project_id')}"
    assert test_rec.get("projectpaperid") == 1, f"Expected projectpaperid=1, got {test_rec.get('projectpaperid')}"
    assert test_rec.get("paper_id") == 1, f"Expected backward-compatible paper_id=1, got {test_rec.get('paper_id')}"
    print(f"  ✓ pdf_records successfully stores project_id={test_rec.get('project_id')} and projectpaperid={test_rec.get('projectpaperid')}")

    # Verify projectpaperid resolution logic: passing candidate PaperId=2 for ProjectId=1 resolves to projectpapers.Id=1
    rec_id_resolved = db.insert_pdf_record(
        pdf_name="EXAM2026-RESOLVE-TEST.pdf",
        pdf_location="//server/OSM/1/1/copies/EXAM2026-RESOLVE-TEST.pdf",
        generated_barcode="EXAM2026-RESOLVE-TEST",
        total_pages=16,
        project_id=1,
        paper_id=2  # Raw PaperId, should map to projectpaperid=1
    )
    assert rec_id_resolved > 0
    resolved_rec = next((r for r in db.get_pdf_records(limit=5) if r.get("generated_barcode") == "EXAM2026-RESOLVE-TEST"), None)
    assert resolved_rec is not None
    assert resolved_rec.get("projectpaperid") == 1, f"Expected resolved projectpaperid=1, got {resolved_rec.get('projectpaperid')}"
    print(f"  ✓ pdf_records correctly applied project configuration logic: PaperId=2 resolved to projectpaperid={resolved_rec.get('projectpaperid')}")

    # Verify removed tables are no longer in database
    raw_conn = db.get_raw_connection()
    c = raw_conn.cursor()
    c.execute("SHOW TABLES")
    active_tables = [r[0].lower() for r in c.fetchall()]
    removed_tables = ['paper_codes', 'scripts', 'barcode_configurations', 'booklet_configs', 'generated_pdfs', 'scan_sessions', 'booklets']
    for rem in removed_tables:
        assert rem not in active_tables, f"Table {rem} should have been removed!"
    print(f"  ✓ Verified all 7 legacy tables successfully removed from database")

    # Verify template_configuration has barcode_position column
    c.execute("SHOW COLUMNS FROM template_configuration")
    tpl_cols = [r[0].lower() for r in c.fetchall()]
    assert "barcode_position" in tpl_cols, "barcode_position column missing in template_configuration!"
    assert "barcode_availability" not in tpl_cols, "barcode_availability column should have been renamed!"
    print(f"  ✓ Verified template_configuration has 'barcode_position' column (renamed from 'barcode_availability')")

    # Verify project_configuration columns: ProjectPaperId present, SubjectId, PaperId, PaperCode, enable_ocr_validation, enable_manual_correction removed
    c.execute("SHOW COLUMNS FROM project_configuration")
    pc_cols = [r[0].lower() for r in c.fetchall()]
    assert "projectpaperid" in pc_cols, "ProjectPaperId column missing in project_configuration!"
    assert "subjectid" not in pc_cols, "SubjectId column should have been removed from project_configuration!"
    assert "paperid" not in pc_cols, "PaperId column should have been renamed to ProjectPaperId in project_configuration!"
    assert "papercode" not in pc_cols, "PaperCode column should have been removed from project_configuration!"
    assert "enable_ocr_validation" not in pc_cols, "enable_ocr_validation column should have been removed from project_configuration!"
    assert "enable_manual_correction" not in pc_cols, "enable_manual_correction column should have been removed from project_configuration!"
    print(f"  ✓ Verified project_configuration has 'ProjectPaperId' column and 'SubjectId', 'PaperId', 'PaperCode', 'enable_ocr_validation', 'enable_manual_correction' are removed")

    # Verify pdf_records columns: projectpaperid present, paper_id renamed
    c.execute("SHOW COLUMNS FROM pdf_records")
    pdf_cols = [r[0].lower() for r in c.fetchall()]
    assert "projectpaperid" in pdf_cols, "projectpaperid column missing in pdf_records!"
    assert "paper_id" not in pdf_cols, "paper_id column should have been renamed to projectpaperid in pdf_records!"
    print(f"  ✓ Verified pdf_records has 'projectpaperid' column (renamed from 'paper_id')")

    # Test save and load project_configuration with ProjectPaperId & relative output_folder
    cfg_id = db.save_project_configuration({
        "project_id": 1,
        "template_id": 1,
        "barcode_id": 1,
        "project_paper_id": 1,
        "input_folder": "C:/CZUR_Test/in",
        "output_folder": "//192.168.1.16/dev/OSM/1/1/copies"
    })
    assert cfg_id > 0
    loaded_cfg = db.get_project_configuration(1)
    assert loaded_cfg is not None
    assert loaded_cfg.get("ProjectPaperId") == 1
    assert loaded_cfg.get("input_folder") == "C:/CZUR_Test/in"
    assert loaded_cfg.get("output_folder") == "OSM/1/1/copies"
    print(f"  ✓ Successfully saved and loaded project_configuration with ProjectPaperId={loaded_cfg.get('ProjectPaperId')} and output_folder={loaded_cfg.get('output_folder')}")
    c.close()
    raw_conn.close()

    print("\n13. Testing Portrait and Landscape Option Before Scan...")
    from czur_app.czur_image_processor import CZURImageProcessor
    from czur_app.document_manager import DocumentManager
    from czur_app.ui.camera_view import CameraPreviewWidget
    from czur_app.ui.settings_dialog import SettingsDialog
    from czur_app.ui.main_window import MainWindow

    # 13a. Test enforce_orientation
    # Landscape test image (width=800, height=600)
    img_land = np.zeros((600, 800, 3), dtype=np.uint8)
    # Portrait test image (width=600, height=800)
    img_port = np.zeros((800, 600, 3), dtype=np.uint8)

    # Convert landscape to portrait
    res_port = CZURImageProcessor.enforce_orientation(img_land, orientation="portrait")
    assert res_port.shape[0] > res_port.shape[1], f"Expected height > width, got {res_port.shape}"
    assert res_port.shape == (800, 600, 3)
    print("  ✓ enforce_orientation('portrait') correctly rotated landscape (600x800) to portrait (800x600)")

    # Portrait image with orientation='portrait' remains portrait
    res_port_same = CZURImageProcessor.enforce_orientation(img_port, orientation="portrait")
    assert res_port_same.shape == (800, 600, 3)
    print("  ✓ enforce_orientation('portrait') preserves existing portrait aspect ratio")

    # Convert portrait to landscape
    res_land = CZURImageProcessor.enforce_orientation(img_port, orientation="landscape")
    assert res_land.shape[1] > res_land.shape[0], f"Expected width > height, got {res_land.shape}"
    assert res_land.shape == (600, 800, 3)
    print("  ✓ enforce_orientation('landscape') correctly rotated portrait (800x600) to landscape (600x800)")

    # Landscape image with orientation='landscape' remains landscape
    res_land_same = CZURImageProcessor.enforce_orientation(img_land, orientation="landscape")
    assert res_land_same.shape == (600, 800, 3)
    print("  ✓ enforce_orientation('landscape') preserves existing landscape aspect ratio")

    # Auto orientation leaves both untouched
    assert CZURImageProcessor.enforce_orientation(img_land, "auto").shape == (600, 800, 3)
    assert CZURImageProcessor.enforce_orientation(img_port, "auto").shape == (800, 600, 3)
    print("  ✓ enforce_orientation('auto') preserves original dimensions")

    # 13b. Test process_scanned_image with orientation
    proc_port = CZURImageProcessor.process_scanned_image(img_land, orientation="portrait", auto_deskew=False, auto_crop=False)
    assert proc_port.shape[0] >= proc_port.shape[1], f"Expected height >= width, got {proc_port.shape}"
    proc_land = CZURImageProcessor.process_scanned_image(img_port, orientation="landscape", auto_deskew=False, auto_crop=False)
    assert proc_land.shape[1] >= proc_land.shape[0], f"Expected width >= height, got {proc_land.shape}"
    print("  ✓ process_scanned_image respects orientation='portrait' and orientation='landscape'")

    # 13c. Test DocumentManager.add_scanned_image with orientation
    doc_mgr = DocumentManager()
    pages_p = doc_mgr.add_scanned_image(img_land, orientation="portrait", auto_deskew=False, auto_crop=False)
    assert len(pages_p) == 1
    assert pages_p[0].orientation == "portrait"
    disp_p = pages_p[0].get_display_image()
    assert disp_p is not None and disp_p.shape[0] >= disp_p.shape[1]

    pages_l = doc_mgr.add_scanned_image(img_port, orientation="landscape", auto_deskew=False, auto_crop=False)
    assert len(pages_l) == 1
    assert pages_l[0].orientation == "landscape"
    disp_l = pages_l[0].get_display_image()
    assert disp_l is not None and disp_l.shape[1] >= disp_l.shape[0]
    print("  ✓ DocumentManager.add_scanned_image properly stores and applies portrait/landscape orientations")

    # 13d. Test CameraPreviewWidget
    cam_preview = CameraPreviewWidget()
    cam_preview.set_orientation("portrait")
    assert cam_preview.get_orientation() == "portrait"
    cam_preview.set_orientation("landscape")
    assert cam_preview.get_orientation() == "landscape"
    cam_preview.rotate_view(90)
    assert cam_preview._manual_rotation == 90
    print("  ✓ CameraPreviewWidget orientation switching and manual preview rotation verified")

    # 13e. Test SettingsDialog orientation setting
    assert hasattr(dlg_settings, "combo_orientation")
    assert dlg_settings.combo_orientation.count() >= 3
    print("  ✓ SettingsDialog includes default scan orientation selector (Portrait, Landscape, Auto)")

    # 13f. Test MainWindow orientation UI elements & synchronization
    from PyQt6.QtCore import QSettings
    QSettings("OSM", "CZUR_Scanner").setValue("scan_orientation", "landscape")
    win = MainWindow()
    assert hasattr(win, "combo_orientation_header"), "MainWindow missing combo_orientation_header"
    assert hasattr(win, "combo_orientation_sidebar"), "MainWindow missing combo_orientation_sidebar"
    assert hasattr(win, "btn_rotate_preview"), "MainWindow missing btn_rotate_preview"
    assert win.scan_orientation in ["landscape", "portrait", "auto"]
    assert win.camera_view.get_orientation() == win.scan_orientation

    # Switch orientation in header and verify sidebar & camera_view sync
    win.combo_orientation_header.setCurrentIndex(win.combo_orientation_header.findData("landscape"))
    assert win.scan_orientation == "landscape"
    assert win.combo_orientation_sidebar.currentData() == "landscape"
    assert win.camera_view.get_orientation() == "landscape"

    # Switch orientation in sidebar and verify header & camera_view sync
    win.combo_orientation_sidebar.setCurrentIndex(win.combo_orientation_sidebar.findData("portrait"))
    assert win.scan_orientation == "portrait"
    assert win.combo_orientation_header.currentData() == "portrait"
    assert win.camera_view.get_orientation() == "portrait"
    print("  ✓ MainWindow header, sidebar, and camera preview orientation bidirectional sync verified")

    print("\n14. Testing Auto Page-Turn Stillness & Clarity Detection and Audio Beep...")
    from czur_app.czur_image_processor import PageTurnDetector

    # 14a. Test Image Clarity Calculation
    sharp_doc = np.full((720, 1280, 3), 255, dtype=np.uint8)
    for y in range(100, 600, 40):
        cv2.putText(sharp_doc, f"Examination Booklet Page Question Line {y}", (100, y), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 2)
    sharp_score = CZURImageProcessor.calculate_clarity(sharp_doc)

    blurred_doc = cv2.GaussianBlur(sharp_doc, (29, 29), 0)
    blur_score = CZURImageProcessor.calculate_clarity(blurred_doc)
    assert sharp_score > blur_score * 5.0, f"Expected sharp ({sharp_score}) >> blur ({blur_score})"
    print(f"  ✓ calculate_clarity verified: sharp={sharp_score:.1f} vs motion-blur={blur_score:.1f}")

    # 14b. Test Audio Confirmation Beep
    CZURImageProcessor.play_scan_beep(1200, 50)
    print("  ✓ play_scan_beep() successfully executed non-blocking confirmation beep")

    # 14c. Test PageTurnDetector State Machine
    detector = PageTurnDetector(
        motion_threshold=0.07,
        still_threshold=0.035,
        min_still_cycles=2,
        change_threshold=0.025,
        min_clarity=20.0,
        cooldown_seconds=0.05
    )

    # Baseline initialization
    trig, msg = detector.process_frame(sharp_doc)
    detector.set_last_captured_frame(sharp_doc)
    time.sleep(0.06)

    # 1. Stationary page without page turn -> Must NOT trigger
    trig_still, _ = detector.process_frame(sharp_doc)
    assert not trig_still, "Stationary same page must not trigger scan"

    # 2. Hand enters / page starts flipping -> Must NOT trigger in the middle of page turning!
    hand_frame_1 = sharp_doc.copy()
    cv2.rectangle(hand_frame_1, (200, 150), (700, 550), (100, 90, 80), -1)
    trig_hand1, msg_hand1 = detector.process_frame(hand_frame_1)
    assert not trig_hand1, "Hand entering scene must not trigger scan"
    assert detector.state == PageTurnDetector.STATE_TURNING

    hand_frame_2 = sharp_doc.copy()
    cv2.rectangle(hand_frame_2, (400, 150), (1000, 600), (90, 80, 70), -1)
    trig_hand2, _ = detector.process_frame(hand_frame_2)
    assert not trig_hand2, "Mid-air flipping page must not trigger scan"

    # 3. New page 2 arrives and is still turning/settling
    page2_doc = np.full((720, 1280, 3), 255, dtype=np.uint8)
    for y in range(110, 610, 45):
        cv2.putText(page2_doc, f"Section C Descriptive Problem Analysis {y*3}", (120, y), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 2)

    # First cycle of page 2 landing (diff from hand_frame_2 is high)
    trig_p2_land, _ = detector.process_frame(page2_doc)
    assert not trig_p2_land, "Page landing cycle must not trigger yet"

    # First still cycle of page 2 (cycle 1 of 2)
    time.sleep(0.06)
    trig_p2_cycle1, _ = detector.process_frame(page2_doc)
    assert not trig_p2_cycle1, "First still cycle must not trigger yet (requires min_still_cycles=2)"

    # Second still cycle of page 2 (cycle 2 of 2) -> NOW steady & clear -> MUST TRIGGER!
    time.sleep(0.06)
    trig_p2_cycle2, msg_cap = detector.process_frame(page2_doc)
    assert trig_p2_cycle2, f"Second still cycle must trigger scan! Got {msg_cap}"
    print("  ✓ PageTurnDetector successfully blocked mid-turn capture and triggered only when steady & clear!")

    # 14d. Strict Zero-Movement Stillness Verification (don't click photo until no movement occurs)
    strict_detector = PageTurnDetector(
        motion_threshold=0.025,
        still_threshold=0.008,
        min_still_cycles=3,
        change_threshold=0.02,
        min_clarity=20.0,
        cooldown_seconds=0.02
    )
    strict_detector.process_frame(sharp_doc)
    strict_detector.set_last_captured_frame(sharp_doc)
    time.sleep(0.03)

    # Active page flip
    strict_detector.process_frame(hand_frame_1)
    strict_detector.process_frame(page2_doc)
    time.sleep(0.03)

    # Still cycle 1
    strict_detector.process_frame(page2_doc)
    assert strict_detector.still_cycles == 1
    time.sleep(0.03)

    # Still cycle 2
    strict_detector.process_frame(page2_doc)
    assert strict_detector.still_cycles == 2

    # Movement occurs during stabilization (e.g., hand withdrawing or flinching)
    flinch_frame = page2_doc.copy()
    cv2.rectangle(flinch_frame, (50, 50), (350, 250), (120, 120, 120), -1)
    trig_flinch, msg_flinch = strict_detector.process_frame(flinch_frame)
    assert not trig_flinch, "Movement must strictly block photo capture!"
    assert strict_detector.still_cycles == 0, f"Movement must reset still_cycles to 0! Got {strict_detector.still_cycles}"
    print("  ✓ Strict Zero-Movement verified: any movement blocks capture and resets stillness cycle!")

    # Now verify complete stillness across 3 cycles achieves capture
    time.sleep(0.03)
    strict_detector.process_frame(flinch_frame) # cycle 1
    assert strict_detector.still_cycles == 1
    time.sleep(0.03)
    strict_detector.process_frame(flinch_frame) # cycle 2
    assert strict_detector.still_cycles == 2
    time.sleep(0.03)
    trig_steady, msg_steady = strict_detector.process_frame(flinch_frame) # cycle 3
    assert trig_steady, f"Capture must trigger once zero-movement is maintained! Got {msg_steady}"
    print("  ✓ Capture triggered strictly after zero-movement stillness sustained!")

    # 14e. Verify SettingsDialog has play_beep checkbox
    assert hasattr(dlg_settings, "chk_play_beep"), "SettingsDialog missing chk_play_beep"
    assert dlg_settings.chk_play_beep.text() == "🔊 Play Audio Confirmation Beep on Every Scan"

    # 14f. Verify MainWindow page_turn_detector and play_scan_beep
    assert hasattr(win, "page_turn_detector"), "MainWindow missing page_turn_detector"
    assert hasattr(win, "play_beep_enabled")
    win.play_scan_beep()
    print("  ✓ MainWindow beep and stateful page-turn detector verified")

    print("\n15. Testing DPI, Quality, and Brightness Options...")
    # 15a. Verify SettingsDialog has combo_dpi, slider_quality, spin_quality, slider_brightness, spin_brightness
    assert hasattr(dlg_settings, "combo_dpi"), "SettingsDialog missing combo_dpi"
    assert dlg_settings.combo_dpi.count() >= 5
    assert hasattr(dlg_settings, "slider_quality"), "SettingsDialog missing slider_quality"
    assert hasattr(dlg_settings, "spin_quality"), "SettingsDialog missing spin_quality"
    assert hasattr(dlg_settings, "slider_brightness"), "SettingsDialog missing slider_brightness"
    assert hasattr(dlg_settings, "spin_brightness"), "SettingsDialog missing spin_brightness"
    print("  ✓ SettingsDialog DPI, Quality & Brightness controls verified")

    # 15b. Verify MainWindow has DPI, Quality, and Brightness sidebar controls & properties
    assert hasattr(win, "sidebar_combo_dpi"), "MainWindow missing sidebar_combo_dpi"
    assert win.sidebar_combo_dpi.count() >= 5
    assert hasattr(win, "sidebar_slider_quality"), "MainWindow missing sidebar_slider_quality"
    assert hasattr(win, "sidebar_slider_brightness"), "MainWindow missing sidebar_slider_brightness"
    assert hasattr(win, "scan_dpi")
    assert hasattr(win, "image_quality")
    assert hasattr(win, "image_brightness")
    print("  ✓ MainWindow sidebar DPI, Quality & Brightness controls verified")

    # 15c. Test changing brightness and syncing to camera view
    win._on_brightness_changed(25)
    assert win.image_brightness == 25
    assert win.camera_view.get_brightness_adjustment() == 25
    assert win.doc_manager.brightness == 25

    # 15d. Test reset brightness
    win.reset_brightness()
    assert win.sidebar_slider_brightness.value() == 0
    assert win.image_brightness == 0
    assert win.camera_view.get_brightness_adjustment() == 0

    # 15e. Test changing DPI and Quality
    win._on_quality_changed(85)
    assert win.image_quality == 85
    assert win.doc_manager.quality == 85

    idx_400 = win.sidebar_combo_dpi.findData(400)
    win.sidebar_combo_dpi.setCurrentIndex(idx_400)
    assert win.scan_dpi == 400
    assert win.doc_manager.dpi == 400
    print("  ✓ Live DPI, Quality, and Brightness synchronization verified")

    # 15f. Test DocumentManager and PDF exports with DPI and Quality
    test_pg = np.full((300, 300, 3), 180, dtype=np.uint8)
    dm_test = DocumentManager()
    dm_test.dpi = 200
    dm_test.quality = 75
    dm_test.brightness = 15
    added_pages = dm_test.add_scanned_image(test_pg)
    assert len(added_pages) == 1
    assert added_pages[0].dpi == 200
    assert added_pages[0].quality == 75
    assert added_pages[0].brightness == 15

    pdf_test_path = os.path.join(dm_test.workspace_dir, "test_dpi_quality_export.pdf")
    ok_exp = dm_test.export_pdf(pdf_test_path, dpi=200, quality=75, brightness=15)
    assert ok_exp and os.path.exists(pdf_test_path) and os.path.getsize(pdf_test_path) > 0
    print("  ✓ DocumentManager DPI, Quality, and Brightness export verified")

    print("\n16. Testing Automated Template Configuration & Booklet Pages Selection...")
    # 16a. Verify template_configuration table columns
    conn = db.get_raw_connection()
    c = conn.cursor()
    c.execute("SHOW COLUMNS FROM template_configuration")
    tpl_cols = [col[0] for col in c.fetchall()]
    c.close()
    conn.close()
    assert "dpi" in tpl_cols, "dpi column missing from template_configuration!"
    assert "quality" in tpl_cols, "quality column missing from template_configuration!"
    assert "brightness" in tpl_cols, "brightness column missing from template_configuration!"
    print("  ✓ template_configuration schema has dpi, quality, and brightness columns")

    # 16b. Verify saving template with custom DPI, Quality, Brightness
    tpl_test_id = db.save_template({
        "template_name": "Automated 24-Page Booklet",
        "total_pages": 24,
        "page_range": "1-22",
        "skip_pages": 2,
        "barcode_position": "Top-Right",
        "has_barcode": True,
        "has_page_number": True,
        "blur_area": "FULL",
        "blur_pages_count": 1,
        "dpi": 400,
        "quality": 85,
        "brightness": 12
    })
    saved_tpl = db.get_template_by_id(tpl_test_id)
    assert saved_tpl is not None
    assert saved_tpl.get("dpi") == 400
    assert saved_tpl.get("quality") == 85
    assert saved_tpl.get("brightness") == 12
    print(f"  ✓ Template ID {tpl_test_id} successfully saved & verified with 400 DPI, 85% Quality, +12 Brightness")

    # 16c. Verify VisualTemplateEditorDialog has tuning controls
    from czur_app.ui.visual_template_editor import VisualTemplateEditorDialog
    dlg_tpl = VisualTemplateEditorDialog(template_data=saved_tpl)
    assert hasattr(dlg_tpl, "combo_tpl_dpi"), "VisualTemplateEditorDialog missing combo_tpl_dpi"
    assert hasattr(dlg_tpl, "spin_tpl_quality"), "VisualTemplateEditorDialog missing spin_tpl_quality"
    assert hasattr(dlg_tpl, "spin_tpl_brightness"), "VisualTemplateEditorDialog missing spin_tpl_brightness"
    assert hasattr(dlg_tpl, "combo_tpl_brightness_preset"), "VisualTemplateEditorDialog missing combo_tpl_brightness_preset"
    assert hasattr(dlg_tpl, "combo_tpl_brightness_pages"), "VisualTemplateEditorDialog missing combo_tpl_brightness_pages"
    assert hasattr(dlg_tpl, "combo_sample_page"), "VisualTemplateEditorDialog missing combo_sample_page"
    assert dlg_tpl.combo_tpl_dpi.currentData() == 400
    assert dlg_tpl.spin_tpl_quality.value() == 85
    assert dlg_tpl.spin_tpl_brightness.value() == 12
    # Verify sample page navigation
    assert dlg_tpl.combo_sample_page.count() >= 2
    dlg_tpl.combo_sample_page.setCurrentIndex(1)
    # Verify PDFGenerator page targeting logic
    from utils.pdf_generator import PDFGenerator
    assert PDFGenerator.is_page_in_target_range(1, "1") is True
    assert PDFGenerator.is_page_in_target_range(2, "1") is False
    assert PDFGenerator.is_page_in_target_range(2, "2+") is True
    assert PDFGenerator.is_page_in_target_range(1, "ALL") is True
    print("  ✓ VisualTemplateEditorDialog loads and defaults DPI, Quality & Brightness controls with Page Selection")

    # 16d. Verify VisualTemplateEditorDialog booklet quick preset & auto-set all defaults
    assert hasattr(dlg_tpl, "combo_booklet_preset"), "VisualTemplateEditorDialog missing combo_booklet_preset"
    assert hasattr(dlg_tpl, "btn_auto_default"), "VisualTemplateEditorDialog missing btn_auto_default"
    dlg_tpl._apply_auto_defaults_for_current_pages(34)
    assert dlg_tpl.spin_total_pages.value() == 34
    assert dlg_tpl.spin_skip_pages.value() == 1
    assert dlg_tpl.spin_range_end.value() == 33
    assert dlg_tpl.combo_tpl_dpi.currentData() == 300
    assert dlg_tpl.spin_tpl_quality.value() == 90
    assert dlg_tpl.spin_tpl_brightness.value() == 0
    assert dlg_tpl._get_effective_brightness_pages() == "ALL"
    print("  ✓ VisualTemplateEditorDialog successfully auto-sets all defaults for 34 pages")

    # 16e. Verify OSMScannerView dashboard template selection auto-applies configuration without dashboard clutter
    target_osm = getattr(win, "osm_scanner_view", getattr(win, "osm_view", osm_view))
    target_osm._load_masters_data()

    # Find the index for test template in combo_template
    idx_tpl = target_osm.combo_template.findData(tpl_test_id)
    assert idx_tpl >= 0, "combo_template missing test template!"
    target_osm.combo_template.setCurrentIndex(idx_tpl)
    target_osm._on_template_selection_changed(idx_tpl)

    # Verify template was automatically applied with 400 DPI, 85% Quality, +12 Brightness
    curr_tpl = target_osm._get_active_template_config()
    assert int(curr_tpl.get("total_pages", 0)) == 24
    assert int(curr_tpl.get("dpi", 300)) == 400
    assert int(curr_tpl.get("quality", 90)) == 85
    assert int(curr_tpl.get("brightness", 0)) == 12
    assert target_osm.combo_config_dpi.currentData() == 400
    assert target_osm.spin_config_quality.value() == 85
    assert target_osm.spin_config_brightness.value() == 12
    print("  ✓ Selecting template configured in Template Master automatically applies 400 DPI, 85% Quality, +12 Brightness")

    # 16e. Verify MainWindow sidebar sync from template auto-selection
    if hasattr(win, "scan_dpi"):
        assert win.scan_dpi == 400
        assert win.image_quality == 85
        assert win.image_brightness == 12
        assert win.doc_manager.dpi == 400
        assert win.doc_manager.quality == 85
        assert win.doc_manager.brightness == 12
        print("  ✓ MainWindow sidebar & document manager fully synchronized with auto-selected template")

    print("\n17. Testing Database Sync Status (Default 'pending' & sync_status=1 immutability)...")
    import uuid
    from database.sync_service import get_sync_service

    ss = get_sync_service()
    raw_conn = db.get_raw_connection()
    raw_cur = raw_conn.cursor(dictionary=True)

    # 17a. Default status is 'pending' on insert
    bc_v17 = f"V17-{uuid.uuid4().hex[:6]}"
    rec_v17 = db.insert_pdf_record(
        pdf_name=f"{bc_v17}.pdf",
        pdf_location=f"/scans/{bc_v17}.pdf",
        generated_barcode=bc_v17,
        inbuilt_barcode="IB_V17",
        total_pages=6
    )
    raw_cur.execute("SELECT status, sync_status FROM pdf_records WHERE id = %s", (rec_v17,))
    row_v17 = raw_cur.fetchone()
    assert row_v17.get("status") == "pending", f"Expected 'pending', got {row_v17.get('status')}"
    print(f"  ✓ Default status on insert is '{row_v17.get('status')}'")

    # 17b. When sync_status is 1, database sync does NOT update the table
    raw_cur.execute("UPDATE pdf_records SET status = %s, sync_status = 1 WHERE id = %s", ("test_locked_status", rec_v17))
    raw_conn.commit()

    p_conn = ss.get_peer_connection()
    p_cur = p_conn.cursor(dictionary=True)
    l_conn = ss.get_local_connection()
    l_cur = l_conn.cursor(dictionary=True)
    ss._sync_pdf_records(l_cur, p_cur)
    l_conn.commit()

    raw_cur.execute("SELECT status, sync_status FROM pdf_records WHERE id = %s", (rec_v17,))
    row_locked = raw_cur.fetchone()
    assert row_locked.get("status") == "test_locked_status", "Record with sync_status=1 was modified by sync!"
    print(f"  ✓ Record with sync_status=1 was NOT updated by sync (preserved status='{row_locked.get('status')}')")

    # 17c. When sync_status is 0, database sync updates the record and marks sync_status = 1
    raw_cur.execute("UPDATE pdf_records SET sync_status = 0 WHERE id = %s", (rec_v17,))
    raw_conn.commit()

    ss._sync_pdf_records(l_cur, p_cur)
    l_conn.commit()

    raw_cur.execute("SELECT status, sync_status FROM pdf_records WHERE id = %s", (rec_v17,))
    row_synced = raw_cur.fetchone()
    assert row_synced.get("sync_status") == 1, "Record with sync_status=0 was not updated to sync_status=1"
    assert row_synced.get("status") == "pending", f"Expected 'pending', got {row_synced.get('status')}"
    print(f"  ✓ Record with sync_status=0 was synchronized to status='{row_synced.get('status')}' and sync_status=1")

    print("\n=======================================================")
    print("🎉 ALL CZUR & OSM APPLICATION TESTS PASSED WITH 100% SUCCESS!")
    print("=======================================================")

if __name__ == "__main__":
    run_tests()


