"""Release-pinned fix of nvrm_xnu_close in the five closed Blackwell video providers: detach a connection before pooling it."""
import hashlib
import subprocess

KEY = "NM-VIDEO-FD-DETACH"
# The providers carry an older nvrm_xnu.c than NVK. Its close put a connection without mappings into the pool while the kext still
# had it bound to the fd number that was given back with close(2). The process soon gets that number again, for a connection of
# another library (Metal's NVK, the other encoder, a decoder): two connections then answer for one fd, nv_xnu_lookup_fd takes the
# first, and the mapping context of the new one lands on the pooled one ("IOConnectMapMemory64 -> 0xe00002c2", a session or an
# allocation fails). nvk/nvk-macos.patch has the fix ("Detach before publishing to the pool"). The code that detaches is in these
# binaries too, for connections that still have mappings, and goes on to the pool when there are none: one jump leads there now.
# Runs after every other correction of these files (h264_dpb.py, hevc_submit.py, h264_zero.py, nvenc_submit.py) and before
# nvenc_sessions.py copies the encoders.
# name: input, output after ad-hoc signing, offset of the jump, its target (the pool), new target (the detach)
PROVIDERS = {
    "libnvdec_h264.dylib": (
        "8b12fa547e7b0f84f1d5e1b75551812e08e00f8287de3cbf81dc37ea8a3c7fdd",
        "e9d0c178c5b10f0b535aa133d65fa3dd00e4ba24083caff25f6741a2b2802024", 0x95dd, 0x9662, 0x9639),
    "libnvdec_h264_t2d.dylib": (
        "5d25e691b1f02deb0f6da518a488044eda206e4b86d1e62aba2ec4fda7ff3a86",
        "441ab01bb5734513d55faa9970977ea0268b51968ec7fc0923cc78495c48dcb4", 0x95dd, 0x9662, 0x9639),
    "libnvdec_hevc.dylib": (
        "567d0ef64cad3a9e64bd3b8dde0027e3790c4a59af98772ce811ab20efb6fb45",
        "adf70dd237fd9fe6c7dab0d1339172743201ea48496ff0b33ff43d02721cbde8", 0xd06d, 0xd0f2, 0xd0c9),
    "libnvenc_h264.dylib": (
        "85026be9d69aa7aa22e642fe2a6f6ec101ff9e13bea673a046d8715fbfbfb029",
        "03d77dbf05a8483407768c2f39b077e4c2ae6c6390f4c76c2a14322b4a0eea45", 0x809e, 0x810a, 0x80e1),
    "libnvenc_hevc.dylib": (
        "c290b59a2196b0ed2e7bc77138fd690f02a37b9de1eea70aecd380ac7c9e18b8",
        "3af7f389fe1836cb67f69aa380a0756d3851a046440556a5377808c28ea8ff32", 0xa7fe, 0xa86a, 0xa841),
}
DETACH = bytes.fromhex("48c745d8feffffff")      # movq $-2, -0x28(%rbp): the start of the detach


def digest(data):
    return hashlib.sha256(data).hexdigest()


def jump(data, at, target):
    """The jump to `target` in the encoding found at `at`, jmp rel8 or jmp rel32."""
    size, op = (2, b"\xeb") if data[at] == 0xeb else (5, b"\xe9")
    return op + (target - at - size).to_bytes(size - 1, "little", signed=True)


def transform(name, data):
    source, _, at, pool, detach = PROVIDERS[name]
    if digest(data) != source:
        raise ValueError(f"Unreviewed {name}; review nvrm_xnu_close")
    old, new = jump(data, at, pool), jump(data, at, detach)
    if data[at:at + len(old)] != old or data[detach:detach + len(DETACH)] != DETACH:
        raise ValueError(f"Unexpected nvrm_xnu_close in {name}")
    return data[:at] + new + data[at + len(new):]


def inspect(metal):
    result = {}
    for name, spec in PROVIDERS.items():
        path = metal / name
        if path.is_symlink() or digest(path.read_bytes()) != spec[1]:
            raise ValueError(f"{name}: unexpected signed output {digest(path.read_bytes())}")
        subprocess.run(["codesign", "--verify", "--strict", path], check=True)
        result[name] = {"input": spec[0], "output": spec[1]}
    return result


def apply(metal):
    staged = {}
    for name in PROVIDERS:
        path = metal / name
        if path.is_symlink() or not path.is_file():
            raise ValueError("Expected the staged video providers")
        subprocess.run(["codesign", "--verify", "--strict", path], check=True)
        staged[path] = transform(name, path.read_bytes())
    for path, data in staged.items():
        path.write_bytes(data)
        subprocess.run(["codesign", "--force", "--sign", "-", path], check=True)
    return inspect(metal)
