"""The patch site and release gates of h264dec_size.py, and the patched check run natively."""
import ctypes
import mmap
import platform
import struct
import unittest
from unittest.mock import patch

import h264dec_rbsp
import h264dec_size as h

NAME = "libnvdec_h264.dylib"


class Size(unittest.TestCase):
    def sample(self):
        data = bytearray(0xb000)
        struct.pack_into("<I", data, 20, h.CAVE - 32)
        data[h.AT:h.END] = h.OLD
        return bytes(data)

    def test_site(self):
        good = self.sample()
        with patch.dict(h.INPUT, {NAME: h.digest(good)}):
            out = h.transform(NAME, good)
        changed = {n for n in range(len(good)) if good[n] != out[n]}
        self.assertLessEqual(changed, set(range(h.AT, h.END)) | set(range(h.CAVE, h.TEXT)))
        for at, byte in ((h.AT, 0x90), (h.TEXT - 1, 1), (20, 0xff)):   # other code, no room, longer load commands
            bad = bytearray(good)
            bad[at] = byte
            with patch.dict(h.INPUT, {NAME: h.digest(bytes(bad))}), self.assertRaises(ValueError):
                h.transform(NAME, bytes(bad))
        with self.assertRaises(ValueError):
            h.transform(NAME, good)                               # unknown input

    def test_order(self):
        self.assertEqual(h.INPUT, h264dec_rbsp.OUTPUT)

    def test_check(self):
        """Which SPS go on, are refused for their format (with the message's registers) and for their size."""
        if platform.machine() != "x86_64":
            self.skipTest("runs the x86_64 code")
        base = 0x700
        page = mmap.mmap(-1, 0x8000, prot=mmap.PROT_READ | mmap.PROT_WRITE | mmap.PROT_EXEC, flags=mmap.MAP_PRIVATE | mmap.MAP_ANON)
        page[h.AT:h.END] = h.check()
        page[h.CAVE:h.CAVE + len(h.sizes())] = h.sizes()
        for at, value in ((h.GOOD, 1), (h.REFUSE, 2)):
            page[at:at + 7] = b"\xb8" + struct.pack("<I", value) + b"\x5d\xc3"            # mov eax, value; pop rbp; ret
        # FORMAT: eax = 3 if the message's registers hold the SPS fields (1 + 0x100 * ...), packed: eax + ecx * 16 + r8 * 256 + r9 * 4096
        fmt = bytes.fromhex("c1e104 01c8 41c1e008 4401c0 41c1e10c 4401c8 0500001000 5d c3")
        self.assertLessEqual(h.FORMAT + len(fmt), h.REFUSE)
        page[h.FORMAT:h.FORMAT + len(fmt)] = fmt
        entry = b"\x55\x48\x8d\xaf" + struct.pack("<i", 0x600)                            # push rbp; lea rbp, [rdi + 0x600]
        page[base:base + len(entry)] = entry
        page[base + len(entry):base + len(entry) + 5] = b"\xe9" + struct.pack("<i", h.AT - (base + len(entry) + 5))
        call = ctypes.CFUNCTYPE(ctypes.c_uint32, ctypes.c_void_p)(ctypes.addressof(ctypes.c_char.from_buffer(page)) + base)
        frame = (ctypes.c_uint8 * 0x700)()

        def run(width, height, chroma=1, luma=8, depth=8, bypass=0):
            for at, value in ((h.WIDTH[0], width), (h.HEIGHT[0], height), (-0x514, chroma), (-0x510, luma), (-0x50c, depth), (-0x508, bypass)):
                struct.pack_into("<i", frame, 0x600 + at, value)
            return call(ctypes.addressof(frame))
        for size in ((3, 1), (256, 256), (256, 1), (3, 256), (120, 68)):
            self.assertEqual(run(*size), 1, size)
        for size in ((2, 68), (120, 0), (257, 68), (120, 257), (320, 90), (480, 270), (0, 68), (-1, 68), (1, 1)):
            self.assertEqual(run(*size), 2, size)
        for fmt in ((0, 8, 8, 0), (2, 8, 8, 0), (1, 10, 10, 0), (1, 8, 10, 0), (1, 10, 8, 0), (1, 8, 8, 1), (3, 8, 8, 1)):
            self.assertEqual(run(120, 68, *fmt), 0x100000 + fmt[0] + 16 * fmt[1] + 256 * fmt[2] + 4096 * fmt[3], fmt)


if __name__ == "__main__":
    unittest.main()
