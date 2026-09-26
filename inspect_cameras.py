import sys
import os
import json

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, r"s:/osmtest")

from czur_app.czur_dll_bridge import CZURDLLBridge
import cv2

print("=== 1. Testing CZUR Native DLL Bridge device list ===")
bridge = CZURDLLBridge()
devices = bridge.list_devices()
print(f"Found {len(devices)} devices via DLL:")
for d in devices:
    print(json.dumps(d, indent=2))

print("\n=== 2. Testing OpenCV / DirectShow Cameras ===")
# Find all working camera indexes
available_cams = []
for i in range(10):
    cap = cv2.VideoCapture(i, cv2.CAP_DSHOW)
    if cap.isOpened():
        w = cap.get(cv2.CAP_PROP_FRAME_WIDTH)
        h = cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
        available_cams.append((i, w, h))
        cap.release()
print(f"Available DirectShow cameras: {available_cams}")
