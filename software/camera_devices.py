"""Enumerate Windows DirectShow camera names. No filters or streams are opened."""
import ctypes as ct
from uuid import UUID


def names():
    # Windows COM system device enumerator, in DirectShow moniker order.
    ptr = ct.c_void_p
    ref = ct.byref
    ole = ct.WinDLL("ole32")
    auto = ct.WinDLL("oleaut32")
    ole.CoInitializeEx.argtypes = [ptr, ct.c_ulong]
    ole.CoCreateInstance.argtypes = [ptr, ptr, ct.c_ulong, ptr, ptr]
    auto.VariantClear.argtypes = [ptr]

    def guid(s):
        return ct.create_string_buffer(UUID(s).bytes_le)

    def method(obj, index, *types):
        table = ct.cast(obj, ct.POINTER(ct.POINTER(ptr))).contents
        return ct.WINFUNCTYPE(ct.c_long, ptr, *types)(table[index])

    def release(p):
        if p:
            method(p, 2)(p)

    def label(moniker):
        bag = ptr()
        iid = guid("55272A00-42CB-11CE-8135-00AA004BB851")
        bind = method(moniker, 9, ptr, ptr, ptr, ptr)  # IMoniker.BindToStorage
        if bind(moniker, None, None, iid, ref(bag)) != 0:
            return "Unnamed camera"
        # Zero-initialize space for a VARIANT. A BSTR pointer starts at byte 8.
        variant = (ct.c_uint64 * 3)()
        try:
            read = method(bag, 3, ct.c_wchar_p, ptr, ptr)
            if read(bag, "FriendlyName", ref(variant), None) == 0 and variant[0] & 65535 == 8:
                value = ct.c_wchar_p.from_buffer(variant, 8).value
                if value:
                    return value
            return "Unnamed camera"
        finally:
            auto.VariantClear(ref(variant))
            release(bag)

    hr = ole.CoInitializeEx(None, 2)
    if hr not in (0, 1, -2147417850):  # apartment already initialized in another mode
        raise OSError("Windows COM initialization failed")
    enum, items = ptr(), ptr()
    result = []
    try:
        cls = guid("62BE5D10-60EB-11D0-BD3B-00A0C911CE86")
        iid = guid("29840822-5B84-11D0-BD3B-00A0C911CE86")
        category = guid("860BB310-5D01-11D0-BD3B-00A0C911CE86")
        if ole.CoCreateInstance(cls, None, 1, iid, ref(enum)) != 0:
            raise OSError("DirectShow device enumerator unavailable")
        status = method(enum, 3, ptr, ptr, ct.c_ulong)(enum, category, ref(items), 0)
        if status == 1:
            return []
        if status != 0:
            raise OSError("DirectShow could not list cameras")
        get_next = method(items, 3, ct.c_ulong, ptr, ptr)
        while True:
            item = ptr()
            status = get_next(items, 1, ref(item), None)
            if status == 1:
                break
            if status != 0:
                raise OSError("DirectShow device list changed")
            try:
                result.append(label(item))
            finally:
                release(item)
        return result
    finally:
        release(items)
        release(enum)
        if hr in (0, 1):
            ole.CoUninitialize()
