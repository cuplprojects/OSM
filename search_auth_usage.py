import re
import sys

sys.stdout.reconfigure(encoding='utf-8')

with open('s:/osmtest/czur_sdk_bundle.js', 'r', encoding='utf-8', errors='ignore') as f:
    text = f.read()

# Let's search for "auth.activate_offline" and "auth.create_session"
for m in re.finditer(r'activate_offline|create_session|auth_key|apiKey|session_token', text):
    start = max(0, m.start() - 150)
    end = min(len(text), m.end() + 250)
    print("--- MATCH ---")
    print(text[start:end])
