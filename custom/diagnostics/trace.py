#!/usr/bin/env python3
"""Capture NullMoth's opt-in kernel trace or inspect a capture."""
import argparse
import ctypes
import json
import os
import pwd
from pathlib import Path
import signal
import struct
import subprocess
import sys
import time

RECORD = struct.Struct("<7Q4I")
MODULES = ("nvaccel", "nvrmfb")
EVENTS = (
    "invalid", "present", "backing", "queue", "worker", "render-ready",
    "flip-return", "transaction-done", "copy-ready", "copy-start", "copy-done",
    "home-return", "accel-retire", "release", "cache-hit", "cache-new", "cache-evict",
    "commit", "accept", "latch", "flip-event", "request", "copy-held", "grant",
    "gpu-mark", "flip-fallback", "topology",
    "hw-vblank", "deliver-vblank", "timer-vblank", "cursor-commit", "head-control", "direct-held",
    "gpu-wait", "display-gate",
)
SYSCTL = "/usr/sbin/sysctl"
FIX = "debug.nvaccel_home_after_copy"
DIRECT = "debug.nvaccel_iop_flip"
SOURCE = "debug.nvaccel_home_source_ready"
SKIP_CONTENDED = "debug.nvaccel_skip_contended_copy"
REQUIRE_FENCE = "debug.nvaccel_require_direct_fence"
FLIP_LATCH = "debug.nvrmfb_flip_latch"
COUNTERS = [
    "debug.nvaccel_iop_flips", "debug.nvaccel_iop_flip_home", "debug.nvaccel_iop_flip_lock",
    "debug.nvaccel_iop_copy_skip", "debug.nvaccel_iop_blank", "debug.nvaccel_iop_async_drop",
    "debug.nvaccel_iop_async_refused", "debug.nvaccel_surface_gpu_timeouts",
    "debug.nvrmfb_flip_latch_late", "debug.nvrmfb_flip_latch_timeouts",
]
lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True)
lib.sysctlbyname.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t),
                            ctypes.c_void_p, ctypes.c_size_t]
lib.mach_absolute_time.restype = ctypes.c_uint64


def snapshot(module):
    buf = ctypes.create_string_buffer(4096 * RECORD.size)
    size = ctypes.c_size_t(len(buf))
    name = f"debug.{module}_flicker_trace".encode()
    if lib.sysctlbyname(name, buf, ctypes.byref(size), None, 0):
        errno = ctypes.get_errno()
        raise OSError(errno, os.strerror(errno), name.decode())
    data = buf.raw[:size.value]
    if len(data) % RECORD.size:
        raise RuntimeError(f"Unknown record layout ({len(data)} bytes)")
    return data


def seconds_per_tick():
    info = (ctypes.c_uint32 * 2)()
    if lib.mach_timebase_info(ctypes.byref(info)) or not info[1]:
        raise RuntimeError("Cannot read the Mach clock timebase")
    return info[0] / info[1] / 1e9


def sysctl_read(name):
    return int(subprocess.check_output([SYSCTL, "-n", name]))


def report(stream):
    for args in (
        ["/usr/sbin/system_profiler", "SPDisplaysDataType"],
        ["/usr/sbin/ioreg", "-l", "-c", "NVRMNVDAFramebuffer", "-r", "-d", "1"],
        [SYSCTL, *COUNTERS],
    ):
        stream.flush()
        subprocess.run(args, stdout=stream, stderr=subprocess.STDOUT, check=True)


def drain(module, out, last, gaps):
    previous = last
    start = None
    data = snapshot(module)
    for offset in range(0, len(data), RECORD.size):
        serial, = struct.unpack_from("<Q", data, offset)
        if serial <= previous:
            continue
        if start is None:
            start = offset
        if serial != last + 1:
            print(module, last + 1, serial - 1, file=gaps, flush=True)
        last = serial
    if start is not None:
        out.write(data[start:])
    return last


def capture(directory, seconds, fix, owner, direct=None, source=None, skip_contended=None,
            require_fence=None, flip_latch=None):
    if os.getuid() != 0:
        raise PermissionError("Capture requires root")
    os.umask(0o077)
    directory.mkdir(mode=0o700)
    enables = [f"debug.{name}_flicker_enable" for name in MODULES]
    previous_fix = sysctl_read(FIX)
    previous_direct = sysctl_read(DIRECT)
    if any(sysctl_read(name) for name in enables):
        raise RuntimeError("Another capture is already enabled")
    with (directory / "start.txt").open("x") as start_report:
        report(start_report)
    last = {}
    for module in MODULES:
        data = snapshot(module)
        last[module] = struct.unpack_from("<Q", data, len(data) - RECORD.size)[0] if data else 0
    values = {name: 0 for name in enables}
    values[FIX] = previous_fix
    if direct is not None:
        values[DIRECT] = previous_direct
    switches = [f"{FIX}={fix}"]
    if direct is not None:
        switches.append(f"{DIRECT}={direct}")
    mode = {"home_after_copy": fix, "direct_flips": previous_direct if direct is None else direct}
    for key, name, value in (
        ("home_source_ready", SOURCE, source),
        ("skip_contended_copy", SKIP_CONTENDED, skip_contended),
        ("require_direct_fence", REQUIRE_FENCE, require_fence),
        ("flip_latch", FLIP_LATCH, flip_latch),
    ):
        if value is not None:
            values[name] = sysctl_read(name)
            switches.append(f"{name}={value}")
            mode[key] = value
    with (directory / "end.txt").open("x") as end_report, (directory / "gaps.txt").open("x") as gaps, (
        directory / "nvaccel.bin"
    ).open("xb") as accel, (directory / "nvrmfb.bin").open("xb") as fb:
        try:
            subprocess.run([SYSCTL, "-w", *(f"{name}=1" for name in enables)], check=True)
            subprocess.run([SYSCTL, "-w", *switches], check=True)
            (directory / "mode.json").write_text(json.dumps(mode) + "\n")
            (directory / "clock.txt").write_text(f"{time.time()} {lib.mach_absolute_time()} {fix}\n")
            if owner:
                for path in directory.iterdir():
                    os.chown(path, owner.pw_uid, owner.pw_gid)
                os.chown(directory, owner.pw_uid, owner.pw_gid)
            deadline = time.monotonic() + seconds
            while time.monotonic() < deadline:
                for module, out in zip(MODULES, (accel, fb)):
                    last[module] = drain(module, out, last[module], gaps)
                time.sleep(0.25)
            for module, out in zip(MODULES, (accel, fb)):
                drain(module, out, last[module], gaps)
        finally:
            subprocess.run([SYSCTL, "-w", *(f"{key}={value}" for key, value in values.items())], check=True)
        report(end_report)


def mark(directory, label):
    with (directory / "marks.txt").open("a") as stream:
        print(lib.mach_absolute_time(), label, file=stream)


def decode(directory, before, after):
    import csv
    import heapq

    epoch, start, _ = (directory / "clock.txt").read_text().split()
    start = int(start)
    scale = seconds_per_tick()

    def rows(module):
        with (directory / f"{module}.bin").open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * RECORD.size), b""):
                for row in RECORD.iter_unpack(chunk):
                    yield row[1], module, row

    writer = csv.writer(sys.stdout)
    writer.writerow(("seconds", "unix", "module", "event", "head_or_pipe", "seq", "sid",
                     "memory", "surface", "address_or_registry_id", "cookie", "detail", "serial"))
    for ticks, module, row in heapq.merge(*(rows(module) for module in MODULES)):
        now = (ticks - start) * scale
        if now < before:
            continue
        if now > after:
            break
        serial, _, sequence, memory, surface, address, cookie, event, head, sid, detail = row
        writer.writerow((f"{now:.6f}", f"{float(epoch)+now:.6f}",
                         module, EVENTS[event], head, sequence, sid, hex(memory), hex(surface),
                         hex(address), cookie, hex(detail), serial))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    collect = modes.add_parser("capture")
    collect.add_argument("directory", type=Path)
    collect.add_argument("--seconds", type=int, default=600)
    collect.add_argument("--home-after-copy", action="store_true")
    collect.add_argument("--owner", type=pwd.getpwnam)
    collect.add_argument("--direct-flips", type=int, choices=(0, 1))
    collect.add_argument("--home-source-ready", type=int, choices=(0, 1))
    collect.add_argument("--skip-contended-copy", type=int, choices=(0, 1))
    collect.add_argument("--require-direct-fence", type=int, choices=(0, 1))
    collect.add_argument("--flip-latch", type=int, choices=(1, 2))
    marker = modes.add_parser("mark")
    marker.add_argument("directory", type=Path)
    marker.add_argument("label")
    read = modes.add_parser("decode")
    read.add_argument("directory", type=Path)
    read.add_argument("--from", type=float, default=-1, dest="start")
    read.add_argument("--until", type=float, default=float("inf"))
    args = parser.parse_args()
    def interrupt(_signum, _frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupt)
    if args.mode == "capture":
        if args.seconds <= 0:
            parser.error("--seconds must be positive")
        if args.home_source_ready and not args.home_after_copy:
            parser.error("--home-source-ready=1 requires --home-after-copy")
        capture(args.directory, args.seconds, int(args.home_after_copy), args.owner,
                args.direct_flips, args.home_source_ready, args.skip_contended_copy,
                args.require_direct_fence, args.flip_latch)
    elif args.mode == "mark":
        mark(args.directory, args.label)
    else:
        decode(args.directory, args.start, args.until)


if __name__ == "__main__":
    main()
