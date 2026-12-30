"""Verify the reviewed instruction order, release gate and negative cases."""
from copy import deepcopy
from unittest.mock import patch
import unittest

import hevc_submit as h
import port


class Submission(unittest.TestCase):
    def test_exact_window(self):
        sample = bytes(h.OFFSET) + h.OLD + b"tail"
        with patch.object(h, 'SOURCE', h.digest(sample)):
            result = h.transform(sample)
        self.assertEqual(len(result), len(sample))
        self.assertEqual(result[:h.OFFSET], bytes(h.OFFSET))
        self.assertEqual(result[h.OFFSET:], h.NEW + b"tail")
        # Store to USERD, full fence, read USERD, load token and ring.
        self.assertTrue(h.NEW.endswith(bytes.fromhex(
            '89818c000000 0faef0 8b818c000000 8b434c 488b4b38 898190000000')))
        for invalid in [result, sample + h.OLD, sample[:-6], bytes(len(sample))]:
            with patch.object(h, 'SOURCE', h.digest(invalid)), self.assertRaises(ValueError):
                h.transform(invalid)
        with self.assertRaises(ValueError):
            h.transform(sample)

    def test_release_review(self):
        version = port.inventory()['reference_version']
        config, plan = port.release(version)
        self.assertIn(h.KEY, plan['patches'])
        altered = deepcopy(config)
        del altered['releases'][version]['patches'][h.KEY]
        with patch('port.inventory', return_value=altered), self.assertRaises(ValueError):
            port.release(version)
        altered['patches'] = [p for p in altered['patches'] if p['id'] != h.KEY]
        with patch('port.inventory', return_value=altered), self.assertRaises(ValueError):
            port.release(version)


if __name__ == '__main__':
    unittest.main()
