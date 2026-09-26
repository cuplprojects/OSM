import re
import sys

sys.stdout.reconfigure(encoding='utf-8')

with open('s:/osmtest/czur_sdk_bundle.js', 'r', encoding='utf-8', errors='ignore') as f:
    text = f.read()

# Let's inspect the entire connectionAuth page component logic
idx = text.find("connectionAuth")
while idx != -1:
    start = max(0, idx - 200)
    end = min(len(text), idx + 800)
    print("=== CONNECTION AUTH BLOCK ===")
    print(text[start:end])
    idx = text.find("connectionAuth", idx + 800)
