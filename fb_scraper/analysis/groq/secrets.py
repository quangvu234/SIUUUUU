"""Bảo vệ key bằng Windows DPAPI; hệ khác dùng quyền file riêng của chủ sở hữu."""
import base64
import ctypes
import os
from ctypes import wintypes


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]


def _dpapi(raw, decrypt=False):
    buffer = ctypes.create_string_buffer(raw)
    source = Blob(len(raw), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    target = Blob()
    library = ctypes.WinDLL("crypt32", use_last_error=True)
    function = library.CryptUnprotectData if decrypt else library.CryptProtectData
    function.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                         ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    function.restype = wintypes.BOOL
    if not function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target)):
        raise ValueError("Không mở/lưu được key bằng tài khoản Windows hiện tại.")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    try:
        return ctypes.string_at(target.data, target.size)
    finally:
        kernel.LocalFree(target.data)


def protect(key):
    if os.name == "nt":
        return {"kind": "dpapi", "value": base64.b64encode(_dpapi(key.encode())).decode()}
    return {"kind": "private-file", "value": key}


def unprotect(record):
    if record["kind"] == "dpapi" and os.name == "nt":
        return _dpapi(base64.b64decode(record["value"]), decrypt=True).decode()
    if record["kind"] == "private-file":
        return record["value"]
    raise ValueError("Key này thuộc tài khoản/hệ điều hành khác. Hãy nhập lại key.")
