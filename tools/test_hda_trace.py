#!/usr/bin/env python3
"""Check the read-only HDA snapshot's register widths and unavailable-device guard."""
import pathlib
import subprocess
import tempfile

root = pathlib.Path(__file__).resolve().parents[1]
src = (root / 'kexts/NVRMFB/fb/nvrm-audio-auto.inc').read_text()
trace = src[src.index('void NVRMNVDAFramebuffer::traceHdaController('):
            src.index('void NVRMNVDAFramebuffer::armHdaTrace(')]
assert 'configWrite' not in trace and 'callPlatformFunction' not in trace
assert 'kIOMapInhibitCache | kIOMapReadOnly' in trace
assert 'mapping->getLength() < 0x5e' in trace
assert 'mapping->getPhysicalAddress() != bar' in trace
assert '!= token' in trace and trace.count('nvrmHdaReadable(') == 2
assert 'pci->getFunctionNumber() != 1' in trace and '0x040300' in trace
fixture = r'''
#include <cassert>
#include <cstdio>
#include <utility>
#include <vector>
#include "nvrm-hda-trace.h"
struct Reader {
    std::vector<std::pair<unsigned,unsigned>> accesses;
    unsigned read8(unsigned offset) { accesses.push_back({offset,1}); return offset; }
    unsigned read16(unsigned offset) { accesses.push_back({offset,2}); return offset; }
    unsigned read32(unsigned offset) { accesses.push_back({offset,4}); return offset; }
};
int main() {
    assert(nvrmHdaReadable(0x0406,0x0008));
    assert(!nvrmHdaReadable(0x0404,0x0008));
    assert(!nvrmHdaReadable(0x0406,0x000b));
    assert(!nvrmHdaReadable(0x0406,0xffff));
    assert(!nvrmHdaReadable(0xffff,0x0008));
    auto m64=nvrmMsiLayout(0x0381);
    assert(m64.wide && m64.maskable && m64.data==0xc && m64.mask==0x10 && m64.pending==0x14);
    auto m32=nvrmMsiLayout(0x0101);
    assert(!m32.wide && m32.maskable && m32.data==8 && m32.mask==0xc && m32.pending==0x10);
    auto unmasked=nvrmMsiLayout(1);
    assert(!unmasked.maskable);
    Reader r;
    auto s=nvrmReadHdaSnapshot(r);
    const std::vector<std::pair<unsigned,unsigned>> expected={
        {0x00,2},{0x08,4},{0x0e,2},{0x20,4},{0x24,4},{0x30,4},
        {0x48,2},{0x4a,2},{0x4c,1},{0x4d,1},{0x58,2},{0x5a,2},{0x5c,1},{0x5d,1}};
    assert(r.accesses==expected);
    assert(s.gcap==0 && s.gctl==8 && s.statests==0xe && s.wallclk==0x30);
    assert(s.corbwp==0x48 && s.corbrp==0x4a && s.corbsts==0x4d);
    assert(s.rirbwp==0x58 && s.rintcnt==0x5a && s.rirbctl==0x5c && s.rirbsts==0x5d);
    puts("PASS: HDA snapshot register offsets and widths, unavailable/powered-off decoder guard");
}
'''
with tempfile.TemporaryDirectory() as d:
    d = pathlib.Path(d)
    source = d / 't.cpp'
    source.write_text(fixture)
    subprocess.run(['clang++','-std=c++17','-Wall','-Wextra','-Werror',
                    '-I',str(root/'kexts/NVRMFB/fb'),str(source),'-o',str(d/'t')],check=True)
    subprocess.run([str(d/'t')],check=True)
