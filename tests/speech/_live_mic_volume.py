"""Read and set the Windows capture volume of the default microphone.

The endpoint volume of the default recording device lives in Windows Core
Audio. It is readable and writable without administrator rights, and it is
the slider labelled "Input volume" in the Windows sound settings.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import sys

CLSCTX_ALL = 0x17
CLSID_IMM_DEVICE_ENUMERATOR = "{BCDE0395-E52F-467C-8E3D-C4579291692E}"
IID_IAUDIO_ENDPOINT_VOLUME = "{5CDF2C82-841E-4546-9722-0CF74078229A}"
IID_IMM_DEVICE_ENUMERATOR = "{A95664D2-9614-4F35-A746-DE8DB63617E6}"


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    def __init__(self, text: str) -> None:
        super().__init__()
        ctypes.windll.ole32.CLSIDFromString(ctypes.c_wchar_p(text), ctypes.byref(self))


def _vtable(pointer: ctypes.c_void_p) -> list:
    return ctypes.cast(
        pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))
    ).contents


def main() -> int:
    ctypes.windll.ole32.CoInitialize(None)

    enumerator = ctypes.c_void_p()
    hr = ctypes.windll.ole32.CoCreateInstance(
        ctypes.byref(GUID(CLSID_IMM_DEVICE_ENUMERATOR)),
        None,
        CLSCTX_ALL,
        ctypes.byref(GUID(IID_IMM_DEVICE_ENUMERATOR)),
        ctypes.byref(enumerator),
    )
    if hr != 0:
        print(f"CoCreateInstance failed: {hr:#x}")
        return 1

    # IMMDeviceEnumerator::GetDefaultAudioEndpoint(eCapture=1, eMultimedia=0)
    get_default = ctypes.WINFUNCTYPE(
        ctypes.c_long,
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
    )(_vtable(enumerator)[4])
    device = ctypes.c_void_p()
    hr = get_default(enumerator, 1, 0, ctypes.byref(device))
    if hr != 0:
        print(f"GetDefaultAudioEndpoint failed: {hr:#x}")
        return 1

    # IMMDevice::Activate(iid, dwClsCtx, pActivationParams, ppv)
    activate = ctypes.WINFUNCTYPE(
        ctypes.c_long,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
    )(_vtable(device)[3])
    volume = ctypes.c_void_p()
    hr = activate(
        device,
        ctypes.byref(GUID(IID_IAUDIO_ENDPOINT_VOLUME)),
        CLSCTX_ALL,
        None,
        ctypes.byref(volume),
    )
    if hr != 0:
        print(f"Activate failed: {hr:#x}")
        return 1

    # IAudioEndpointVolume: 7 = SetMasterVolumeLevelScalar,
    # 9 = GetMasterVolumeLevelScalar
    get_master = ctypes.WINFUNCTYPE(
        ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_float)
    )(_vtable(volume)[9])
    set_master = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_float)(
        _vtable(volume)[7]
    )

    level = ctypes.c_float()
    if get_master(volume, ctypes.byref(level)) != 0:
        print("could not read the volume")
        return 1
    print(f"capture volume: {level.value * 100:.0f}%")

    if len(sys.argv) > 1:
        target = float(sys.argv[1]) / 100.0
        if set_master(volume, ctypes.c_float(target)) != 0:
            print("could not set the volume")
            return 1
        level = ctypes.c_float()
        get_master(volume, ctypes.byref(level))
        print(f"capture volume now: {level.value * 100:.0f}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
