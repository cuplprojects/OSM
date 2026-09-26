import re
import sys

sys.stdout.reconfigure(encoding='utf-8')

with open('s:/osmtest/czur_sdk_bundle.js', 'r', encoding='utf-8', errors='ignore') as f:
    text = f.read()

for m in re.finditer(r'activate_offline', text):
    start = max(0, m.start() - 200)
    end = min(len(text), m.end() + 300)
    print("--- ACTIVATE OFFLINE ---")
    print(text[start:end])
