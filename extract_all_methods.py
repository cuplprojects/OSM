import re
import json
import sys

sys.stdout.reconfigure(encoding='utf-8')

with open('s:/osmtest/czur_sdk_bundle.js', 'r', encoding='utf-8', errors='ignore') as f:
    text = f.read()

# Find all sendRequest / to(..., "method_name") / rpc calls
calls = set(re.findall(r'["\']([a-zA-Z0-9_]+\.[a-zA-Z0-9_\.]+)["\']', text))
for c in sorted(calls):
    if any(c.startswith(p) for p in ['system.', 'auth.', 'device.', 'capture.', 'video.', 'image.', 'ocr.', 'recognition.', 'file.', 'sane.', 'twain.', 'storage.']):
        # Find where it's called
        pos = text.find(f'"{c}"')
        if pos == -1:
            pos = text.find(f"'{c}'")
        snippet = ""
        if pos != -1:
            snippet = text[max(0, pos-50):min(len(text), pos+200)].replace('\n', ' ')
        print(f"METHOD: {c}")
        print(f"  Snippet: {snippet}")
        print("-" * 50)
