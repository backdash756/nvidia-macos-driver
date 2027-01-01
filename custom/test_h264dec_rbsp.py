"""The patch sites and release gates of h264dec_rbsp.py, and the patched frame run natively."""
import ctypes
import mmap
import platform
import struct
import unittest
from unittest.mock import patch

import fd_detach
import h264dec_rbsp as h


class Rbsp(unittest.TestCase):
    def sample(self):
        data = bytearray(0xb000)
        for at, old, _ in h.SITES:
            data[at:at + len(old)] = old
        return bytes(data)

    def test_sites(self):
        good, name = self.sample(), "libnvdec_h264.dylib"
        with patch.dict(h.INPUT, {name: h.digest(good)}):
            out = h.transform(name, good)
        allowed = {n for at, old, _ in h.SITES for n in range(at, at + len(old))}
        self.assertLessEqual({n for n in range(len(good)) if good[n] != out[n]}, allowed)
        for at, old, _ in h.SITES:
            bad = good[:at] + b"\x90" + good[at + 1:]
            with patch.dict(h.INPUT, {name: h.digest(bad)}), self.assertRaises(ValueError):
                h.transform(name, bad)
        with self.assertRaises(ValueError):
            h.transform(name, good)                               # unknown input

    def test_order(self):
        self.assertEqual({n: fd_detach.PROVIDERS[n][1] for n in h.INPUT}, h.INPUT)

    def test_frame(self):
        """The buffer is exactly what the frame grew by: from RSP up to the lowest local."""
        if platform.machine() != "x86_64":
            self.skipTest("runs the x86_64 code")
        sub, r10, r12, add = (new for _, _, new in h.SITES)
        # returns (r10 - rsp) | (r12 - rsp) << 32 in rax and, through rdi, rbp - rsp
        code = bytes.fromhex("55 4889e5 4157 4156 4155 4154 53") + sub + r10 + r12 + bytes.fromhex(
            "4929e2 4929e4 49c1e420 4c89d0 4c09e0 4889e9 4829e1 48890f") + add + bytes.fromhex("5b 415c 415d 415e 415f 5d c3")
        page = mmap.mmap(-1, 4096, prot=mmap.PROT_READ | mmap.PROT_WRITE | mmap.PROT_EXEC, flags=mmap.MAP_PRIVATE | mmap.MAP_ANON)
        page.write(code)
        size = ctypes.c_uint64()
        call = ctypes.CFUNCTYPE(ctypes.c_uint64, ctypes.c_void_p)(ctypes.addressof(ctypes.c_char.from_buffer(page)))
        self.assertEqual(call(ctypes.addressof(size)), 0)
        self.assertEqual(size.value, h.SAVED + h.FRAME + h.SIZE)


if __name__ == "__main__":
    unittest.main()
