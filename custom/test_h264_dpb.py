"""Run the patched slot bookkeeping natively against a model, and check the patch sites and release gates."""
import ctypes
import mmap
import platform
import random
import struct
import unittest
from unittest.mock import patch

import h264_dpb as h
import h264dec_submit as s

SURFACES, STATE, TABLE = 0xce48, 0xce5c, h.TABLE


def native(code):
    page = mmap.mmap(-1, 4096, prot=mmap.PROT_READ | mmap.PROT_WRITE | mmap.PROT_EXEC, flags=mmap.MAP_PRIVATE | mmap.MAP_ANON)
    page.write(code)
    return page, ctypes.addressof(ctypes.c_char.from_buffer(page))


class Slots(unittest.TestCase):
    def setUp(self):
        if platform.machine() != "x86_64":
            self.skipTest("runs the x86_64 code")
        # plan(session, current): rax = rdi, r12d = esi, a frame so that [rbp-0x2c0] is readable
        enter = bytes.fromhex("55 4889e5 4154 53 4881ecf0020000 4889f8 4189f4")
        leave = bytes.fromhex("4881c4f0020000 5b 415c 5d c3")
        plan = enter + b"\xe8" + struct.pack("<i", len(leave)) + leave
        self.pages = [native(plan + h.CODE)]
        self.plan = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_uint64)(self.pages[0][1])
        # slot(session, surface) -> r10 | r9 << 32, with r9 = 5 on entry
        enter = bytes.fromhex("4889f8 4989f0 41b905000000")
        leave = bytes.fromhex("4489c8 48c1e020 4c09d0 c3")
        slot = enter + b"\xe8" + struct.pack("<i", len(leave)) + leave
        self.pages.append(native(slot + h.CODE[h.SLOT:]))
        self.slot = ctypes.CFUNCTYPE(ctypes.c_uint64, ctypes.c_void_p, ctypes.c_uint64)(self.pages[1][1])

    def test_random_sequences(self):
        rng = random.Random(1)
        for count in [3, 4, 6, 11, 16, 17]:
            session = ctypes.create_string_buffer(struct.unpack_from("<i", h.SITES[0][2], 1)[0])
            struct.pack_into("<i", session, SURFACES, count)
            refs, slots = {}, {}
            for _ in range(4000):
                current = rng.choice([n for n in range(count) if n not in refs])
                for n in range(count):
                    struct.pack_into("<i", session, STATE + 0x18 * n, refs.get(n, 0))
                if rng.random() < .3:          # a stale state of the surface being decoded must not matter
                    struct.pack_into("<i", session, STATE + 0x18 * current, 1)
                before = session.raw
                self.plan(session, current)
                after = session.raw
                self.assertEqual(before[:TABLE], after[:TABLE])
                self.assertEqual(before[TABLE + 17:], after[TABLE + 17:])
                now = {n: self.slot(session, n) for n in refs}
                self.assertTrue(all(v >> 32 == 6 for v in now.values()))
                now = {n: v & 0xffffffff for n, v in now.items()}
                self.assertTrue(all(v < 16 for v in now.values()))
                self.assertEqual(len(set(now.values())), len(now))
                for n in refs:
                    if n in slots:
                        self.assertEqual(now[n], slots[n])        # kept while it is a reference
                slots = now
                if rng.random() < .8:
                    refs[current] = rng.choice([1, 2])
                    slots.pop(current, None)
                if rng.random() < .03:
                    refs.clear()                                  # IDR
                while refs and (len(refs) >= count or rng.random() < .3):
                    refs.pop(rng.choice(list(refs)))
                slots = {n: v for n, v in slots.items() if n in refs}


class Sites(unittest.TestCase):
    def sample(self):
        data = bytearray(b"\xcc" * h.ROOM + bytes(0xb000 - h.ROOM))
        for at, old, _ in h.SITES:
            data[at:at + len(old)] = old
        return bytes(data)

    def test_sites(self):
        good, name = self.sample(), "libnvdec_h264.dylib"
        with patch.dict(h.INPUT, {name: h.digest(good)}):
            out = h.transform(name, good)
        changed = {n for n in range(len(good)) if good[n] != out[n]}
        allowed = {n for at, old, _ in h.SITES for n in range(at, at + len(old))} | set(range(h.CAVE, h.CAVE + len(h.CODE)))
        self.assertLessEqual(changed, allowed)
        for at, target in ((0x71b9, h.CAVE), (0x71f4, h.CAVE + h.SLOT)):
            self.assertEqual(at + 5 + struct.unpack_from("<i", out, at + 1)[0], target)
        for bad in (out, good[:0x71f4] + b"\x90" + good[0x71f5:], good[:-1] + b"\x01"):
            with patch.dict(h.INPUT, {name: h.digest(bad)}), self.assertRaises(ValueError):
                h.transform(name, bad)
        with self.assertRaises(ValueError):
            h.transform(name, good)                               # unknown input

    def test_order(self):
        self.assertEqual(s.OUTPUT, h.INPUT)                       # runs on the output of h264dec_submit.py


if __name__ == "__main__":
    unittest.main()
