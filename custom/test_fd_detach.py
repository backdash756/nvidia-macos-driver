"""Only the jump after the unlock changes, in both encodings, and only in reviewed files."""
import unittest
from unittest.mock import patch

import fd_detach as f


class Detach(unittest.TestCase):
    def test_every_provider(self):
        for name, (_, output, at, pool, detach) in f.PROVIDERS.items():
            self.assertEqual(len(output), 64)
            near = name.startswith("libnvdec")
            good = bytearray(0xe000)
            good[at] = 0xe9 if near else 0xeb
            jump = f.jump(good, at, pool)
            good[at:at + len(jump)] = jump
            good[detach:detach + len(f.DETACH)] = f.DETACH
            good = bytes(good)
            spec = (f.digest(good), output, at, pool, detach)
            with patch.dict(f.PROVIDERS, {name: spec}):
                out = f.transform(name, good)
                with self.assertRaises(ValueError):
                    f.transform(name, out)
            self.assertEqual([n for n in range(len(good)) if good[n] != out[n]], [at + 1])
            self.assertEqual(at + len(jump) + int.from_bytes(out[at + 1:at + len(jump)], "little", signed=True), detach)
            self.assertLess(at, detach)
            self.assertLess(detach, pool)
            for bad in (good[:at] + b"\x90" + good[at + 1:], good[:detach] + b"\0" + good[detach + 1:]):
                with patch.dict(f.PROVIDERS, {name: (f.digest(bad), *spec[1:])}), self.assertRaises(ValueError):
                    f.transform(name, bad)


if __name__ == "__main__":
    unittest.main()
