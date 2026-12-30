"""Offline GB203 HEVC submission fix for the exact reviewed x86_64 release."""
import hashlib
from pathlib import Path
import subprocess

KEY = "NM-HEVC-USERD-READBACK"
OUTPUT = "567d0ef64cad3a9e64bd3b8dde0027e3790c4a59af98772ce811ab20efb6fb45"
LIB = "libnvdec_hevc.dylib"
SOURCE = "64b2353a900dc8bb6feb6c4b0037b948bdcb5d568d4573693cc56f3b7ba1e537"
OFFSET = 0x9bb5
# EAX contains the masked next index. Neither the fence nor loading USERD
# into RCX changes it. Reuse the six bytes spent reloading the same index
# for a volatile GPPut read after the fence, before the BAR0 notification.
HEAD = bytes.fromhex("8b83d8010000 ffc0 25ff7f0000 8983d8010000 0faef0 488b8b90000000")
PUT = bytes.fromhex("48898df8f7ffff 89818c000000 0faef0")
RING = bytes.fromhex("8b434c 488b4b38 898190000000")
OLD = HEAD + bytes.fromhex("8b83d8010000") + PUT + RING
NEW = HEAD + PUT + bytes.fromhex("8b818c000000") + RING


def digest(data):
    return hashlib.sha256(data).hexdigest()


def transform(data):
    if digest(data) != SOURCE:
        raise ValueError("Unreviewed HEVC decoder; recheck USERD mapping and submission order")
    if len(OLD) != len(NEW) or data[OFFSET:OFFSET+len(OLD)] != OLD or data.count(OLD) != 1:
        raise ValueError("Unexpected HEVC submission code")
    return data[:OFFSET] + NEW + data[OFFSET+len(OLD):]


def apply(path):
    path = Path(path)
    if path.name != LIB or path.is_symlink() or not path.is_file():
        raise ValueError("Expected a staged HEVC decoder")
    subprocess.run(["codesign", "--verify", "--strict", path], check=True)
    data = transform(path.read_bytes())
    path.write_bytes(data)
    subprocess.run(["codesign", "--force", "--sign", "-", path], check=True)
    subprocess.run(["codesign", "--verify", "--strict", path], check=True)
    signed = path.read_bytes()
    if digest(signed) != OUTPUT or signed[OFFSET:OFFSET+len(NEW)] != NEW:
        raise ValueError("HEVC readback missing after signing")
    return {"input": SOURCE, "output": digest(signed)}
