import unittest
from check_vt_decode import verify

LOG = """VT decoder create=0
VT decoder property=0 hardware=1
pixfmt:videotoolbox_vld
1 frames decoded; 0 decode errors"""
FRAME = '0, 0, 0, 1, 1382400, ' + 'a' * 32


class DecodeEvidence(unittest.TestCase):
    def test_complete(self):
        verify(LOG, FRAME, FRAME, 1, 0)

    def test_reject_incomplete(self):
        for log in ('', LOG.replace('hardware=1', 'hardware=0'),
                    LOG.replace('property=0', 'property=-12900'),
                    LOG.replace('videotoolbox_vld', 'yuv420p'),
                    LOG + '\nVT decoder create=0', LOG + '\nTIMEOUT'):
            with self.subTest(log=log), self.assertRaises(ValueError):
                verify(log, FRAME, FRAME, 1, 0)
        for actual, frames, rc in [('', 1, 0), (FRAME, 1, 171),
                                   (FRAME, 2, 0), (FRAME.replace('a', 'b'), 1, 0)]:
            with self.assertRaises(ValueError):
                verify(LOG, actual, FRAME, frames, rc)


if __name__ == '__main__':
    unittest.main()
