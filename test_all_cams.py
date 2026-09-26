import cv2
import os

print("Testing Camera 0, 1, 2 ...")
for idx in [0, 1, 2]:
    cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW)
    if cap.isOpened():
        # Try setting higher resolution
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1920)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 1080)
        ret, frame = cap.read()
        if ret and frame is not None:
            out_file = f"s:/osmtest/cam_test_{idx}.jpg"
            cv2.imwrite(out_file, frame)
            w = cap.get(cv2.CAP_PROP_FRAME_WIDTH)
            h = cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
            print(f"Cam {idx} -> captured {w}x{h}, saved {out_file}")
        cap.release()
