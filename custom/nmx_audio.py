"""Restrict NMXAudio to the two controllers used by the 3.3 reference."""
import plistlib
from pathlib import Path

TARGET_MATCH = "0x00101102 0x7ad08086"


def adjust(plist: Path) -> None:
    data = plistlib.loads(plist.read_bytes())
    if data["CFBundleIdentifier"] != "com.nullmoth.NMXAudio":
        raise ValueError("unexpected NMXAudio bundle")
    personalities = data["IOKitPersonalities"]
    if set(personalities) != {"HDAudio", "HDAudioNVIDIA"}:
        raise ValueError("NMXAudio personalities changed upstream. Review NM-AUDIO-PLIST.")
    generic = personalities["HDAudioNVIDIA"]
    retained = personalities["HDAudio"]
    if (generic.get("IOPCIMatch") != "0x000010de&0x0000ffff"
            or retained.get("IOPCIClassMatch") != "0x04030000&0xffff0000"
            or "IOPCIPrimaryMatch" in retained):
        raise ValueError("NMXAudio device matches changed upstream. Review NM-AUDIO-PLIST.")
    del personalities["HDAudioNVIDIA"]
    retained["IOPCIPrimaryMatch"] = TARGET_MATCH
    plist.write_bytes(plistlib.dumps(data))
