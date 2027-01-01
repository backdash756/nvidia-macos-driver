"""Release-pinned fix for the x86_64 H.264 NVDEC provider: a reference keeps its dpb[] slot while it is a reference."""
import hashlib
import subprocess

KEY = "NM-NVDEC-H264-DPB-SLOT"
# The hardware stores the references of a picture by dpb[] slot in its co-located data, and reads them back for temporal direct
# prediction. _decode_pending compacted dpb[] anew for every picture, so a slot could name another picture by then and B pictures
# with direct_spatial_mv_pred_flag = 0 came out damaged. vendor/nvenc/src/dec.c follows the same rule (T8.04).
# libnvdec_h264_t2d.dylib is the same library with another untiling mode (tools/make_nvdec_t2d.py); all offsets are shared.
INPUT = {
    "libnvdec_h264.dylib": "ac5bbc78c1012ee597a72d098d5688078a037364b07fa92456b1c44b33bde970",
    "libnvdec_h264_t2d.dylib": "6b46dfefdabeccf0ff5f63d362f582a68a3085fc53024b8cce8a85143c099382"}
OUTPUT = {
    "libnvdec_h264.dylib": "8b12fa547e7b0f84f1d5e1b75551812e08e00f8287de3cbf81dc37ea8a3c7fdd",
    "libnvdec_h264_t2d.dylib": "5d25e691b1f02deb0f6da518a488044eda206e4b86d1e62aba2ec4fda7ff3a86"}             # after ad-hoc signing
SIZE, TABLE = 0xd788, 0xd788                   # calloc size of the session; one slot number per surface is appended to it
ROOM = 0xa5a0                                  # zero padding behind __unwind_info, up to the end of __TEXT
CAVE = 0xa5b0
CODE = bytes.fromhex(
    # plan: rax = session, r12d = surface being decoded. Forget the slots of surfaces that are no reference any more, collect the
    # slots still taken, then give every new reference the lowest free slot. At most 16 of the 17 surfaces can be references.
    "31d2 31c9 488db05cce0000"                 # xor edx,edx; xor ecx,ecx; lea rsi,[rax+0xce5c] (surface state, 0x18 each)
    "3b8848ce0000 7d2b"                        # 1: cmp ecx,[rax+0xce48] (surface count); jge 2f
    "833e00 7416 4439e1 7411"                  # not a reference, or the current surface: 5f
    "0fb6bc0888d70000 85ff 740d 0fabfa eb08"   # edi = slot+1; 0: 6f; bts edx,edi; jmp 6f
    "c6840888d7000000"                         # 5: slot = none
    "ffc1 4883c618 ebcd"                       # 6: next surface
    "31c9 488db05cce0000"                      # 2: second pass
    "3b8848ce0000 7d34"                        # 3: jge 9f
    "833e00 7427 4439e1 7422"                  # not a reference, or the current surface: 4f
    "80bc0888d7000000 7518"                    # has a slot: 4f
    "89d7 f7d7 81e7feff0100 0fbcff 0fabfa"     # edi = lowest clear bit of 1..16 in edx; mark it
    "4088bc0888d70000"                         # slot+1 = edi
    "ffc1 4883c618 ebc4"                       # 4: next surface
    "488b8d40fdffff c3"                        # 9: displaced mov rcx,[rbp-0x2c0]; ret
    # slot: r8 = surface, r9d = references written so far. r10 = slot, as movslq r10,r9d did with the running number.
    "460fb6940088d70000 41ffca 41ffc1 c3")
SLOT = 0x8b                                    # offset of the second routine


def call(at, to, length):
    return (b"\xe8" + (to - at - 5).to_bytes(4, "little", signed=True)).ljust(length, b"\x90")


SITES = (                                      # file offset = vmaddr in __TEXT
    (0x18f3, bytes.fromhex("be88d70000"), bytes.fromhex("bea0d70000")),          # calloc(1, 0xd7a0)
    (0x71b9, bytes.fromhex("488b8d40fdffff"), call(0x71b9, CAVE, 7)),             # before the loop over the surfaces
    (0x71f4, bytes.fromhex("4d63d1 41ffc1"), call(0x71f4, CAVE + SLOT, 6)))       # movslq r10,r9d; inc r9d


def digest(data):
    return hashlib.sha256(data).hexdigest()


def transform(name, data):
    if name not in INPUT or digest(data) != INPUT[name]:
        raise ValueError("Unreviewed H.264 decoder; review the dpb[] loop of _decode_pending")
    if len(CODE) > 0x100 or any(data[ROOM:0xb000]):
        raise ValueError("Padding is not empty")
    data = bytearray(data)
    for at, old, new in SITES:
        if len(old) != len(new) or data[at:at + len(old)] != old:
            raise ValueError(f"Unexpected code at {at:#x}")
        data[at:at + len(new)] = new
    data[CAVE:CAVE + len(CODE)] = CODE
    return bytes(data)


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
