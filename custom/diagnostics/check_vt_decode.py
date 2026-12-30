"""Offline gate for one verbose, instrumented FFmpeg NV12 framemd5 run."""
import argparse
import re
from pathlib import Path


def checksums(text):
    return [line.rsplit(',', 1)[-1].strip() for line in text.splitlines()
            if re.match(r'^0,', line)]


def verify(log, actual, reference, frames, exit_code):
    if exit_code or frames < 1:
        raise ValueError('unsuccessful process or invalid expected frame count')
    events = re.findall(r'VT decoder (create=-?\d+|property=-?\d+ hardware=\d+)', log)
    if not events or events != ['create=0', 'property=0 hardware=1'] * (len(events) // 2):
        raise ValueError('missing or failed VT hardware confirmation')
    if 'pixfmt:videotoolbox_vld' not in log or 'TIMEOUT' in log or 'Failed setup' in log:
        raise ValueError('missing VT filter input or driver failure')
    if not re.search(rf'\b{frames} frames decoded; 0 decode errors', log):
        raise ValueError('unexpected decoder totals')
    output, control = checksums(actual), checksums(reference)
    if len(output) != frames or output != control or any(
            not re.fullmatch('[a-f0-9]{32}', digest) for digest in output):
        raise ValueError('NV12 frame count or content mismatch')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('log', 'actual', 'reference'):
        parser.add_argument(name, type=Path)
    parser.add_argument('frames', type=int)
    parser.add_argument('exit_code', type=int)
    args = parser.parse_args()
    verify(args.log.read_text(), args.actual.read_text(), args.reference.read_text(),
           args.frames, args.exit_code)
    print(f'PASS: {args.frames} NV12 hardware frames')
