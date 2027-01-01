// The math functions Metal promises an accuracy for, and a fused multiply-add that stays one (issue list: docs of NM-PRECISE-MATH).
#import <Foundation/Foundation.h>

// The AIR text with every precise call (air.sin and not air.fast_sin, ...) going to a function that keeps the bounds of the
// Metal specification, defined in the same text. Returns `ll` itself when there is nothing to do. A changed text starts with
// a comment line, so its digest, and with it every cached translation, is another one.
NSString *nvmtl_air_math(NSString *ll);

// What tells a text nvmtl_air_math changed from every other version of it, for a cache that is not keyed by the text; nil
// for an unchanged text.
NSString *nvmtl_air_math_tag(NSString *ll);

// Whether a translation of this text needs nvmtl_spirv_exact_fma: it calls air.fma without fast-math flags.
int nvmtl_air_exact_fma_wanted(const char *ll);

// The module with every Fma instruction marked as not to be rearranged. Without the mark the compiler behind the translator
// turns fma(a, b, -(a * b)), the rest every double-single number is made of, into 0. Returns malloc'd memory, or NULL when
// there is nothing to mark or the module does not read as SPIR-V.
uint8_t *nvmtl_spirv_exact_fma(const uint8_t *spv, size_t len, size_t *out_len);
