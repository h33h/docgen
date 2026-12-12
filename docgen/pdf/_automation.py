"""Non-interactive macOS consent probe. Run in isolation because macOS may block."""

import ctypes as c
import sys


def status(bundle: bytes) -> int:
    services = c.CDLL("/System/Library/Frameworks/CoreServices.framework/CoreServices")
    create = services.AECreateDesc
    create.argtypes = [c.c_uint32, c.c_char_p, c.c_long, c.c_void_p]
    create.restype = c.c_int16
    allowed = services.AEDeterminePermissionToAutomateTarget
    allowed.argtypes = [c.c_void_p, c.c_uint32, c.c_uint32, c.c_bool]
    allowed.restype = c.c_int32
    dispose = services.AEDisposeDesc
    dispose.argtypes = [c.c_void_p]
    dispose.restype = c.c_int16
    # Keep the native AEDesc opaque, allowing room for the type tag and handle.
    desc = c.create_string_buffer(2 * c.sizeof(c.c_void_p))
    code = create(int.from_bytes(b"bund", "big"), bundle, len(bundle), desc)
    if code:
        return code
    wildcard = int.from_bytes(b"****", "big")
    try:
        # Never request consent during discovery or launch the target application.
        return allowed(desc, wildcard, wildcard, False)
    finally:
        dispose(desc)


if __name__ == "__main__":
    print(status(sys.argv[1].encode("ascii")))
