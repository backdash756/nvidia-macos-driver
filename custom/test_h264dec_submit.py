"""Check the submission window of the H.264 decoder and its release gate."""
import unittest
from unittest.mock import patch

import h264dec_submit as s


class Submission(unittest.TestCase):
    def test_submission_order(self):
        good, name = bytes(s.OFFSET) + s.OLD + b"tail", "libnvdec_h264.dylib"
        with patch.dict(s.INPUT, {name: s.digest(good)}):
            self.assertEqual(s.transform(name, good), bytes(s.OFFSET) + s.NEW + b"tail")
        # store GPPut, full fence, read GPPut, load the token, ring
        self.assertTrue(s.NEW.endswith(bytes.fromhex("89818c000000 0faef0 8b818c000000 90 418b474c 498b4f38 898190000000")))
        for bad in (bytes(s.OFFSET) + s.NEW + b"tail", good + s.OLD, bytes(len(good))):
            with patch.dict(s.INPUT, {name: s.digest(bad)}), self.assertRaises(ValueError):
                s.transform(name, bad)


if __name__ == "__main__":
    unittest.main()
