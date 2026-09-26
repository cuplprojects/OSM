import re
import json

with open('s:/osmtest/czur_sdk_bundle.js', 'r', encoding='utf-8', errors='ignore') as f:
    text = f.read()

# Let's search for "auth.create_session" and related code in the JS
matches = [m.start() for m in re.finditer(r'auth\.create_session', text)]
for idx in matches:
    start = max(0, idx - 400)
    end = min(len(text), idx + 600)
    print("=== AUTH CREATE SESSION MATCH ===")
    print(text[start:end])

# Also search for "auth.activate_offline"
matches2 = [m.start() for m in re.finditer(r'auth\.activate_offline', text)]
for idx in matches2:
    start = max(0, idx - 200)
    end = min(len(text), idx + 400)
    print("=== AUTH ACTIVATE OFFLINE MATCH ===")
    print(text[start:end])

# Also search for token generation, default tokens, or offline keys in JS or configs
