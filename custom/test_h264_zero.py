"""Verify the streaming zero fill: the one redirected call, the release gate, and the loop itself on real memory."""
import pathlib
import subprocess
import tempfile
import unittest

import h264_zero as h

RUN = r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
static const unsigned char code[] = { CODE };
int main(void) {
    void *x = mmap(0, 4096, PROT_READ | PROT_WRITE, MAP_ANON | MAP_PRIVATE, -1, 0);
    memcpy(x, code, sizeof code); mprotect(x, 4096, PROT_READ | PROT_EXEC);
    void (*fill)(void *, size_t) = (void (*)(void *, size_t))x;
    for (size_t n = 0; n <= 3 * 65536; n += 65536) {
        unsigned char *p; if (posix_memalign((void **)&p, 4096, n + 8192)) return 2;
        memset(p, 0xa5, n + 8192); fill(p + 4096, n);
        for (size_t i = 0; i < n + 8192; i++) if (p[i] != (i >= 4096 && i < 4096 + n ? 0 : 0xa5)) { printf("%zu: %zu\n", n, i); return 1; }
        free(p);
    }
    return 0;
}
'''


class ZeroFill(unittest.TestCase):
    def sample(self):
        old = h.BEFORE + h.rel(h.CALL, h.STUB) + h.AFTER
        at = h.CALL - len(h.BEFORE)
        return bytearray(b"\x90" * at + old + b"\x90" * (h.CAVE - 64 - at - len(old)) + bytes(0xa000 - h.CAVE + 64) + b"tail")

    def patched(self, data):
        before, h.INPUT = h.INPUT, h.digest(data)
        try:
            return h.transform(bytes(data))
        finally:
            h.INPUT = before

    def test_only_the_reviewed_bytes_change(self):
        data = self.sample()
        out = self.patched(data)
        self.assertEqual(len(out), len(data))
        changed = {i for i in range(len(data)) if data[i] != out[i]}
        allowed = set(range(h.CALL, h.CALL + 5)) | set(range(h.CAVE, h.CAVE + len(h.CODE)))
        self.assertTrue(changed and changed <= allowed)
        self.assertEqual(h.CALL + 5 + int.from_bytes(out[h.CALL + 1:h.CALL + 5], "little", signed=True), h.CAVE)
        self.assertLessEqual(h.CAVE + len(h.CODE), 0xa000)

    def test_refuses_anything_else(self):
        with self.assertRaises(ValueError):
            h.transform(bytes(self.sample()))            # not the reviewed library
        with self.assertRaises(ValueError):
            self.patched(self.patched(self.sample()))    # already patched
        for at in (h.CALL + 1, h.CAVE + 3):
            data = self.sample()
            data[at] ^= 1
            with self.assertRaises(ValueError):
                self.patched(data)

    def test_loop_clears_exactly_its_range(self):
        with tempfile.TemporaryDirectory() as t:
            c = pathlib.Path(t) / "run.c"
            c.write_text(RUN.replace("CODE", ",".join(map(str, h.CODE)), 1))
            subprocess.run(["clang", "-arch", "x86_64", "-O1", c, "-o", c.with_suffix("")], check=True)
            done = subprocess.run([c.with_suffix("")], capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stdout)


if __name__ == "__main__":
    unittest.main()
