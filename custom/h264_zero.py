"""Release-pinned streaming zero fill for the x86_64 H.264 NVENC provider (runs after nvenc_submit.py)."""
import hashlib
import subprocess

KEY = "NM-NVENC-H264-ZERO-FILL"
NAME = "libnvenc_h264.dylib"
INPUT = "a8158b53a4dac9da0a3d1cae6b610800d405fe1b892046041c5b7336cf4de7c5"   # output of nvenc_submit.py
OUTPUT = "85026be9d69aa7aa22e642fe2a6f6ec101ff9e13bea673a046d8715fbfbfb029"  # after ad-hoc signing
# buf_alloc clears every buffer with bzero through its CPU mapping. Card memory is mapped uncached here, where bzero's
# rep stosb / byte stores run at about 14 MB/s: 2 s at 720p, 6.5 s at 2160p. Only that one call is redirected, to a loop of
# movntps (about 445 MB/s on the same mapping). Mapping type, RM attributes, USERD readback and submission are untouched.
CALL = 0x3929                                  # file offset = vmaddr in __TEXT
BEFORE = bytes.fromhex("488b7b28 48897b08 4c89f6")   # dst = cpu mapping, len = r14 (rounded to 64 KiB)
AFTER = bytes.fromhex("0f57c0")                      # xmm0 is cleared again right after the call
STUB = 0x82b0                                  # ___bzero
CAVE = 0x9d50                                  # zero padding between __unwind_info (ends 0x9d44) and the end of __TEXT
CODE = bytes.fromhex(
    "4885f6 741c 0f57c0"                       # test rsi,rsi; je out; xorps xmm0,xmm0
    "0f2b07 0f2b4710 0f2b4720 0f2b4730"        # 1: movntps xmm0, 0/16/32/48(rdi)
    "4883c740 4883ee40 75e7"                   # add rdi,64; sub rsi,64; jne 1b
    "0faef8 c3")                               # out: sfence; ret


def digest(data):
    return hashlib.sha256(data).hexdigest()


def rel(at, to):
    return b"\xe8" + (to - at - 5).to_bytes(4, "little", signed=True)


def transform(data):
    if digest(data) != INPUT:
        raise ValueError("Unreviewed H.264 provider; review buf_alloc")
    old = BEFORE + rel(CALL, STUB) + AFTER
    if data.count(old) != 1 or not data.startswith(old, CALL - len(BEFORE)):
        raise ValueError("Unexpected buf_alloc window")
    if any(data[CAVE - 12:0xa000]):
        raise ValueError("Padding is not empty")
    data = data[:CALL] + rel(CALL, CAVE) + data[CALL + 5:]
    return data[:CAVE] + CODE + data[CAVE + len(CODE):]


def apply(metal):
    path = metal / NAME
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected the staged H.264 provider")
    subprocess.run(["codesign", "--verify", "--strict", path], check=True)
    path.write_bytes(transform(path.read_bytes()))
    subprocess.run(["codesign", "--force", "--sign", "-", path], check=True)
    out = digest(path.read_bytes())
    if out != OUTPUT:
        raise ValueError("Unexpected signed H.264 output")
    return {"input": INPUT, "output": out}
