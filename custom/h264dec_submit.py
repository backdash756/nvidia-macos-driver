"""Release-pinned USERD readback for the x86_64 H.264 NVDEC provider (the H.264 counterpart of hevc_submit.py)."""
import hashlib
import subprocess

KEY = "NM-NVDEC-H264-USERD-READBACK"
# _decode_pending writes GPPut into USERD and rings the doorbell through BAR0 without a read in between. The write can still be on
# its way when the host reads USERD: the picture is never fetched ("TIMEOUT: sem N want N+1 GPGet 0") and the session is lost. Seen
# with three decoding processes at once. EAX still holds the masked next index, so the reload is dropped for the posting read.
INPUT = {
    "libnvdec_h264.dylib": "6068bacc3ef379c87985d28e4e177bd5b0b28f09c4263c4e786bc4bd3d3f16d0",
    "libnvdec_h264_t2d.dylib": "fdfd6e9c356bb4eac42d6841d950db3545cb97e6bcb2b039132d190119a52de3"}
OUTPUT = {
    "libnvdec_h264.dylib": "ac5bbc78c1012ee597a72d098d5688078a037364b07fa92456b1c44b33bde970",
    "libnvdec_h264_t2d.dylib": "6b46dfefdabeccf0ff5f63d362f582a68a3085fc53024b8cce8a85143c099382"}             # after ad-hoc signing
OFFSET = 0x7700
HEAD = bytes.fromhex("418b87d8010000 ffc0 25ff7f0000 418987d8010000 0faef0 498b8f90000000")  # next index; fence; rcx = USERD
RELOAD = bytes.fromhex("418b87d8010000")
PUT = bytes.fromhex("48898d28fdffff 89818c000000 0faef0")                                    # GPPut; fence
READ = bytes.fromhex("8b818c000000 90")                                                      # volatile read of GPPut
RING = bytes.fromhex("418b474c 498b4f38 898190000000")                                       # token -> doorbell
OLD = HEAD + RELOAD + PUT + RING
NEW = HEAD + PUT + READ + RING


def digest(data):
    return hashlib.sha256(data).hexdigest()


def transform(name, data):
    if name not in INPUT or digest(data) != INPUT[name]:
        raise ValueError("Unreviewed H.264 decoder; recheck USERD mapping and submission order")
    if len(OLD) != len(NEW) or data.count(OLD) != 1 or not data.startswith(OLD, OFFSET):
        raise ValueError("Unexpected H.264 submission code")
    return data[:OFFSET] + NEW + data[OFFSET + len(OLD):]


def apply(metal):
    receipt = {}
    for name in INPUT:
        path = metal / name
        if path.is_symlink() or not path.is_file():
            raise ValueError("Expected the staged H.264 decoders")
        subprocess.run(["codesign", "--verify", "--strict", path], check=True)
        path.write_bytes(transform(name, path.read_bytes()))
        subprocess.run(["codesign", "--force", "--sign", "-", path], check=True)
        receipt[name] = digest(path.read_bytes())
    if receipt != OUTPUT:
        raise ValueError(f"Unexpected signed H.264 decoders: {receipt}")
    return {"input": INPUT, "output": receipt}
