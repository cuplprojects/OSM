import re
import json
import sys

sys.stdout.reconfigure(encoding='utf-8')

with open('s:/osmtest/czur_sdk_bundle.js', 'r', encoding='utf-8', errors='ignore') as f:
    text = f.read()

# Let's search for JSON-RPC methods like "system.ping", "device.", "camera.", etc.
rpc_methods = set(re.findall(r'["\']([a-zA-Z0-9_]+\.[a-zA-Z0-9_\.]+)["\']', text))
print("=== RPC METHODS FOUND ===")
for m in sorted(rpc_methods):
    print(m)

# Let's search for class definitions or client implementation
print("\n=== SEARCHING FOR SDK CLIENT CLASS / STRUCTURE ===")
# Find classes or objects with methods
for m in re.finditer(r'class\s+([A-Za-z0-9_$]+)', text):
    print("Class:", m.group(1))

# Let's find snippets with method dispatching, auth, device open, scan, etc.
keywords = ["system.ping", "device.list", "device.open", "device.close", "scan", "capture", "preview", "auth"]
for kw in keywords:
    matches = [m.start() for m in re.finditer(re.escape(kw), text)]
    print(f"\nKeyword '{kw}' found {len(matches)} times. First 2 snippets:")
    for idx in matches[:2]:
        start = max(0, idx - 150)
        end = min(len(text), idx + 250)
        print("---")
        print(text[start:end])
