"""Ordered, release-pinned transforms of closed video providers."""
import subprocess

import fd_detach
import h264_dpb
import h264_zero
import h264dec_rbsp
import h264dec_size
import h264dec_submit
import hevc_submit
import nvenc_sessions
import nvenc_submit
from port import sha256

# Order follows the binary dependencies, independently of source commit order.
STEPS = (nvenc_submit, hevc_submit, h264_zero, h264dec_submit, h264_dpb,
         fd_detach, h264dec_rbsp, h264dec_size, nvenc_sessions)

OUTPUTS = {
    nvenc_submit.KEY: {name: spec[1] for name, spec in nvenc_submit.PROVIDERS.items()},
    hevc_submit.KEY: {hevc_submit.LIB: hevc_submit.OUTPUT},
    h264_zero.KEY: {h264_zero.NAME: h264_zero.OUTPUT},
    h264dec_submit.KEY: h264dec_submit.OUTPUT,
    h264_dpb.KEY: h264_dpb.OUTPUT,
    fd_detach.KEY: {name: spec[1] for name, spec in fd_detach.PROVIDERS.items()},
    h264dec_rbsp.KEY: h264dec_rbsp.OUTPUT,
    h264dec_size.KEY: h264dec_size.OUTPUT,
}


def active(patches):
    return [step for step in STEPS
            if patches.get(step.KEY, {}).get("state") in {"applied", "adapted"}]


def expected(patches):
    final = {}
    for step in active(patches):
        final.update(OUTPUTS.get(step.KEY, {}))
    return final


def inspect(metal, patches):
    final = expected(patches)
    for name, digest in final.items():
        path = metal / name
        if path.is_symlink() or not path.is_file() or sha256(path) != digest:
            raise ValueError(f"{name}: final provider hash differs from reviewed chain")
        subprocess.run(["codesign", "--verify", "--strict", path], check=True)
    copies = nvenc_sessions.inspect(metal) if nvenc_sessions in active(patches) else {}
    return {"steps": [step.KEY for step in active(patches)], "final": final, "copies": copies}


def apply(metal, patches):
    for step in active(patches):
        if step is hevc_submit:
            step.apply(metal / step.LIB)
        else:
            step.apply(metal)
    return inspect(metal, patches)
