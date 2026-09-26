import re
import sys

sys.stdout.reconfigure(encoding='utf-8')

with open('s:/osmtest/czur_sdk_bundle.js', 'r', encoding='utf-8', errors='ignore') as f:
    text = f.read()

# Let's search for the token input box in ConnectionAuthPage
for m in re.finditer(r'placeholder:\"demo-token', text):
    start = max(0, m.start() - 300)
    end = min(len(text), m.end() + 300)
    print("=== DEMO TOKEN INPUT MATCH ===")
    print(text[start:end])
