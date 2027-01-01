"""Release-pinned fix of the slice header buffer that all sessions of the closed H.264 decoder share."""
import hashlib
import struct
import subprocess

KEY = "NM-NVDEC-H264-RBSP"
# nvd264_feed unescapes a NAL unit into one static 64 KiB buffer and reads the header from there. Two sessions of a process that
# decode at the same time overwrite each other's: headers are read from the other stream ("frame_num gap (9 after 13)" in a stream
# without one), and the session is dead or its pictures are wrong. Only nvd264_feed uses the buffer, and only until it returns, so
# it goes into its stack frame: the frame grows by the buffer, which lies below the locals (they are addressed from RBP; nothing
# in the function is addressed from RSP). Runs after fd_detach.py, the last correction of these two files so far.
INPUT = {
    "libnvdec_h264.dylib": "e9d0c178c5b10f0b535aa133d65fa3dd00e4ba24083caff25f6741a2b2802024",
    "libnvdec_h264_t2d.dylib": "441ab01bb5734513d55faa9970977ea0268b51968ec7fc0923cc78495c48dcb4"}
OUTPUT = {
    "libnvdec_h264.dylib": "e38014be4a0b4ba547072e94db62e157938264276211538774efdc51b5c489d5",
    "libnvdec_h264_t2d.dylib": "dfacf90ef4897e1f4c63ae8bbcb250a8ca2e79b03439314aac9f2b3ce3fb0f58"}             # after ad-hoc signing
SIZE, FRAME, SAVED, RBSP = 0x10000, 0x4f8, 5 * 8, 0xc3c0       # the buffer; the locals; the pushed registers; the static buffer
BUFFER = -(SAVED + FRAME + SIZE)                                # from RBP: the lowest byte of the new frame
SITES = [                                                       # (offset, old, new), each pair of one length
    (0x2666, b"\x48\x81\xec" + struct.pack("<i", FRAME), b"\x48\x81\xec" + struct.pack("<i", FRAME + SIZE)),             # sub rsp
    (0x26a7, b"\x4c\x8d\x15" + struct.pack("<i", RBSP - 0x26ae), b"\x4c\x8d\x95" + struct.pack("<i", BUFFER)),           # lea r10
    (0x26ff, b"\x4c\x8d\x25" + struct.pack("<i", RBSP - 0x2706), b"\x4c\x8d\xa5" + struct.pack("<i", BUFFER)),           # lea r12
    (0x6448, b"\x48\x81\xc4" + struct.pack("<i", FRAME), b"\x48\x81\xc4" + struct.pack("<i", FRAME + SIZE))]             # add rsp


def digest(data):
    return hashlib.sha256(data).hexdigest()


def transform(name, data):
    if name not in INPUT or digest(data) != INPUT[name]:
        raise ValueError("Unreviewed H.264 decoder; recheck nvd264_feed's frame and its use of rbsp")
    out = bytearray(data)
    for at, old, new in SITES:
        if len(old) != len(new) or data[at:at + len(old)] != old:
            raise ValueError(f"Unexpected code in nvd264_feed at {at:#x}")
        out[at:at + len(old)] = new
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
