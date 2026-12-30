"""Release-pinned x86_64 NVENC USERD readback for both Blackwell providers."""
import hashlib
import subprocess

KEY = "NM-NVENC-USERD-READBACK"
# The first locked fence remains. EDX still holds the masked queue index.
# Replace only the redundant reload, GPPut store and second locked fence.
# Use the same full MFENCE + BAR read as the accepted decoder. The following
# token load overwrites EAX; neither the token nor the engine lock changes.
PATCH = bytes.fromhex("4189958c000000 0faef0 418b858c000000 6690")
PROVIDERS = {
    "libnvenc_h264.dylib": (
        "fb0cd5308c52072fedfdee0b83350294e8081d8628a6af99cb1230999ba73640",
        "a8158b53a4dac9da0a3d1cae6b610800d405fe1b892046041c5b7336cf4de7c5",
        0x428f, "cb79", "366e", "b879", "9979", "fe74"),
    "libnvenc_hevc.dylib": (
        "3d8da379030c0e9927b596b30afa4e0ab911a9070469e4b1a5574679ee1f959a",
        "c290b59a2196b0ed2e7bc77138fd690f02a37b9de1eea70aecd380ac7c9e18b8",
        0x4372, "e898", "538d", "d598", "b698", "1b94"),
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def window(spec):
    _, _, offset, index, mapping, reload, token, doorbell = spec
    head = bytes.fromhex(f"ffc2 81e2ff7f0000 8915{index}0000 f0834c24c000 4c8b2d{mapping}0000")
    put = bytes.fromhex(f"8b05{reload}0000 4189858c000000 f0834c24c000")
    ring = bytes.fromhex(f"8b05{token}0000 488b0d{doorbell}0000 898190000000")
    return offset, head + put + ring, head + PATCH + ring


def transform(data, spec):
    if digest(data) != spec[0]:
        raise ValueError("Unreviewed NVENC provider; review submit ordering")
    offset, old, new = window(spec)
    if len(new) != len(old) or data.count(old) != 1 or not data.startswith(old, offset):
        raise ValueError("Unexpected NVENC submission window")
    return data[:offset] + new + data[offset + len(old):]


def inspect(metal):
    result = {}
    for name, spec in PROVIDERS.items():
        path = metal / name
        if path.is_symlink() or digest(path.read_bytes()) != spec[1]:
            raise ValueError(f"{name}: unexpected signed NVENC output")
        subprocess.run(["codesign", "--verify", "--strict", path], check=True)
        result[name] = {"input": spec[0], "output": spec[1]}
    return result


def apply(metal):
    staged = {}
    for name, spec in PROVIDERS.items():
        path = metal / name
        if path.is_symlink() or not path.is_file():
            raise ValueError("Expected staged NVENC providers")
        subprocess.run(["codesign", "--verify", "--strict", path], check=True)
        staged[path] = transform(path.read_bytes(), spec)
    for path, data in staged.items():
        path.write_bytes(data)
        subprocess.run(["codesign", "--force", "--sign", "-", path], check=True)
    return inspect(metal)
