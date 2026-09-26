import re
import json

with open('s:/osmtest/czur_sdk_bundle.js', 'r', encoding='utf-8', errors='ignore') as f:
    text = f.read()

# Look for patterns like method: "..." or "method":"..." or sendRequest("...") or rpc("...")
methods = set(re.findall(r'method\s*:\s*["\']([a-zA-Z0-9_\.]+)["\']', text))
print("All explicit RPC methods:", sorted(list(methods)))

# Let's also look for route names / sections
routes = re.findall(r'to\s*:\s*["\'](/[a-zA-Z0-9_\-]+)["\']', text)
print("\nAll UI Routes in Demo:", sorted(list(set(routes))))

# Let's test a real websocket connection to ws://127.0.0.1:17090
