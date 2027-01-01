"""The session copies are separate files with the providers' bytes."""
from pathlib import Path
import os
import tempfile
import unittest
from unittest.mock import patch

import nvenc_sessions as s


class Copies(unittest.TestCase):
    def test_copies(self):
        with tempfile.TemporaryDirectory() as t, patch.object(s.subprocess, "run"):
            metal = Path(t)
            for name in s.PROVIDERS:
                (metal / name).write_bytes(name.encode())
            self.assertEqual(sorted(s.apply(metal)), ["libnvenc_h264.2.dylib", "libnvenc_h264.3.dylib",
                                                      "libnvenc_hevc.2.dylib", "libnvenc_hevc.3.dylib"])
            with self.assertRaises(ValueError):
                s.apply(metal)
            copy = metal / "libnvenc_h264.2.dylib"
            copy.write_bytes(b"other")
            with self.assertRaises(ValueError):
                s.inspect(metal)
            copy.unlink()
            os.link(metal / "libnvenc_h264.dylib", copy)
            with self.assertRaises(ValueError):
                s.inspect(metal)


if __name__ == "__main__":
    unittest.main()
