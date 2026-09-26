import re
import sys

sys.stdout.reconfigure(encoding='utf-8')

with open('s:/osmtest/czur_sdk_bundle.js', 'r', encoding='utf-8', errors='ignore') as f:
    text = f.read()

# Let's search for function that builds video WS url
for m in re.finditer(r'function\s+\$v|17091|videoWs', text):
    start = max(0, m.start() - 100)
    end = min(len(text), m.end() + 200)
    print("--- MATCH ---")
    print(text[start:end])
