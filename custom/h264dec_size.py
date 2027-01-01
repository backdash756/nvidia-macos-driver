"""Release-pinned picture size check of the closed H.264 decoder."""
import hashlib
import struct
import subprocess

import h264dec_rbsp

KEY = "NM-NVDEC-H264-SIZE"
# nvd264_feed refuses what the engine does not decode (bit depth, chroma format, interlace), but takes every picture size. NVDEC
# decodes H.264 from 48x16 to 4096x4096 (measured on an RTX 5080: 32x48 fails, 5120x1440 is wrong): a 5120x1440 screen recording or a 7680x4320 film came out as wrong pictures, without an
# error, so no client went to its software decoder. The check at 0x5078 (progressive 8-bit 4:2:0) is written shorter and goes on in
# the zeroes between the load commands and the code; a size outside is refused like the other formats, without a message of its own.
# Runs after h264dec_rbsp.py.
INPUT = dict(h264dec_rbsp.OUTPUT)
OUTPUT = {
    "libnvdec_h264.dylib": "2a825d177d5440816f4403f18e9fdf6034a38c0101560d95f2b9d3bc5dfb60d5",
    "libnvdec_h264_t2d.dylib": "8fef2efdcc3b1b748dca99b675aef71170221b3937653cfcb7856cf6fd69d497"}                              # after ad-hoc signing
AT, END, GOOD, REFUSE, FORMAT = 0x5078, 0x50ab, 0x50e6, 0x50c5, 0x50ab     # the check; where it goes on, refuses, and says why
CAVE, TEXT = 0x7c0, 0x800                                       # the end of the load commands, the first code
# from RBP: pic_width_in_mbs, pic_height_in_map_units (progressive here), and the lowest of each, in macroblocks
WIDTH, HEIGHT = (-0xe0, 3), (-0xdc, 1)
HIGHEST = 256
OLD = bytes.fromhex("8b85ecfaffff8b8df0faffff89c283f20189ce83f60809d6448b85f4faffff4489c283f20809f2448b8df8faffff4409ca743b")


def check():
    code = bytes.fromhex("8b85ecfaffff 8b8df0faffff 448b85f4faffff 448b8df8faffff"   # eax chroma, ecx luma, r8d chroma depth, r9d bypass
                         "8d50ff 4409ca 8d71f8 09f2 418d70f8 09f2")                  # edx = (eax-1) | r9d | (ecx-8) | (r8d-8)
    code += b"\x75" + struct.pack("b", FORMAT - (AT + len(code) + 2))                # jne: not this format
    code += b"\xe9" + struct.pack("<i", CAVE - (AT + len(code) + 5))
    return code + b"\x90" * (END - AT - len(code))


def sizes():
    code = b""
    for field, lowest in (WIDTH, HEIGHT):                       # mov edx, field; sub edx, lowest; cmp edx, HIGHEST - lowest; ja REFUSE
        code += b"\x8b\x95" + struct.pack("<i", field) + b"\x83\xea" + bytes([lowest]) + b"\x81\xfa" + struct.pack("<I", HIGHEST - lowest)
        code += b"\x0f\x87" + struct.pack("<i", REFUSE - (CAVE + len(code) + 6))
    return code + b"\xe9" + struct.pack("<i", GOOD - (CAVE + len(code) + 5))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def transform(name, data):
    if name not in INPUT or digest(data) != INPUT[name]:
        raise ValueError("Unreviewed H.264 decoder; recheck the format check in nvd264_feed")
    commands = 32 + struct.unpack_from("<I", data, 20)[0]
    new, more = check(), sizes()
    if data[AT:END] != OLD or len(new) != len(OLD) or commands > CAVE or CAVE + len(more) > TEXT or any(data[CAVE:TEXT]):
        raise ValueError("Unexpected code at the format check, or no room for the size check")
    out = bytearray(data)
    out[AT:END] = new
    out[CAVE:CAVE + len(more)] = more
    return bytes(out)


def inspect(metal):
    result = {}
    for name in INPUT:
        path = metal / name
        if path.is_symlink() or digest(path.read_bytes()) != OUTPUT[name]:
            raise ValueError(f"{name}: unexpected signed output {digest(path.read_bytes())}")
        subprocess.run(["codesign", "--verify", "--strict", path], check=True)
        result[name] = {"input": INPUT[name], "output": OUTPUT[name]}
    return result


def apply(metal):
    staged = {}
    for name in INPUT:
        path = metal / name
        if path.is_symlink() or not path.is_file():
            raise ValueError("Expected the staged H.264 decoders")
        subprocess.run(["codesign", "--verify", "--strict", path], check=True)
        staged[path] = transform(name, path.read_bytes())
    for path, data in staged.items():
        path.write_bytes(data)
        subprocess.run(["codesign", "--force", "--sign", "-", path], check=True)
    return inspect(metal)
