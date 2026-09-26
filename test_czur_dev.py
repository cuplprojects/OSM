import sys
import os
import cv2

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, r"s:/osmtest")

from czur_app.czur_dll_bridge import CZURDLLBridge

bridge = CZURDLLBridge()
devices = bridge.list_devices()
print(f"Total devices: {len(devices)}")
for d in devices:
    print(f"Device: {d.get('model')} - {d.get('display_name')} (ID: {d.get('device_id')})")

czur_dev = next((d for d in devices if "ET" in d.get("model", "") or "CZUR" in d.get("display_name", "") or d.get("vid") == 1276), None)
if czur_dev:
    print(f"\nOpening CZUR Device: {czur_dev['display_name']} ...")
    res_open = bridge.open_device(czur_dev["device_id"])
    print("Open result:", res_open)
    
    # Test capture
    out_img = r"s:\osmtest\czur_test_capture.jpg"
    res_cap = bridge.capture_image(czur_dev["device_id"], out_img)
    print("Capture result:", res_cap)
    if os.path.exists(out_img):
        print(f"Captured file size: {os.path.getsize(out_img)} bytes!")

    # Close device
    res_close = bridge.close_device(czur_dev["device_id"])
    print("Close result:", res_close)

# Also test OpenCV camera indexes
for idx in [1, 2]:
    cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW)
    if cap.isOpened():
        ret, frame = cap.read()
        if ret and frame is not None:
            print(f"DirectShow Camera index {idx}: Captured frame shape {frame.shape}")
        cap.release()
