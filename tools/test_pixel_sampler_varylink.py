#!/usr/bin/env python3
"""A pixel-sampler variant must hand its source functions' reflection to the pipeline build.

nvmtl_varying_link matches fragment inputs to vertex outputs by reflected name. A variant carries SPIR-V only, so without
the reflection of the functions it was translated from the link step is skipped and a fragment shader that reads fewer
varyings than the vertex shader writes reads the wrong Location (OpenGL rectangle texture drawn with GL_REPLACE).
"""
import pathlib
import re

source = (pathlib.Path(__file__).resolve().parents[1] / 'plugin/NVMTLObjects.m').read_text()
start = source.index('- (NVMTLRenderPipelineState *)nvmtlSamplerPipeline')
body = source[start:source.index('\n}\n', start)]
code = re.sub(r'//[^\n]*', '', body)
create = code.index('newRenderPipelineStateWithDescriptor:')
for variant, origin in (('vs', 'vf'), ('fs', 'ff')):
    made = code.index(f'{variant}->_spirv=')
    inherit = re.search(rf'{variant}->_refl\s*=\s*nvmtl_function_reflection\({origin}\)', code)
    assert inherit, f'the {variant} variant does not inherit the reflection of {origin}'
    assert made < inherit.start() < create, f'{variant} inherits its reflection outside variant construction'
print('test_pixel_sampler_varylink: PASS')
