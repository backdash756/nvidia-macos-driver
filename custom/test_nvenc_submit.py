"""Verify the reviewed instruction order, release gate and negative cases."""
from copy import deepcopy
from unittest.mock import patch
import unittest

import nvenc_submit as h
import port


class Submission(unittest.TestCase):
    def test_exact_window(self):
        for spec in h.PROVIDERS.values():
            offset, old, new = h.window(spec)
            sample = bytes(offset) + old + b"tail"
            reviewed = (h.digest(sample), *spec[1:])
            result = h.transform(sample, reviewed)
            self.assertEqual(len(result), len(sample))
            self.assertEqual(result, bytes(offset) + new + b"tail")
            self.assertIn(bytes.fromhex("4189958c000000 0faef0 418b858c000000 6690 8b05"), new)
            self.assertTrue(new.endswith(bytes.fromhex("898190000000")))
            for invalid in [result, sample + old, sample[:-6], bytes(len(sample))]:
                with self.assertRaises(ValueError):
                    h.transform(invalid, (h.digest(invalid), *spec[1:]))
            with self.assertRaises(ValueError):
                h.transform(sample, spec)
            other = next(v for v in h.PROVIDERS.values() if v != spec)
            with self.assertRaises(ValueError):
                h.transform(sample, (reviewed[0], *other[1:]))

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
