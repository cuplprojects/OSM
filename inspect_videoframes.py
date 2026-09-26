import re
import sys

sys.stdout.reconfigure(encoding='utf-8')

with open('s:/osmtest/czur_sdk_bundle.js', 'r', encoding='utf-8', errors='ignore') as f:
    text = f.read()

# Let's search for video message handler in JS
for m in re.finditer(r'binaryType\s*=\s*["\']arraybuffer["\']', text):
    start = max(0, m.start() - 100)
    end = min(len(text), m.end() + 500)
    print("=== VIDEO WS HANDLER ===")
    print(text[start:end])
