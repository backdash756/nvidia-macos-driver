/* AIR repairs for shaders the translator refuses, or translates with many more texture reads than the source has.
 *
 * Apple's GL front end passes every texture/sampler pair a shader binds to a helper and picks one with a switch, so the
 * helper's texture and sampler are phis. The translator splits the two phis separately: N textures and N samplers give
 * N*N reads per lookup, and above 8 samplers it refuses the shader ("sampler operand is a pointer whose exact sampler
 * state was not recovered"). Apple's GL then draws with the CPU ("Fallback to SW fragment processing because
 * buildPipelineState failed"; Unigine Valley's terrain). The same selection over multisample textures is refused because
 * the read of a selected image is not recognised as a multisample read, and a load of a wider type through a pointer
 * chosen between two byte buffers is refused as a type mismatch (Blackmagic's video format shaders).
 *
 * Each repair is a rewrite of the AIR text into an equivalent form the translator accepts. A module that matches no rule
 * exactly is left alone: the functions return nil and the caller keeps the translator's own answer. */
#ifndef NVMTL_AIR_REPAIR_H
#define NVMTL_AIR_REPAIR_H
#import <Foundation/Foundation.h>
/* A repaired text for a module refused with `why`, or nil. */
NSString *nvmtl_air_repair(NSString *ll, NSString *why);
/* The text with each selected texture/sampler pair read once per pair, or nil when it selects no pair. */
NSString *nvmtl_air_pair_selects(NSString *ll);
/* Texture reads (samples, fetches, gathers) in a SPIR-V module, and texture read calls in an AIR text. */
NSUInteger nvmtl_spirv_texture_reads(const void *spv, size_t bytes);
NSUInteger nvmtl_air_texture_reads(NSString *ll);
/* 1 for a refusal one of the rules is for. */
int nvmtl_air_repair_knows(const char *why);
#endif
