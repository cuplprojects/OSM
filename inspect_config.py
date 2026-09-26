import json
import sys

sys.stdout.reconfigure(encoding='utf-8')

with open(r"C:\Program Files\CZUR\sdk-open\configs\device_config_compact.conf", 'r', encoding='utf-8', errors='ignore') as f:
    text = f.read()

print("Config file length:", len(text))
try:
    data = json.loads(text)
    print("Top level keys / models:", list(data.keys()) if isinstance(data, dict) else len(data))
    if isinstance(data, dict):
        for k in list(data.keys())[:15]:
            print(f"  {k}")
except Exception as e:
    print("Not pure JSON, preview:")
    print(text[:500])
