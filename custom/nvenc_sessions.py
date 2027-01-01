"""Put copies of the two Blackwell NVENC providers beside them, one per further session in a process (NVMTLEncoderRate.m)."""
import hashlib
import shutil
import subprocess

KEY = "NM-NVENC-SESSIONS"
# A provider keeps its one engine in static variables. dyld gives every file its own, so a copy is to the first what another
# process is: it refuses a second session by itself, has its own RM client, its own channel and its own USERD. Runs after
# nvenc_submit.py and h264_zero.py and before the bundle is signed: the copies must be the corrected providers.
PROVIDERS = ("libnvenc_h264.dylib", "libnvenc_hevc.dylib")
COPIES = (2, 3)


def names():
    return {f"{name[:-len('.dylib')]}.{n}.dylib": name for name in PROVIDERS for n in COPIES}


def inspect(metal):
    result = {}
    for copy, name in names().items():
        path = metal / copy
        if path.is_symlink() or path.read_bytes() != (metal / name).read_bytes():
            raise ValueError(f"{copy} is not a copy of {name}")
        if path.stat().st_ino == (metal / name).stat().st_ino:
            raise ValueError(f"{copy} is a hard link: dyld would load {name} once")
        result[copy] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def apply(metal):
    for copy, name in names().items():
        subprocess.run(["codesign", "--verify", "--strict", metal / name], check=True)
        if (metal / copy).exists():
            raise ValueError(f"{copy} exists already")
        shutil.copyfile(metal / name, metal / copy)
        shutil.copymode(metal / name, metal / copy)
    return inspect(metal)
