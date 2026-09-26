import re
import sys

sys.stdout.reconfigure(encoding='utf-8')

with open('s:/osmtest/czur_sdk_bundle.js', 'r', encoding='utf-8', errors='ignore') as f:
    text = f.read()

# Search for where token is assigned or read from localStorage/env/config
for m in re.finditer(r'(?:token|auth_token|sessionToken|offline|apiKey)', text):
    start = max(0, m.start() - 100)
    end = min(len(text), m.end() + 150)
    s = text[start:end]
    if "localStorage" in s or "token" in s and ("default" in s or "demo" in s or "CZUR" in s or "auth" in s):
        print("--- MATCH ---")
        print(s)
