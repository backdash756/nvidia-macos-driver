#import "nvmtl_air_math.h"
#include "nvmtl_air_math.inc"

static NSString *const kMark = @"; nullmoth precise math ";   // and eight hex digits of the functions themselves

static NSString *nmp_mark(void) {
    static NSString *mark; static dispatch_once_t once;
    dispatch_once(&once, ^{
        uint32_t h = 2166136261u;
        for (size_t i = 0; i < sizeof nmp_parts / sizeof *nmp_parts; i++) for (const char *p = nmp_parts[i].text; *p; p++) h = (h ^ (uint8_t)*p) * 16777619u;
        mark = [kMark stringByAppendingFormat:@"%08x\n", h];
    });
    return mark;
}
NSString *nvmtl_air_math_tag(NSString *ll) {
    return [ll hasPrefix:kMark] && ll.length > kMark.length + 8 ? [ll substringWithRange:NSMakeRange(kMark.length, 8)] : nil;
}

static NSString *nmp_text(NSString *name) {
    for (size_t i = 0; i < sizeof nmp_parts / sizeof *nmp_parts; i++)
        if (!strcmp(nmp_parts[i].name, name.UTF8String)) return @(nmp_parts[i].text);
    return nil;
}

// name and everything it refers to, each once; an intrinsic the text already declares is left out
static void nmp_need(NSString *name, NSString *ll, NSMutableSet *have, NSMutableString *out) {
    if ([have containsObject:name]) return;
    [have addObject:name];
    NSString *text = nmp_text(name); if (!text) return;
    static NSRegularExpression *ref; static dispatch_once_t once;
    dispatch_once(&once, ^{ ref = [NSRegularExpression regularExpressionWithPattern:@"@([A-Za-z0-9_.]+)" options:0 error:nil]; });
    for (NSTextCheckingResult *m in [ref matchesInString:text options:0 range:NSMakeRange(0, text.length)])
        nmp_need([text substringWithRange:[m rangeAtIndex:1]], ll, have, out);
    if ([text hasPrefix:@"declare"]) {
        NSRegularExpression *there = [NSRegularExpression regularExpressionWithPattern:
            [NSString stringWithFormat:@"^declare [^@\\n]*@%@\\(", [NSRegularExpression escapedPatternForString:name]] options:NSRegularExpressionAnchorsMatchLines error:nil];
        if ([there firstMatchInString:ll options:0 range:NSMakeRange(0, ll.length)]) return;
    }
    [out appendFormat:@"\n%@", text];
}

// The function that stands for air.<fn>.<type>: one scalar call for each lane, half through float.
static NSString *nmp_wrapper(NSString *fn, NSString *type, int lanes, BOOL half) {
    const BOOL sincos = [fn isEqualToString:@"sincos"], two = [@[ @"pow", @"powr", @"atan2", @"fmod" ] containsObject:fn];
    NSString *el = half ? @"half" : @"float", *ty = lanes > 1 ? [NSString stringWithFormat:@"<%d x %@>", lanes, el] : el;
    NSMutableString *s = [NSMutableString stringWithFormat:@"\ndefine internal %@ @nmp.%@.%@(%@ %%x%@) {\nentry:\n", ty, fn, type, ty,
                          sincos ? @", ptr %p" : two ? [NSString stringWithFormat:@", %@ %%y", ty] : @""];
    NSArray *calls = sincos ? @[ @"sin", @"cos" ] : @[ fn ];
    NSMutableArray *result = [NSMutableArray array];
    for (NSString *f in calls) {
        NSString *all = @"poison";
        for (int i = 0; i < lanes; i++) {
            NSMutableArray *args = [NSMutableArray array];
            for (NSString *a in two ? @[ @"x", @"y" ] : @[ @"x" ]) {
                NSString *v = [@"%" stringByAppendingString:a];
                if (lanes > 1) { [s appendFormat:@"  %%%@.%@.%d = extractelement %@ %@, i32 %d\n", f, a, i, ty, v, i]; v = [NSString stringWithFormat:@"%%%@.%@.%d", f, a, i]; }
                if (half) { [s appendFormat:@"  %%%@.%@e.%d = fpext half %@ to float\n", f, a, i, v]; v = [NSString stringWithFormat:@"%%%@.%@e.%d", f, a, i]; }
                [args addObject:[@"float " stringByAppendingString:v]];
            }
            [s appendFormat:@"  %%%@.r.%d = call float @nmp.%@(%@)\n", f, i, f, [args componentsJoinedByString:@", "]];
            NSString *r = [NSString stringWithFormat:@"%%%@.r.%d", f, i];
            if (half) { [s appendFormat:@"  %%%@.t.%d = fptrunc float %@ to half\n", f, i, r]; r = [NSString stringWithFormat:@"%%%@.t.%d", f, i]; }
            if (lanes > 1) { [s appendFormat:@"  %%%@.v.%d = insertelement %@ %@, %@ %@, i32 %d\n", f, i, ty, all, el, r, i]; all = [NSString stringWithFormat:@"%%%@.v.%d", f, i]; }
            else all = r;
        }
        [result addObject:all];
    }
    if (sincos) [s appendFormat:@"  store %@ %@, ptr %%p, align %d\n", ty, result[1], (half ? 2 : 4) * (lanes == 3 ? 4 : lanes)];
    [s appendFormat:@"  ret %@ %@\n}\n", ty, result[0]];
    return s;
}

int nvmtl_air_exact_fma_wanted(const char *ll) {
    for (const char *p = ll; p && (p = strstr(p, "@air.fma.")); p += 9) {
        // the call's line up to here: "%3 = tail call float " has no flag between call and the type; a declaration has no call
        const char *b = p; while (b > ll && b[-1] != '\n') b--;
        const char *c = NULL; for (const char *q = b; (q = strstr(q, "call ")) && q < p; q += 5) c = q + 5;
        if (c && (!strncmp(c, "float ", 6) || !strncmp(c, "half ", 5) || *c == '<')) return 1;
    }
    return 0;
}

NSString *nvmtl_air_math(NSString *ll) {
    static NSRegularExpression *decl; static dispatch_once_t once;
    dispatch_once(&once, ^{
        decl = [NSRegularExpression regularExpressionWithPattern:
            @"^declare [^@\\n]*@air\\.(sin|cos|tan|sincos|sinpi|cospi|tanpi|asin|acos|atan|atan2|sinh|cosh|tanh|asinh|acosh|atanh|exp|exp10|log|log2|log10|pow|powr|fmod)\\.((?:v([234]))?f(16|32))\\(([^\\n]*)\\n"
                                                         options:NSRegularExpressionAnchorsMatchLines error:nil]; });
    if (!ll.length || [ll hasPrefix:kMark]) return ll;
    @autoreleasepool {
        NSMutableString *out = nil, *defs = [NSMutableString string]; NSMutableSet *have = [NSMutableSet set];
        if (strstr(ll.UTF8String, "@nmp.")) return ll;
        for (NSTextCheckingResult *m in [decl matchesInString:ll options:0 range:NSMakeRange(0, ll.length)]) {
            NSString *fn = [ll substringWithRange:[m rangeAtIndex:1]], *type = [ll substringWithRange:[m rangeAtIndex:2]], *args = [ll substringWithRange:[m rangeAtIndex:5]];
            if ([args containsString:@"addrspace("]) continue;   // sincos into another address space: as before
            const int lanes = [m rangeAtIndex:3].length ? [ll substringWithRange:[m rangeAtIndex:3]].intValue : 1;
            if (!out) out = [ll mutableCopy];
            [out replaceOccurrencesOfString:[ll substringWithRange:m.range] withString:@"" options:0 range:NSMakeRange(0, out.length)];
            [out replaceOccurrencesOfString:[NSString stringWithFormat:@"@air.%@.%@(", fn, type] withString:[NSString stringWithFormat:@"@nmp.%@.%@(", fn, type]
                                    options:0 range:NSMakeRange(0, out.length)];
            for (NSString *f in [fn isEqualToString:@"sincos"] ? @[ @"sin", @"cos" ] : @[ fn ]) nmp_need([@"nmp." stringByAppendingString:f], ll, have, defs);
            [defs appendString:nmp_wrapper(fn, type, lanes, [[ll substringWithRange:[m rangeAtIndex:4]] isEqualToString:@"16"])];
        }
        if (!out) return nvmtl_air_exact_fma_wanted(ll.UTF8String) ? [nmp_mark() stringByAppendingString:ll] : ll;
        // the definitions go before the attribute groups and the metadata
        NSRange at = [out rangeOfString:@"\nattributes #"]; if (at.location == NSNotFound) at = [out rangeOfString:@"\n!"];
        [out insertString:defs atIndex:at.location == NSNotFound ? out.length : at.location];
        return [nmp_mark() stringByAppendingString:out];
    }
}

uint8_t *nvmtl_spirv_exact_fma(const uint8_t *spv, size_t len, size_t *out_len) {
    const uint32_t *w = (const uint32_t *)spv; const size_t n = len / 4;
    if (n < 5 || len & 3 || w[0] != 0x07230203u || w[3] > (1u << 24)) return NULL;
    uint8_t *marked = calloc(w[3], 1); if (!marked) return NULL;
    uint32_t glsl = 0; size_t at = 0, count = 0; BOOL controls2 = NO, good = YES;
    for (int pass = 0; pass < 2 && good; pass++)
        for (size_t i = 5; i < n; ) {
            const uint32_t op = w[i] & 0xffffu, c = w[i] >> 16;
            if (!c || i + c > n) { good = NO; break; }
            if (!pass) {
                if (op == 11 && c > 3 && !strncmp((const char *)(w + i + 2), "GLSL.std.450", (c - 2) * 4)) glsl = w[i + 1];
                else if (op == 17 && c == 2 && w[i + 1] == 6029) controls2 = YES;                  // FloatControls2
                else if (op == 71 && c > 2 && w[i + 1] < w[3] && (w[i + 2] == 40 || w[i + 2] == 42)) marked[w[i + 1]] = 1;
                if (op == 71 || op == 72) at = i + c;
            } else if (op == 12 && c == 8 && w[i + 3] == glsl && w[i + 4] == 50 && w[i + 2] < w[3] && !marked[w[i + 2]]) { marked[w[i + 2]] = 2; count++; }
            i += c;
        }
    uint32_t *o = NULL;
    if (good && glsl && at && count) {
        const size_t each = controls2 ? 4 : 3, total = n + count * each;
        if ((o = malloc(total * 4))) {
            memcpy(o, w, at * 4); size_t p = at;
            for (uint32_t id = 0; id < w[3]; id++) if (marked[id] == 2) {
                o[p++] = (uint32_t)(each << 16) | 71u; o[p++] = id; o[p++] = controls2 ? 40 : 42;   // FPFastMathMode None, or NoContraction
                if (controls2) o[p++] = 0;
            }
            memcpy(o + p, w + at, (n - at) * 4); *out_len = total * 4;
        }
    }
    free(marked); return (uint8_t *)o;
}
