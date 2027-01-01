/* 32-bit integer vertex data read by a float attribute.
 *
 * Vulkan has SCALED vertex formats for 8 and 16 bits only, so OpenGL's glVertexAttribPointer(GL_INT / GL_UNSIGNED_INT, not
 * normalized) - MTLVertexFormatInt..UInt4 under a float attribute - reached the shader as raw bits. The vertex module gets
 * an integer input of the same width at that location, and every load of it is followed by the conversion the source asked
 * for. An input that is used in any way but a plain load of the whole value is left as it is. */
#ifndef NVMTL_SPV_INT_INPUTS_H
#define NVMTL_SPV_INT_INPUTS_H
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
/* want[location]: 1 = signed, 2 = unsigned, 0 = leave alone. Returns a new module (free() it) and its length in words, or
 * NULL when nothing was changed. */
static uint32_t *nvmtl_spv_int_inputs(const uint32_t *w, size_t nw, const uint8_t want[32], size_t *out_nw)
{
    if (nw < 5 || w[0] != 0x07230203u || !w[3] || w[3] > (1u << 22)) return NULL;
    const uint32_t bound = w[3]; uint32_t *out = NULL; size_t first_fn = 0, loads = 0, vars = 0;
    /* per id: defining word offset of a type or variable, the location + 1, and the conversion for a chosen variable */
    uint32_t *def = calloc(bound, sizeof *def); uint8_t *loc = calloc(bound, 1), *conv = calloc(bound, 1);
    if (!def || !loc || !conv) goto done;
    for (size_t i = 5; i < nw; i += w[i] >> 16) {
        const uint32_t len = w[i] >> 16, op = w[i] & 0xffffu, *a = w + i + 1; if (!len || i + len > nw) goto done;
        if (op == 54) { first_fn = i; break; }
        if (op == 71 && len >= 4 && a[0] < bound && a[1] == 30 && a[2] < 32) loc[a[0]] = (uint8_t)(a[2] + 1);
        else if (op >= 21 && op <= 32 && len >= 2 && a[0] < bound) def[a[0]] = (uint32_t)i;
        else if (op == 59 && len == 4 && a[0] < bound && a[1] < bound && a[2] == 1 && loc[a[1]] && want[loc[a[1]] - 1]) {
            const uint32_t *p = def[a[0]] ? w + def[a[0]] : NULL, *t = p && (p[0] & 0xffffu) == 32 && p[3] < bound && def[p[3]] ? w + def[p[3]] : NULL;
            if (t && (t[0] & 0xffffu) == 23) t = t[2] < bound && def[t[2]] ? w + def[t[2]] : NULL;
            if (t && (t[0] & 0xffffu) == 22) { conv[a[1]] = want[loc[a[1]] - 1]; def[a[1]] = (uint32_t)i; }
        }
    }
    if (!first_fn) goto done;
    for (size_t i = first_fn; i < nw; i += w[i] >> 16) {
        const uint32_t len = w[i] >> 16, op = w[i] & 0xffffu, *a = w + i + 1; if (!len || i + len > nw) goto done;
        /* store, copy memory, the access chains, array length, call, copy object, select, phi: the pointer itself is used */
        if ((op >= 62 && op <= 70) || op == 57 || op == 83 || op == 169 || op == 245)
            for (uint32_t k = 0; k + 1 < len; k++) if (a[k] < bound) conv[a[k]] = 0;
    }
    for (size_t i = first_fn; i < nw; i += w[i] >> 16) if ((w[i] & 0xffffu) == 61 && w[i + 3] < bound && conv[w[i + 3]]) loads++;
    for (uint32_t v = 0; v < bound; v++) vars += conv[v] != 0;
    if (!vars) goto done;
    out = malloc((nw + vars * 15 + loads * 4) * 4); if (!out) goto done;
    uint32_t next = bound, have[3][5] = {{0}}, ptr[3][5] = {{0}}; size_t n = 5; memcpy(out, w, 20);
    /* integer types already declared: a second declaration of the same one is not allowed */
    for (uint32_t v = 0; v < bound; v++) if (def[v] && (w[def[v]] & 0xffffu) == 21 && w[def[v] + 2] == 32) have[w[def[v] + 3] ? 1 : 2][1] = v;
    for (uint32_t v = 0; v < bound; v++) if (def[v] && (w[def[v]] & 0xffffu) == 23 && w[def[v] + 3] <= 4)
        for (int s = 1; s <= 2; s++) if (have[s][1] && w[def[v] + 2] == have[s][1]) have[s][w[def[v] + 3]] = v;
    uint8_t *cnt = loc;   /* the locations are read; from here on: components of a chosen variable */
    for (uint32_t v = 0; v < bound; v++) if (conv[v]) { const uint32_t *t = w + def[w[def[w[def[v] + 1]] + 3]]; cnt[v] = (t[0] & 0xffffu) == 23 ? (uint8_t)t[3] : 1; }
    for (size_t i = 5; i < nw; i += w[i] >> 16) {
        const uint32_t len = w[i] >> 16, op = w[i] & 0xffffu;
        if (i == first_fn) for (uint32_t v = 0; v < bound; v++) if (conv[v]) {
            const int s = conv[v], c = cnt[v];
            if (!have[s][1]) { out[n++] = 4u << 16 | 21; out[n++] = have[s][1] = next++; out[n++] = 32; out[n++] = s == 1; }
            if (!have[s][c]) { out[n++] = 4u << 16 | 23; out[n++] = have[s][c] = next++; out[n++] = have[s][1]; out[n++] = (uint32_t)c; }
            if (!ptr[s][c]) { out[n++] = 4u << 16 | 32; out[n++] = ptr[s][c] = next++; out[n++] = 1; out[n++] = have[s][c]; }
            out[n++] = 4u << 16 | 59; out[n++] = ptr[s][c]; out[n++] = v; out[n++] = 1;
        }
        if (i < first_fn && op == 59 && conv[w[i + 2]]) continue;   /* declared again above, after its type */
        memcpy(out + n, w + i, len * 4);
        if (i >= first_fn && op == 61 && w[i + 3] < bound && conv[w[i + 3]]) {
            const int s = conv[w[i + 3]]; out[n + 1] = have[s][cnt[w[i + 3]]]; out[n + 2] = next; n += len;
            out[n++] = 4u << 16 | (s == 1 ? 111 : 112); out[n++] = w[i + 1]; out[n++] = w[i + 2]; out[n++] = next++;
        } else n += len;
    }
    out[3] = next; *out_nw = n;
done:
    free(def); free(loc); free(conv);
    return out;
}
#endif
