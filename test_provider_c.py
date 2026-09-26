import ctypes
import os
import json
import sys

sys.stdout.reconfigure(encoding='utf-8')

dll_dir = r"C:\Program Files\CZUR\sdk-open"
os.add_dll_directory(dll_dir)

prov_dll = ctypes.CDLL(os.path.join(dll_dir, "sdk_private_providers.dll"))

# Function signatures
# czur_sdk_private_device_list_json(const char* input_json) -> const char*
# czur_sdk_private_providers_free_string(const char* ptr)

prov_dll.czur_sdk_private_device_list_json.argtypes = [ctypes.c_char_p]
prov_dll.czur_sdk_private_device_list_json.restype = ctypes.c_char_p

prov_dll.czur_sdk_private_twain_status_json.argtypes = [ctypes.c_char_p]
prov_dll.czur_sdk_private_twain_status_json.restype = ctypes.c_char_p

prov_dll.czur_sdk_private_twain_list_json.argtypes = [ctypes.c_char_p]
prov_dll.czur_sdk_private_twain_list_json.restype = ctypes.c_char_p

print("Calling czur_sdk_private_device_list_json...")
res = prov_dll.czur_sdk_private_device_list_json(b"{}")
if res:
    print("Device list result:", res.decode('utf-8', errors='ignore'))
else:
    print("Device list returned NULL")

print("\nCalling czur_sdk_private_twain_status_json...")
res_twain = prov_dll.czur_sdk_private_twain_status_json(b"{}")
if res_twain:
    print("TWAIN status result:", res_twain.decode('utf-8', errors='ignore'))

print("\nCalling czur_sdk_private_twain_list_json...")
res_tlist = prov_dll.czur_sdk_private_twain_list_json(b"{}")
if res_tlist:
    print("TWAIN list result:", res_tlist.decode('utf-8', errors='ignore'))
