import ctypes
import os
import sys

sys.stdout.reconfigure(encoding='utf-8')

dll_dir = r"C:\Program Files\CZUR\sdk-open"
os.add_dll_directory(dll_dir)

print("Loading sdk_private_auth_c_api.dll...")
try:
    auth_dll = ctypes.CDLL(os.path.join(dll_dir, "sdk_private_auth_c_api.dll"))
    print("Auth DLL loaded successfully!")
except Exception as e:
    print("Auth DLL failed:", e)

print("Loading sdk_private_providers.dll...")
try:
    prov_dll = ctypes.CDLL(os.path.join(dll_dir, "sdk_private_providers.dll"))
    print("Provider DLL loaded successfully!")
except Exception as e:
    print("Provider DLL failed:", e)
