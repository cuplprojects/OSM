import re
import json

with open('s:/osmtest/czur_sdk_bundle.js', 'r', encoding='utf-8', errors='ignore') as f:
    text = f.read()

# Search for WebSocket creation and communication
print("--- WS Matches Context ---")
for m in re.finditer(r'(?:WebSocket|17090|17091)', text):
    start = max(0, m.start() - 100)
    end = min(len(text), m.end() + 200)
    print(f"[{m.group(0)}] =>", text[start:end])
    print("-" * 40)

# Search for JSON send / command structures
print("\n--- JSON / Send patterns ---")
for m in re.finditer(r'\.send\((.*?)\)', text):
    print("SEND:", m.group(0)[:150])

# Search for function/method definitions related to CZUR SDK
print("\n--- Common method definitions ---")
for m in re.finditer(r'(?:async\s+)?([a-zA-Z0-9_$]+)\s*\(([^)]*)\)\s*\{[^}]*?(?:17090|17091|send|WebSocket)[^}]*?\}', text):
    print("METHOD:", m.group(1), m.group(2))

# Also search for constants, objects or enums
print("\n--- Any string constants that look like message types / commands ---")
all_strings = set(re.findall(r'["\']([a-zA-Z0-9_\:\.\-\/]{3,50})["\']', text))
interesting = [s for s in all_strings if any(k in s.lower() for k in ['cmd', 'action', 'type', 'device', 'camera', 'scan', 'auth', 'preview', 'grab', 'light', 'laser', 'dpi', 'color', 'crop', 'flatten'])]
print("Interesting keywords found:", interesting[:50])
