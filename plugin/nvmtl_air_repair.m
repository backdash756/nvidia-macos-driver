#import "nvmtl_air_repair.h"

#define NVMTL_REPAIR_MAX_TEXT (4u << 20)   /* MPS modules are tens of megabytes and match no rule */
#define NVMTL_REPAIR_MAX_PAIRS 32u         /* more than the 31 textures Metal's GL front end binds to one stage */
#define NVMTL_REPAIR_MAX_CALLS 4096u

static NSRegularExpression *nar_rx(NSString *pattern) {
    static NSMutableDictionary<NSString *, NSRegularExpression *> *made; static dispatch_once_t once;
    dispatch_once(&once, ^{ made = [NSMutableDictionary new]; });
    @synchronized(made) {
        NSRegularExpression *r = made[pattern];
        if (!r) { r = [NSRegularExpression regularExpressionWithPattern:pattern options:0 error:NULL]; made[pattern] = r; }
        return r;
    }
}
/* The capture groups of the first match, "" for an unmatched one; nil without a match. */
static NSArray<NSString *> *nar_match(NSString *pattern, NSString *s) {
    NSTextCheckingResult *m = [nar_rx(pattern) firstMatchInString:s options:0 range:NSMakeRange(0, s.length)];
    if (!m) return nil;
    NSMutableArray *out = [NSMutableArray new];
    for (NSUInteger i = 0; i < m.numberOfRanges; i++) { NSRange r = [m rangeAtIndex:i]; [out addObject:r.location == NSNotFound ? @"" : [s substringWithRange:r]]; }
    return out;
}
static BOOL nar_name_char(unichar c) { return (c >= '0' && c <= '9') || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || c == '_' || c == '.' || c == '$' || c == '-'; }
/* The next use of the whole value name at or after `from`. */
static NSRange nar_find_name(NSString *s, NSString *name, NSUInteger from) {
    while (from < s.length) {
        NSRange r = [s rangeOfString:name options:NSLiteralSearch range:NSMakeRange(from, s.length - from)];
        if (r.location == NSNotFound) break;
        if (NSMaxRange(r) >= s.length || !nar_name_char([s characterAtIndex:NSMaxRange(r)])) return r;
        from = NSMaxRange(r);
    }
    return NSMakeRange(NSNotFound, 0);
}
static BOOL nar_mentions(NSString *s, NSString *name) { return nar_find_name(s, name, 0).location != NSNotFound; }
static NSString *nar_rename_value(NSString *s, NSString *from, NSString *to) {
    NSMutableString *out = [NSMutableString new]; NSUInteger at = 0;
    for (NSRange r; (r = nar_find_name(s, from, at)).location != NSNotFound; at = NSMaxRange(r)) {
        [out appendString:[s substringWithRange:NSMakeRange(at, r.location - at)]]; [out appendString:to];
    }
    [out appendString:[s substringFromIndex:at]];
    return out;
}
/* The arguments between the parenthesis at `open` and its partner; *end is the partner's index. nil when unbalanced. */
static NSArray<NSString *> *nar_arguments_at(NSString *s, NSUInteger open, NSUInteger *end) {
    NSMutableArray *out = [NSMutableArray new]; NSInteger depth = 0; NSUInteger start = open + 1; BOOL quoted = NO;
    for (NSUInteger i = open; i < s.length; i++) {
        unichar c = [s characterAtIndex:i];
        if (c == '"') quoted = !quoted;
        if (quoted) continue;
        if (c == '(' || c == '[' || c == '{' || c == '<') depth++;
        if (c == ')' || c == ']' || c == '}' || c == '>') depth--;
        if ((c == ',' && depth == 1) || (c == ')' && depth == 0)) {
            NSString *a = [[s substringWithRange:NSMakeRange(start, i - start)] stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet];
            if (a.length) [out addObject:a];
            start = i + 1;
        }
        if (depth == 0) { if (end) *end = i; return out; }
    }
    return nil;
}
static NSString *nar_last_word(NSString *s) { return [s componentsSeparatedByString:@" "].lastObject; }
static NSArray<NSString *> *nar_parameter_names(NSString *header) {
    NSRange at = [header rangeOfString:@"@"]; if (at.location == NSNotFound) return nil;
    NSUInteger i = NSMaxRange(at);
    if (i < header.length && [header characterAtIndex:i] == '"') {
        NSRange q = [header rangeOfString:@"\"" options:0 range:NSMakeRange(i + 1, header.length - i - 1)]; if (q.location == NSNotFound) return nil;
        i = NSMaxRange(q);
    }
    NSRange p = [header rangeOfString:@"(" options:0 range:NSMakeRange(i, header.length - i)]; if (p.location == NSNotFound) return nil;
    NSArray *args = nar_arguments_at(header, p.location, NULL); if (!args) return nil;
    NSMutableArray *names = [NSMutableArray new];
    for (NSString *a in args) [names addObject:nar_last_word(a)];
    return names;
}
/* Runs `edit` over the body lines (header first) of every function; nil when nothing changed. */
static NSString *nar_edit_functions(NSString *ll, BOOL (^edit)(NSMutableArray<NSString *> *f)) {
    NSMutableArray<NSString *> *out = [NSMutableArray new], *f = nil; BOOL changed = NO;
    for (NSString *l in [ll componentsSeparatedByString:@"\n"]) {
        if (!f && [l hasPrefix:@"define "]) f = [NSMutableArray new];
        [(f ?: out) addObject:l];
        if (f && [l isEqualToString:@"}"]) { changed |= edit(f); [out addObjectsFromArray:f]; f = nil; }
    }
    if (f) return nil;   /* an unterminated function: not a module this file understands */
    return changed ? [out componentsJoinedByString:@"\n"] : nil;
}
static NSString *nar_fresh_prefix(NSArray<NSString *> *f, NSUInteger serial) {
    for (;; serial++) {
        NSString *p = [NSString stringWithFormat:@"%%nmr%lu.", (unsigned long)serial]; BOOL used = NO;
        for (NSString *l in f) if ([l containsString:p]) { used = YES; break; }
        if (!used) return p;
    }
}
static NSString *const NAR_RESOURCE_READ = @"^(\\s*)(%[\\w.$-]+) = (?:tail )?call ((?:(?:fast|nnan|ninf|nsz|arcp|contract|afn|reassoc) )*)(.+?) @air\\.(?:sample_|gather_|read_texture|read_depth|get_)[\\w.]+\\(";

/* A phi of textures or samplers whose incoming values are parameters (so they dominate every use) and which is only read by
 * texture calls: the calls are made once per incoming pair and the result is picked. Phis of one block over the same edges
 * are split together, which is what keeps a texture with its own sampler. `want` is the address space that must occur in a
 * group: 2 (samplers), 1 (textures) or 0 for groups that hold both. */
static BOOL nar_split_resource_phis(NSMutableArray<NSString *> *f, int want) {
    NSArray *ps = nar_parameter_names(f[0]); if (!ps) return NO;
    NSSet *params = [NSSet setWithArray:ps]; BOOL changed = NO;
    for (NSUInteger i = 1; i < f.count; i++) {
        if (![f[i] containsString:@" = phi "]) continue;
        NSUInteger stop = i; while (stop < f.count && [f[stop] containsString:@" = phi "]) stop++;
        NSMutableArray<NSNumber *> *rows = [NSMutableArray new]; NSMutableArray<NSString *> *names = [NSMutableArray new];
        NSMutableArray<NSNumber *> *spaces = [NSMutableArray new]; NSMutableArray<NSDictionary *> *values = [NSMutableArray new]; NSArray<NSString *> *edges = nil;
        for (NSUInteger j = i; j < stop; j++) {
            NSArray *m = nar_match(@"^\\s*(%[\\w.$-]+) = phi ptr addrspace\\(([12])\\) (.*)$", f[j]); if (!m) continue;
            NSMutableDictionary *by = [NSMutableDictionary new]; NSMutableArray *order = [NSMutableArray new]; BOOL ok = YES; NSString *rest = m[3];
            for (NSTextCheckingResult *r in [nar_rx(@"\\[ ([^,\\]]+), (%[^ \\]]+) \\]") matchesInString:rest options:0 range:NSMakeRange(0, rest.length)]) {
                NSString *v = [rest substringWithRange:[r rangeAtIndex:1]], *e = [rest substringWithRange:[r rangeAtIndex:2]];
                if (![params containsObject:v] || (by[e] && ![by[e] isEqual:v])) { ok = NO; break; }
                by[e] = v; [order addObject:e];
            }
            if (!ok || order.count < 2) continue;
            if (edges && ![[NSCountedSet setWithArray:edges] isEqual:[NSCountedSet setWithArray:order]]) continue;
            if (!edges) edges = order;
            [rows addObject:@(j)]; [names addObject:m[1]]; [spaces addObject:@([m[2] intValue])]; [values addObject:by];
        }
        /* Drop every phi with a use that is not a texture read, then look at what is left. */
        NSMutableArray<NSMutableSet *> *alias = [NSMutableArray new]; NSMutableIndexSet *gone = [NSMutableIndexSet new]; NSMutableArray<NSNumber *> *reads = [NSMutableArray new];
        for (NSUInteger k = 0; k < names.count; ) {
            NSMutableSet *a = [NSMutableSet setWithObject:names[k]]; NSMutableIndexSet *casts = [NSMutableIndexSet new]; NSMutableArray *mine = [NSMutableArray new]; BOOL ok = YES;
            for (NSUInteger before = 0; before != a.count; ) {
                before = a.count;
                for (NSUInteger j = stop; j < f.count; j++) {
                    if (![f[j] containsString:@" = bitcast ptr"]) continue;
                    NSArray *m = nar_match(@"^\\s*(%[\\w.$-]+) = bitcast (ptr addrspace\\([12]\\)) (%[\\w.$-]+) to (ptr addrspace\\([12]\\))\\s*$", f[j]);
                    if (m && [m[2] isEqual:m[4]] && [a containsObject:m[3]]) { [a addObject:m[1]]; [casts addIndex:j]; }
                }
            }
            for (NSUInteger j = 1; j < f.count && ok; j++) {
                if (j == rows[k].unsignedIntegerValue || [casts containsIndex:j]) continue;
                for (NSString *n in a) if (nar_mentions(f[j], n)) { if (nar_match(NAR_RESOURCE_READ, f[j])) { if (![mine containsObject:@(j)]) [mine addObject:@(j)]; } else ok = NO; }
            }
            if (ok && mine.count) { [alias addObject:a]; [gone addIndexes:casts]; for (NSNumber *j in mine) if (![reads containsObject:j]) [reads addObject:j]; k++; }
            else { [rows removeObjectAtIndex:k]; [names removeObjectAtIndex:k]; [spaces removeObjectAtIndex:k]; [values removeObjectAtIndex:k]; }
        }
        i = stop - 1;
        if (!names.count || (want ? ![spaces containsObject:@(want)] : !([spaces containsObject:@1] && [spaces containsObject:@2]))) continue;
        NSMutableArray<NSArray *> *pairs = [NSMutableArray new]; NSMutableArray *pick = [NSMutableArray new];
        for (NSString *e in edges) {
            NSMutableArray *t = [NSMutableArray new]; for (NSDictionary *by in values) [t addObject:by[e]];
            NSUInteger at = [pairs indexOfObject:t]; if (at == NSNotFound) { at = pairs.count; [pairs addObject:t]; }
            [pick addObject:[NSString stringWithFormat:@"[ %lu, %@ ]", (unsigned long)at, e]];
        }
        if (pairs.count < 2 || pairs.count > NVMTL_REPAIR_MAX_PAIRS || pairs.count * reads.count > NVMTL_REPAIR_MAX_CALLS) continue;
        NSString *tag = nar_fresh_prefix(f, i), *indent = @"  "; NSUInteger serial = 0;
        for (NSNumber *row in reads) {
            NSString *l = f[row.unsignedIntegerValue]; NSArray *m = nar_match(NAR_RESOURCE_READ, l); NSString *call = [l substringFromIndex:[l rangeOfString:@" = "].location + 3];
            NSMutableArray *o = [NSMutableArray new]; serial++;
            for (NSUInteger p = 0; p < pairs.count; p++) {
                NSString *c = call;
                for (NSUInteger k = 0; k < names.count; k++) for (NSString *n in alias[k]) c = nar_rename_value(c, n, pairs[p][k]);
                [o addObject:[NSString stringWithFormat:@"%@%@u%lu.r%lu = %@", indent, tag, (unsigned long)serial, (unsigned long)p, c]];
            }
            NSString *have = [NSString stringWithFormat:@"%@u%lu.r0", tag, (unsigned long)serial];
            for (NSUInteger p = 1; p < pairs.count; p++) {
                NSString *u = [NSString stringWithFormat:@"%@u%lu", tag, (unsigned long)serial], *r = p + 1 == pairs.count ? m[2] : [NSString stringWithFormat:@"%@.m%lu", u, (unsigned long)p];
                [o addObject:[NSString stringWithFormat:@"%@%@.c%lu = icmp eq i32 %@pick, %lu", indent, u, (unsigned long)p, tag, (unsigned long)p]];
                [o addObject:[NSString stringWithFormat:@"%@%@ = select i1 %@.c%lu, %@ %@.r%lu, %@ %@", indent, r, u, (unsigned long)p, m[4], u, (unsigned long)p, m[4], have]];
                have = r;
            }
            f[row.unsignedIntegerValue] = [o componentsJoinedByString:@"\n"];
        }
        for (NSUInteger k = 1; k < rows.count; k++) [gone addIndex:rows[k].unsignedIntegerValue];
        f[rows[0].unsignedIntegerValue] = [NSString stringWithFormat:@"%@%@pick = phi i32 %@", indent, tag, [pick componentsJoinedByString:@", "]];
        [f removeObjectsAtIndexes:gone];
        /* replaced entries hold several lines; split them so a later group sees one instruction per line */
        NSArray *flat = [[f componentsJoinedByString:@"\n"] componentsSeparatedByString:@"\n"]; [f setArray:flat];
        changed = YES; i = 0;
    }
    return changed;
}

/* `air.read_texture_2d` of a texture that the same function reads as multisample: sample 0, as the single-sample arm of
 * Apple's GL helper means it. Returns the declarations the new calls need. */
static BOOL nar_read_multisample_sample0(NSMutableArray<NSString *> *f, NSMutableSet<NSString *> *declares) {
    NSMutableSet *ms = [NSMutableSet new]; BOOL changed = NO;
    for (NSString *l in f) { NSArray *m = nar_match(@"@air\\.read_(?:texture|depth)_2d(?:_array)?_ms\\.[\\w.]+\\(ptr addrspace\\(1\\) (%[\\w.$-]+)", l); if (m) [ms addObject:m[1]]; }
    if (!ms.count) return NO;
    for (NSUInteger before = 0; before != ms.count; ) {
        before = ms.count;
        for (NSString *l in f) { NSArray *m = [l containsString:@" = bitcast ptr"] ? nar_match(@"^\\s*(%[\\w.$-]+) = bitcast ptr addrspace\\(1\\) (%[\\w.$-]+) to ptr", l) : nil;
            if (m && [ms containsObject:m[2]]) [ms addObject:m[1]]; }
    }
    for (NSUInteger i = 1; i < f.count; i++) {
        NSArray *m = nar_match(@"^(.* call )(\\{[^}]*\\}) @(air\\.read_(?:texture|depth)_2d(?:_array)?)(\\.[\\w.]+)\\(", f[i]); if (!m) continue;
        NSUInteger open = [m[0] length] - 1, end = 0; NSArray *a = nar_arguments_at(f[i], open, &end);
        if (a.count < 4 || ![a[a.count - 2] hasPrefix:@"i32 "] || ![a[a.count - 1] hasPrefix:@"i32 "] || ![ms containsObject:nar_last_word(a[0])]) continue;
        NSMutableArray *b = [a mutableCopy], *types = [NSMutableArray new]; b[a.count - 2] = @"i32 0";
        for (NSString *x in b) { NSRange s = [x rangeOfString:@" " options:NSBackwardsSearch]; NSArray *v = nar_match(@"^(<[^>]*>|ptr addrspace\\(\\d\\)|i32)", x); if (!v) { types = nil; break; } (void)s; [types addObject:v[1]]; }
        if (!types) continue;
        f[i] = [NSString stringWithFormat:@"%@%@ @%@_ms%@(%@%@", m[1], m[2], m[3], m[4], [b componentsJoinedByString:@", "], [f[i] substringFromIndex:end]];
        [declares addObject:[NSString stringWithFormat:@"declare %@ @%@_ms%@(%@)", m[2], m[3], m[4], [types componentsJoinedByString:@", "]]];
        changed = YES;
    }
    return changed;
}

/* A helper that stores only to its own objects and calls only such helpers and AIR's pure functions. */
static BOOL nar_helper_only_reads(NSString *ll, NSString *name, int depth) {
    if (depth > 8) return NO;
    NSRange d = [ll rangeOfString:[name stringByAppendingString:@"("]];
    while (d.location != NSNotFound) {
        NSUInteger line = [ll rangeOfString:@"\n" options:NSBackwardsSearch range:NSMakeRange(0, d.location)].location; line = line == NSNotFound ? 0 : line + 1;
        if ([[ll substringWithRange:NSMakeRange(line, 7)] isEqual:@"define "]) { d.location = line; break; }
        NSUInteger from = NSMaxRange(d); d = [ll rangeOfString:[name stringByAppendingString:@"("] options:0 range:NSMakeRange(from, ll.length - from)];
    }
    if (d.location == NSNotFound) return NO;
    NSRange e = [ll rangeOfString:@"\n}" options:0 range:NSMakeRange(d.location, ll.length - d.location)]; if (e.location == NSNotFound) return NO;
    NSArray *body = [[ll substringWithRange:NSMakeRange(d.location, e.location - d.location)] componentsSeparatedByString:@"\n"];
    NSMutableSet *own = [NSMutableSet new];
    for (NSUInteger i = 1; i < body.count; i++) {
        NSString *l = body[i]; NSArray *m;
        if ((m = nar_match(@"^\\s*(%[\\w.$-]+) = alloca ", l))) { [own addObject:m[1]]; continue; }
        if ((m = nar_match(@"^\\s*(%[\\w.$-]+) = (?:getelementptr|bitcast)[^%]*(?:%[\\w.\":$-]+, )?ptr (%[\\w.$-]+)", l)) && [own containsObject:m[2]]) { [own addObject:m[1]]; continue; }
        if (nar_match(@"^\\s*store ", l)) { m = nar_match(@", ptr (%[\\w.$-]+)(?:,|$)", l); if (!m || ![own containsObject:m[1]]) return NO; }
        if (nar_match(@"\\b(atomicrmw|cmpxchg|invoke|fence)\\b|@air\\.(?:atomic|write|wg\\.|simd|quad|discard|set_)|@llvm\\.mem", l)) return NO;
        if ([l containsString:@"call "]) { m = nar_match(@"(@[\\w.$]+)\\(", l); if (!m) return NO;
            if (![m[1] hasPrefix:@"@air."] && ![m[1] hasPrefix:@"@llvm."] && !nar_helper_only_reads(ll, m[1], depth + 1)) return NO; }
    }
    return YES;
}
/* A pointer picked between two buffer parameters: every address made from it is made for both, every load (and every call of
 * a helper that only reads) is done for both, and the value is picked. The translator does the same for loads whose type it
 * accepts. A use of any other kind leaves the function as it was. */
static BOOL nar_split_buffer_selects(NSMutableArray<NSString *> *f, NSString *ll) {
    NSArray *ps = nar_parameter_names(f[0]); if (!ps) return NO;
    NSSet *params = [NSSet setWithArray:ps]; NSMutableDictionary<NSString *, NSArray *> *w = [NSMutableDictionary new];
    NSMutableArray *out = [NSMutableArray arrayWithObject:f[0]]; BOOL changed = NO; NSString *tag = nar_fresh_prefix(f, 0); NSUInteger serial = 0;
    for (NSUInteger i = 1; i < f.count; i++) {
        NSString *l = f[i]; NSArray *m;
        if ([l containsString:@" = select i1 "] && (m = nar_match(@"^\\s*(%[\\w.$-]+) = select i1 (%[\\w.$-]+), (ptr addrspace\\([12]\\)) (%[\\w.$-]+), (ptr addrspace\\([12]\\)) (%[\\w.$-]+)\\s*$", l))
            && [m[3] isEqual:m[5]] && [params containsObject:m[4]] && [params containsObject:m[6]]) { w[m[1]] = @[ m[2], m[4], m[6] ]; continue; }
        NSString *hit = nil; NSUInteger hits = 0;
        if (w.count) for (NSString *n in w) if (nar_mentions(l, n)) { hit = n; hits++; }
        if (!hits) { [out addObject:l]; continue; }
        if (hits > 1) return NO;
        NSString *eq = @" = "; NSRange at = [l rangeOfString:eq]; if (at.location == NSNotFound) return NO;
        NSString *result = [[l substringToIndex:at.location] stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet], *rhs = [l substringFromIndex:NSMaxRange(at)];
        NSString *a = [NSString stringWithFormat:@"%@%lu.a", tag, (unsigned long)serial], *b = [NSString stringWithFormat:@"%@%lu.b", tag, (unsigned long)serial]; serial++;
        NSString *type = nil; BOOL address = [rhs hasPrefix:@"getelementptr "] || [rhs hasPrefix:@"bitcast "];
        if (!address) {
            if ((m = nar_match(@"^load ([^,]+), ptr addrspace\\([12]\\) ", rhs)) && ![m[1] hasPrefix:@"atomic"] && ![m[1] hasPrefix:@"volatile"]) type = m[1];
            else if ((m = nar_match(@"^(?:tail )?call (?:fastcc )?(?:(?:fast|nnan|ninf|nsz|arcp|contract|afn|reassoc) )*(.+?) (@[\\w.$]+)\\(", rhs)) && ![m[1] isEqual:@"void"] && nar_helper_only_reads(ll, m[2], 0)) type = m[1];
            else return NO;
        }
        [out addObject:[NSString stringWithFormat:@"  %@ = %@", a, nar_rename_value(rhs, hit, w[hit][1])]];
        [out addObject:[NSString stringWithFormat:@"  %@ = %@", b, nar_rename_value(rhs, hit, w[hit][2])]];
        if (address) w[result] = @[ w[hit][0], a, b ];
        else { [out addObject:[NSString stringWithFormat:@"  %@ = select i1 %@, %@ %@, %@ %@", result, w[hit][0], type, a, type, b]]; changed = YES; }
    }
    if (changed) [f setArray:out];
    return changed;
}

/* A load through an address counted in slots of another width: Apple's GL reaches a uniform as slot k of <4 x float> and
 * loads its own type there, and for <2 x i32> and <3 x i32> (ivec2, uvec3, ...) the translator refuses the differing width.
 * The load gets an address of its own counted in its own type: the same byte, and no byte more is read. A type whose
 * stride does not divide the slot's is left alone. */
static NSUInteger nar_stride(NSString *t) {
    NSArray *m = nar_match(@"^(?:<([234]) x )?(i8|i16|i32|half|float)>?$", t); if (!m || [t hasPrefix:@"<"] != [t hasSuffix:@">"]) return 0;
    const NSUInteger e = [m[2] isEqual:@"i8"] ? 1 : [m[2] isEqual:@"i16"] || [m[2] isEqual:@"half"] ? 2 : 4, n = [m[1] length] ? (NSUInteger)[m[1] integerValue] : 1;
    return e * (n == 3 ? 4 : n);
}
static BOOL nar_load_in_own_type(NSMutableArray<NSString *> *f) {
    NSMutableDictionary<NSString *, NSArray *> *slot = [NSMutableDictionary new]; NSMutableArray *out = [NSMutableArray new];
    NSString *tag = nar_fresh_prefix(f, 0); NSUInteger serial = 0;
    for (NSString *l in f) {
        NSArray *m;
        if ([l containsString:@" = getelementptr "] && (m = nar_match(@"^\\s*(%[\\w.$-]+) = getelementptr (?:inbounds )?(<[234] x \\w+>), (ptr addrspace\\([12]\\)) (%[\\w.$-]+), (i32|i64) (%[\\w.$-]+|\\d+)\\s*$", l)))
            slot[m[1]] = @[ m[2], m[3], m[4], m[5], m[6] ];
        else if ([l containsString:@" = bitcast ptr "] && (m = nar_match(@"^\\s*(%[\\w.$-]+) = bitcast (ptr addrspace\\([12]\\)) (%[\\w.$-]+) to (ptr addrspace\\([12]\\))\\s*$", l)) && [m[2] isEqual:m[4]] && slot[m[3]])
            slot[m[1]] = slot[m[3]];
        else if ([l containsString:@" = load <"] && (m = nar_match(@"^(\\s*%[\\w.$-]+ = load )(<[23] x (?:i32|float)>), ptr addrspace\\([12]\\) (%[\\w.$-]+)(, align \\d+.*)$", l)) && slot[m[3]]) {
            NSArray *g = slot[m[3]]; const NSUInteger from = nar_stride(g[0]), to = nar_stride(m[2]);
            if (from == 16 && to && from % to == 0 && ![g[0] hasPrefix:[m[2] substringToIndex:2]]) {
                NSString *name = [NSString stringWithFormat:@"%@%lu", tag, (unsigned long)serial++], *index = g[4]; const NSUInteger times = from / to;
                if (times > 1 && ![index hasPrefix:@"%"]) index = [NSString stringWithFormat:@"%lld", index.longLongValue * (long long)times];
                else if (times > 1) { [out addObject:[NSString stringWithFormat:@"  %@i = mul %@ %@, %lu", name, g[3], index, (unsigned long)times]]; index = [name stringByAppendingString:@"i"]; }
                [out addObject:[NSString stringWithFormat:@"  %@ = getelementptr %@, %@ %@, %@ %@", name, m[2], g[1], g[2], g[3], index]];
                [out addObject:[NSString stringWithFormat:@"%@%@, %@ %@%@", m[1], m[2], g[1], name, m[4]]];
                continue;
            }
        }
        [out addObject:l];
    }
    if (!serial) return NO;
    [f setArray:out];
    return YES;
}

/* ---- AIR functions the translator has for some types only ----
 * rotate, mulhi, madhi, madsat, median3, clz, ctz, reverse_bits, extract/insert_bits, nextafter, ldexp and the pi-scaled
 * sine family are refused for vectors, for 8- and 16-bit or for 64-bit integers, or altogether. Each declaration in the
 * module that the translator has no lowering for is replaced by a definition: a vector goes lane by lane, a scalar is
 * computed from operations it does translate. */
typedef struct { __unsafe_unretained NSMutableString *out; __unsafe_unretained NSMutableSet *have; __unsafe_unretained NSString *module; } nar_gen;
static int nar_int_bits(NSString *t) { return [t hasPrefix:@"i"] ? [[t substringFromIndex:1] intValue] : 0; }
static BOOL nar_scalar_known(NSString *op, NSString *t) {
    const int w = nar_int_bits(t);
    if ([op isEqual:@"rotate"] || [op hasPrefix:@"mul_hi"] || [op hasPrefix:@"mad_hi"] || [op hasPrefix:@"mad_sat"]) return w == 32;
    if ([op isEqual:@"reverse_bits"]) return w && w < 64;
    if ([op hasPrefix:@"median3"] || [op isEqual:@"nextafter"]) return NO;
    if ([op isEqual:@"ldexp"]) return [t isEqual:@"float"];
    return YES;   /* clz, ctz, extract_bits, insert_bits, sinpi, cospi, tanpi: every scalar */
}
static BOOL nar_vector_known(NSString *op, NSString *t) {
    const int w = nar_int_bits(t);
    if ([op isEqual:@"reverse_bits"]) return w == 32;
    if ([op hasPrefix:@"extract_bits"] || [op hasPrefix:@"insert_bits"]) return w != 64;
    return [op isEqual:@"ldexp"] && [t isEqual:@"float"];
}
static NSString *nar_suffix(NSString *t) { return [t isEqual:@"float"] ? @"f32" : [t isEqual:@"half"] ? @"f16" : t; }
static NSArray<NSString *> *nar_parameter_types(NSString *op, NSString *t, NSString *vt, NSString *vi) {
    if ([op isEqual:@"clz"] || [op isEqual:@"ctz"]) return @[ vt, @"i1" ];
    if ([op hasPrefix:@"extract_bits"]) return @[ vt, @"i32", @"i32" ];
    if ([op hasPrefix:@"insert_bits"]) return @[ vt, vt, @"i32", @"i32" ];
    if ([op isEqual:@"ldexp"]) return @[ vt, vi ];
    if ([op hasPrefix:@"mad_"] || [op hasPrefix:@"median3"]) return @[ vt, vt, vt ];
    if ([op isEqual:@"rotate"] || [op hasPrefix:@"mul_hi"] || [op isEqual:@"nextafter"]) return @[ vt, vt ];
    (void)t; return @[ vt ];
}
/* The callable name of a scalar form: AIR's own (declared when the module does not) or a definition made here. */
static NSString *nar_scalar_function(nar_gen *g, NSString *stem, NSString *op, NSString *t) {
    NSString *air = [NSString stringWithFormat:@"@%@.%@", stem, nar_suffix(t)];
    NSArray *ps = nar_parameter_types(op, t, t, @"i32");
    if (nar_scalar_known(op, t)) {
        if (![g->have containsObject:air]) { [g->have addObject:air];
            if (![g->module containsString:[air stringByAppendingString:@"("]]) [g->out appendFormat:@"\ndeclare %@ %@(%@)\n", t, air, [ps componentsJoinedByString:@", "]]; }
        return air;
    }
    NSString *name = [NSString stringWithFormat:@"@nvmtl.%@.%@", stem, nar_suffix(t)];
    if ([g->have containsObject:name]) return name;
    [g->have addObject:name];
    const int w = nar_int_bits(t); const BOOL s = [op containsString:@".s"]; NSMutableString *b = [NSMutableString new];
    if ([op isEqual:@"rotate"]) {
        [b appendFormat:@"  %%s = and T %%b, %d\n  %%n = sub T 0, %%b\n  %%m = and T %%n, %d\n  %%h = shl T %%a, %%s\n  %%l = lshr T %%a, %%m\n  %%r = or T %%h, %%l\n", w - 1, w - 1];
    } else if ([op hasPrefix:@"median3"]) {
        NSString *lt = s ? @"slt" : @"ult";
        [b appendFormat:@"  %%c1 = icmp %@ T %%a, %%b\n  %%lo = select i1 %%c1, T %%a, T %%b\n  %%hi = select i1 %%c1, T %%b, T %%a\n  %%c2 = icmp %@ T %%hi, %%c\n  %%m = select i1 %%c2, T %%hi, T %%c\n  %%c3 = icmp %@ T %%lo, %%m\n  %%r = select i1 %%c3, T %%m, T %%lo\n", lt, lt, lt];
    } else if ([op isEqual:@"reverse_bits"]) {   /* i64 */
        NSString *r32 = nar_scalar_function(g, stem, op, @"i32");
        [b appendFormat:@"  %%l = trunc i64 %%a to i32\n  %%u = lshr i64 %%a, 32\n  %%h = trunc i64 %%u to i32\n  %%rl = tail call i32 %@(i32 %%l)\n  %%rh = tail call i32 %@(i32 %%h)\n  %%zl = zext i32 %%rl to i64\n  %%zh = zext i32 %%rh to i64\n  %%t = shl i64 %%zl, 32\n  %%r = or i64 %%t, %%zh\n", r32, r32];
    } else if ([op isEqual:@"ldexp"]) {   /* half: float holds every half times a power of two that matters */
        NSString *f = nar_scalar_function(g, stem, op, @"float");
        [b appendFormat:@"  %%w = fpext half %%a to float\n  %%x = tail call float %@(float %%w, i32 %%b)\n  %%r = fptrunc float %%x to half\n", f];
    } else if ([op isEqual:@"nextafter"]) {
        const int n = [t isEqual:@"half"] ? 16 : 32; const long long sign = n == 16 ? -32768 : -2147483648LL, rest = n == 16 ? 32767 : 2147483647;
        [b appendFormat:@"  %%x = bitcast T %%a to i%d\n  %%y = bitcast T %%b to i%d\n  %%mx = and i%d %%x, %lld\n  %%my = and i%d %%y, %lld\n  %%z = icmp eq i%d %%mx, 0\n", n, n, n, rest, n, rest, n];
        /* compare the bits, not the floats: denormal operands may be flushed by a float compare */
        [b appendFormat:@"  %%sx = icmp slt i%d %%x, 0\n  %%sy = icmp slt i%d %%y, 0\n  %%nx = sub i%d 0, %%mx\n  %%ny = sub i%d 0, %%my\n  %%ox = select i1 %%sx, i%d %%nx, i%d %%mx\n  %%oy = select i1 %%sy, i%d %%ny, i%d %%my\n", n, n, n, n, n, n, n, n];
        [b appendFormat:@"  %%e = icmp eq i%d %%ox, %%oy\n  %%up = icmp slt i%d %%ox, %%oy\n  %%away = xor i1 %%up, %%sx\n  %%p = add i%d %%x, 1\n  %%q = add i%d %%x, -1\n  %%st = select i1 %%away, i%d %%p, i%d %%q\n", n, n, n, n, n, n];
        [b appendFormat:@"  %%tiny = select i1 %%up, i%d 1, i%d %lld\n  %%v = select i1 %%z, i%d %%tiny, i%d %%st\n  %%v2 = select i1 %%e, i%d %%y, i%d %%v\n", n, n, sign + 1, n, n, n, n];
        const int inf = n == 16 ? 31744 : 2139095040, nan = n == 16 ? 32256 : 2143289344;
        [b appendFormat:@"  %%na = icmp ugt i%d %%mx, %d\n  %%nb = icmp ugt i%d %%my, %d\n  %%nn = or i1 %%na, %%nb\n  %%v3 = select i1 %%nn, i%d %d, i%d %%v2\n  %%r = bitcast i%d %%v3 to T\n", n, inf, n, inf, n, nan, n, n];
    } else if (w < 32) {   /* mul_hi, mad_hi, mad_sat: 32 bits hold the exact product and sum */
        NSString *x = s ? @"sext" : @"zext";
        [b appendFormat:@"  %%wa = %@ T %%a to i32\n  %%wb = %@ T %%b to i32\n  %%p = mul i32 %%wa, %%wb\n", x, x];
        if ([op hasPrefix:@"mad_sat"]) {
            const long long max = s ? (1LL << (w - 1)) - 1 : (1LL << w) - 1;
            [b appendFormat:@"  %%wc = %@ T %%c to i32\n  %%q = add i32 %%p, %%wc\n  %%g = icmp %@ i32 %%q, %lld\n  %%m = select i1 %%g, i32 %lld, i32 %%q\n", x, s ? @"sgt" : @"ugt", max, max];
            if (s) [b appendFormat:@"  %%k = icmp slt i32 %%m, %lld\n  %%n = select i1 %%k, i32 %lld, i32 %%m\n", -max - 1, -max - 1];
            [b appendFormat:@"  %%r = trunc i32 %%%@ to T\n", s ? @"n" : @"m"];
        } else {
            [b appendFormat:@"  %%u = lshr i32 %%p, %d\n  %%h = trunc i32 %%u to T\n", w];
            [b appendString:[op hasPrefix:@"mad_hi"] ? @"  %r = add T %h, %c\n" : @"  %r = add T %h, 0\n"];
        }
    } else {   /* 64 bits: the product from 32-bit halves, and for signed operands the usual correction of its high half */
        [b appendString:@"  %al = and i64 %a, 4294967295\n  %ah = lshr i64 %a, 32\n  %bl = and i64 %b, 4294967295\n  %bh = lshr i64 %b, 32\n"
                         "  %ll = mul i64 %al, %bl\n  %hl = mul i64 %ah, %bl\n  %lh = mul i64 %al, %bh\n  %hh = mul i64 %ah, %bh\n"
                         "  %llh = lshr i64 %ll, 32\n  %m1 = add i64 %hl, %llh\n  %m1l = and i64 %m1, 4294967295\n  %m1h = lshr i64 %m1, 32\n"
                         "  %m2 = add i64 %lh, %m1l\n  %m2h = lshr i64 %m2, 32\n  %h1 = add i64 %hh, %m1h\n  %hu = add i64 %h1, %m2h\n"];
        if (s) [b appendString:@"  %sa = ashr i64 %a, 63\n  %sb = ashr i64 %b, 63\n  %ca = and i64 %sa, %b\n  %cb = and i64 %sb, %a\n  %h2 = sub i64 %hu, %ca\n  %hi = sub i64 %h2, %cb\n"];
        else [b appendString:@"  %hi = add i64 %hu, 0\n"];
        if ([op hasPrefix:@"mul_hi"]) [b appendString:@"  %r = add i64 %hi, 0\n"];
        else if ([op hasPrefix:@"mad_hi"]) [b appendString:@"  %r = add i64 %hi, %c\n"];
        else {
            [b appendString:@"  %lo = mul i64 %a, %b\n  %su = add i64 %lo, %c\n  %cy = icmp ult i64 %su, %lo\n  %cz = zext i1 %cy to i64\n"];
            if (s) [b appendString:@"  %sc = ashr i64 %c, 63\n  %h3 = add i64 %hi, %sc\n  %h4 = add i64 %h3, %cz\n  %want = ashr i64 %su, 63\n  %fit = icmp eq i64 %h4, %want\n"
                                    "  %neg = icmp slt i64 %h4, 0\n  %lim = select i1 %neg, i64 -9223372036854775808, i64 9223372036854775807\n  %r = select i1 %fit, i64 %su, i64 %lim\n"];
            else [b appendString:@"  %h4 = add i64 %hi, %cz\n  %fit = icmp eq i64 %h4, 0\n  %r = select i1 %fit, i64 %su, i64 -1\n"];
        }
    }
    NSMutableArray *sig = [NSMutableArray new]; static NSString *const N[] = { @"%a", @"%b", @"%c", @"%d" };
    for (NSUInteger i = 0; i < ps.count; i++) [sig addObject:[NSString stringWithFormat:@"%@ %@", ps[i], N[i]]];
    [b replaceOccurrencesOfString:@" T " withString:[NSString stringWithFormat:@" %@ ", t] options:0 range:NSMakeRange(0, b.length)];
    [b replaceOccurrencesOfString:@" T\n" withString:[NSString stringWithFormat:@" %@\n", t] options:0 range:NSMakeRange(0, b.length)];
    [g->out appendFormat:@"\ndefine internal %@ %@(%@) {\n%@  ret %@ %%r\n}\n", t, name, [sig componentsJoinedByString:@", "], b, t];
    return name;
}
static NSString *nvmtl_air_define_missing(NSString *ll) {
    NSMutableString *made = [NSMutableString new]; NSMutableSet *have = [NSMutableSet new]; nar_gen g = { made, have, ll };
    NSMutableDictionary *swap = [NSMutableDictionary new]; NSMutableArray *lines = [[ll componentsSeparatedByString:@"\n"] mutableCopy]; NSMutableIndexSet *gone = [NSMutableIndexSet new];
    NSString *pattern = @"^declare (<(\\d+) x (\\w+)>|\\w+) @(air\\.(?:fast_)?(rotate|clz|ctz|(?:mul_hi|mad_hi|mad_sat|median3|extract_bits|insert_bits)\\.[su]|reverse_bits|nextafter|ldexp|sinpi|cospi|tanpi))\\.(?:v\\d+)?[if]\\d+\\((.*?)\\)";
    for (NSUInteger i = 0; i < lines.count; i++) {
        if (![lines[i] hasPrefix:@"declare "]) continue;
        NSArray *m = nar_match(pattern, lines[i]); if (!m) continue;
        const int lanes = [m[2] intValue]; NSString *t = lanes ? m[3] : m[1], *op = m[5], *stem = m[4], *vt = m[1];
        if (!nar_int_bits(t) && ![t isEqual:@"half"] && ![t isEqual:@"float"]) continue;
        if (lanes ? nar_vector_known(op, t) : nar_scalar_known(op, t)) continue;
        NSArray *ps = nar_parameter_types(op, t, vt, lanes ? [NSString stringWithFormat:@"<%d x i32>", lanes] : @"i32");
        if (![[[m[6] stringByReplacingOccurrencesOfString:@" zeroext" withString:@""] stringByReplacingOccurrencesOfString:@" signext" withString:@""] isEqual:[ps componentsJoinedByString:@", "]]) continue;
        NSString *name = nar_scalar_function(&g, stem, op, t);
        if (lanes) {
            NSString *vn = [NSString stringWithFormat:@"@nvmtl.%@.v%d%@", stem, lanes, nar_suffix(t)]; NSMutableArray *sig = [NSMutableArray new]; NSMutableString *b = [NSMutableString new];
            for (NSUInteger k = 0; k < ps.count; k++) [sig addObject:[NSString stringWithFormat:@"%@ %%p%lu", ps[k], (unsigned long)k]];
            for (int l = 0; l < lanes; l++) {
                NSMutableArray *a = [NSMutableArray new];
                for (NSUInteger k = 0; k < ps.count; k++) {
                    if (![ps[k] hasPrefix:@"<"]) { [a addObject:sig[k]]; continue; }
                    [b appendFormat:@"  %%e%d.%lu = extractelement %@, i64 %d\n", l, (unsigned long)k, sig[k], l];
                    [a addObject:[NSString stringWithFormat:@"%@ %%e%d.%lu", [ps[k] isEqual:vt] ? t : @"i32", l, (unsigned long)k]];
                }
                [b appendFormat:@"  %%c%d = tail call %@ %@(%@)\n  %%v%d = insertelement %@ %@, %@ %%c%d, i64 %d\n", l, t, name, [a componentsJoinedByString:@", "],
                    l, vt, l ? [NSString stringWithFormat:@"%%v%d", l - 1] : @"undef", t, l, l];
            }
            [made appendFormat:@"\ndefine internal %@ %@(%@) {\n%@  ret %@ %%v%d\n}\n", vt, vn, [sig componentsJoinedByString:@", "], b, vt, lanes - 1];
            name = vn;
        }
        NSRange at = [lines[i] rangeOfString:@"@"], open = [lines[i] rangeOfString:@"("];
        swap[[lines[i] substringWithRange:NSMakeRange(at.location, NSMaxRange(open) - at.location)]] = [name stringByAppendingString:@"("]; [gone addIndex:i];
    }
    if (!swap.count) return nil;
    [lines removeObjectsAtIndexes:gone];
    for (NSUInteger i = 0; i < lines.count; i++) {
        NSRange at = [lines[i] rangeOfString:@"@air."]; if (at.location == NSNotFound) continue;
        NSRange open = [lines[i] rangeOfString:@"(" options:0 range:NSMakeRange(at.location, [lines[i] length] - at.location)]; if (open.location == NSNotFound) continue;
        NSRange r = NSMakeRange(at.location, NSMaxRange(open) - at.location); NSString *to = swap[[lines[i] substringWithRange:r]];
        if (to) lines[i] = [lines[i] stringByReplacingCharactersInRange:r withString:to];
    }
    return [[lines componentsJoinedByString:@"\n"] stringByAppendingString:made];
}
/* A copy whose ranges may overlap goes through an object of its own, which makes both halves ordinary copies. */
static NSString *nvmtl_air_split_memmove(NSString *ll) {
    NSMutableSet *declares = [NSMutableSet new];
    NSString *t = nar_edit_functions(ll, ^BOOL(NSMutableArray *f) {
        NSString *tag = nar_fresh_prefix(f, 0); NSMutableArray *slots = [NSMutableArray new]; NSUInteger n = 0, entry = 1;
        if (f.count > 1 && nar_match(@"^[\\w.$-]+:", f[1])) entry = 2;
        for (NSUInteger i = 1; i < f.count; i++) {
            NSArray *m = nar_match(@"^(\\s*)(?:tail )?call void @llvm\\.memmove\\.p(\\d)\\.p(\\d)\\.i64\\((.*)\\)", f[i]); if (!m) continue;
            NSUInteger open = [f[i] rangeOfString:@"("].location; NSArray *a = nar_arguments_at(f[i], open, NULL); if (a.count != 4) continue;
            NSArray *len = nar_match(@"^i64 (\\d+)$", a[2]); const long long bytes = len ? [len[1] longLongValue] : 0;
            if (bytes < 1 || bytes > 4096 || ![a[3] isEqual:@"i1 false"]) continue;
            /* the object has the type of the local one the copy reads or writes, so its leaves are copied as what they are */
            NSString *type = nil;
            for (int k = 0; k < 2 && !type; k++) { NSArray *g = nar_match([NSString stringWithFormat:@"%@ = getelementptr inbounds \\[\\d+ x (%%[\\w.$\":-]+|[^,\\]]+)\\], ptr", [NSRegularExpression escapedPatternForString:nar_last_word(a[k])]], [f componentsJoinedByString:@"\n"]); if (g) type = g[1]; }
            if (!type) continue;
            NSString *o = [NSString stringWithFormat:@"%@mv%lu", tag, (unsigned long)n++];
            [slots addObject:[NSString stringWithFormat:@"  %@ = alloca %@, align 16", o, type]];
            f[i] = [NSString stringWithFormat:@"  call void @llvm.memcpy.p0.p%@.i64(ptr align 16 %@, %@, i64 %lld, i1 false)\n  call void @llvm.memcpy.p%@.p0.i64(%@, ptr align 16 %@, i64 %lld, i1 false)", m[3], o, a[1], bytes, m[2], a[0], o, bytes];
            [declares addObject:[NSString stringWithFormat:@"@llvm.memcpy.p0.p%@.i64(ptr%@", m[3], [m[3] isEqual:@"0"] ? @", ptr" : [NSString stringWithFormat:@", ptr addrspace(%@)", m[3]]]];
            [declares addObject:[NSString stringWithFormat:@"@llvm.memcpy.p%@.p0.i64(ptr%@, ptr", m[2], [m[2] isEqual:@"0"] ? @"" : [NSString stringWithFormat:@" addrspace(%@)", m[2]]]];
        }
        if (slots.count) [f insertObjects:slots atIndexes:[NSIndexSet indexSetWithIndexesInRange:NSMakeRange(entry, slots.count)]];
        return slots.count != 0;
    });
    for (NSString *d in declares) {
        NSString *name = [d substringToIndex:[d rangeOfString:@"("].location + 1];
        if (!nar_match([NSString stringWithFormat:@"(?m)^declare [^\\n]*%@", [NSRegularExpression escapedPatternForString:name]], t)) t = [t stringByAppendingFormat:@"\ndeclare void %@, i64, i1)\n", d];
    }
    return t;
}

/* ---- SIMD-group and quad-group functions the translator has no lowering for ----
 * Defined from those it has (simd_shuffle, quad_shuffle, the ballots). Only active threads take part, as Metal says: a
 * reduction walks the lanes of the group and leaves out those the mask does not name. */
static void nar_need(NSMutableString *out, NSMutableSet *have, NSString *module, NSString *t, NSString *name, NSString *args) {
    if ([have containsObject:name]) return;
    [have addObject:name];
    if (![module containsString:[NSString stringWithFormat:@"@%@(", name]]) [out appendFormat:@"\ndeclare %@ @%@(%@)\n", t, name, args];
}
static NSString *nar_splat(NSString *t, NSString *elem, int lanes, NSString *c) {
    (void)t; if (!lanes) return c;
    NSMutableArray *a = [NSMutableArray new]; for (int i = 0; i < lanes; i++) [a addObject:[NSString stringWithFormat:@"%@ %@", elem, c]];
    return [NSString stringWithFormat:@"<%@>", [a componentsJoinedByString:@", "]];
}
/* i32 @nvmtl.quad_rank() / @nvmtl.simd_rank(): how many active threads of the group come before this one. */
static void nar_need_rank(NSMutableString *out, NSMutableSet *have, NSString *module, BOOL quad) {
    NSString *name = quad ? @"nvmtl.quad_rank" : @"nvmtl.simd_rank"; if ([have containsObject:name]) return;
    [have addObject:name];
    nar_need(out, have, module, @"i32", @"air.simd_prefix_exclusive_sum.u.i32", @"i32");
    if (!quad) { [out appendString:@"\ndefine internal i32 @nvmtl.simd_rank() {\n  %r = tail call i32 @air.simd_prefix_exclusive_sum.u.i32(i32 1)\n  ret i32 %r\n}\n"]; return; }
    nar_need(out, have, module, @"i16", @"air.quad_active_threads_mask", @""); nar_need(out, have, module, @"i32", @"air.quad_shuffle.u.i32", @"i32, i16");
    [out appendString:@"\ndefine internal i16 @nvmtl.quad_first() {\n  %m = tail call i16 @air.quad_active_threads_mask()\n  %b0 = and i16 %m, 1\n  %b1 = and i16 %m, 2\n  %b2 = and i16 %m, 4\n"
        "  %c0 = icmp ne i16 %b0, 0\n  %c1 = icmp ne i16 %b1, 0\n  %c2 = icmp ne i16 %b2, 0\n  %s2 = select i1 %c2, i16 2, i16 3\n  %s1 = select i1 %c1, i16 1, i16 %s2\n  %r = select i1 %c0, i16 0, i16 %s1\n  ret i16 %r\n}\n"
        "\ndefine internal i32 @nvmtl.quad_rank() {\n  %n = tail call i32 @air.simd_prefix_exclusive_sum.u.i32(i32 1)\n  %f = tail call i16 @nvmtl.quad_first()\n"
        "  %b = tail call i32 @air.quad_shuffle.u.i32(i32 %n, i16 %f)\n  %r = sub i32 %n, %b\n  ret i32 %r\n}\n"];
}
/* The body of one function named `op` for values of type `vt`, or nil when this file has no definition. `sfx` ends AIR's own names for the type. */
static NSString *nar_group_body(NSMutableString *out, NSMutableSet *have, NSString *module, BOOL quad, NSString *op, NSString *vt, NSString *elem, int lanes, NSString *sfx) {
    NSString *g = quad ? @"quad" : @"simd", *shuffle = [NSString stringWithFormat:@"air.%@_shuffle%@", g, sfx]; const BOOL f = nar_int_bits(elem) == 0, u = [sfx hasPrefix:@".u"];
    NSMutableString *b = [NSMutableString new];
    if ([op isEqual:@"shuffle_rotate_up"]) {
        NSString *down = [NSString stringWithFormat:@"air.%@_shuffle_rotate_down%@", g, sfx]; nar_need(out, have, module, vt, down, [vt stringByAppendingString:@", i16"]);
        [b appendFormat:@"  %%n = sub i16 0, %%b\n  %%d = and i16 %%n, %d\n  %%r = tail call %@ @%@(%@ %%a, i16 %%d)\n", quad ? 3 : 31, vt, down, vt]; return b;
    }
    if (quad && [op hasPrefix:@"shuffle_and_fill_"]) {   /* the quad is the cluster of a fill whose vector size divides it */
        NSString *simd = [NSString stringWithFormat:@"air.simd_%@%@", op, sfx]; nar_need(out, have, module, vt, simd, [NSString stringWithFormat:@"%@, %@, i16, i16", vt, vt]);
        [b appendFormat:@"  %%r = tail call %@ @%@(%@ %%a, %@ %%b, i16 %%c, i16 %%d)\n", vt, simd, vt, vt]; return b;
    }
    if (quad && [op isEqual:@"broadcast_first"]) {
        nar_need_rank(out, have, module, YES); nar_need(out, have, module, vt, shuffle, [vt stringByAppendingString:@", i16"]);
        [b appendFormat:@"  %%l = tail call i16 @nvmtl.quad_first()\n  %%r = tail call %@ @%@(%@ %%a, i16 %%l)\n", vt, shuffle, vt]; return b;
    }
    NSString *what = op; int scan = 0;   /* 0 the whole group, 1 up to and with this thread, 2 before it */
    if ([op hasPrefix:@"prefix_inclusive_"]) { scan = 1; what = [op substringFromIndex:17]; }
    if ([op hasPrefix:@"prefix_exclusive_"]) { scan = 2; what = [op substringFromIndex:17]; }
    if (scan && ![what isEqual:@"sum"] && ![what isEqual:@"product"]) return nil;
    NSString *step = nil, *none = nil;
    if ([what isEqual:@"sum"]) { step = f ? @"fadd" : @"add"; none = f ? @"-0.0" : @"0"; }
    else if ([what isEqual:@"product"]) { step = f ? @"fmul" : @"mul"; none = f ? @"1.0" : @"1"; }
    else if (!scan && !f && [what isEqual:@"and"]) { step = what; none = @"-1"; }
    else if (!scan && !f && ([what isEqual:@"or"] || [what isEqual:@"xor"])) { step = what; none = @"0"; }
    else if (!scan && f && ([what isEqual:@"min"] || [what isEqual:@"max"])) none = [elem isEqual:@"half"] ? ([what isEqual:@"min"] ? @"0xH7C00" : @"0xHFC00") : ([what isEqual:@"min"] ? @"0x7FF0000000000000" : @"0xFFF0000000000000");
    else return nil;
    (void)u;
    NSString *call = nil;
    if (!step) { call = [NSString stringWithFormat:@"air.f%@%@", what, sfx]; nar_need(out, have, module, vt, call, [NSString stringWithFormat:@"%@, %@", vt, vt]); }
    if (!quad && [what isEqual:@"sum"]) return nil;   /* the translator has these */
    nar_need(out, have, module, vt, shuffle, [vt stringByAppendingString:@", i16"]);
    if (scan) nar_need_rank(out, have, module, quad);
    if (quad) { nar_need(out, have, module, @"i16", @"air.quad_active_threads_mask", @""); [b appendString:@"  %q = tail call i16 @air.quad_active_threads_mask()\n  %m = zext i16 %q to i32\n"]; }
    else { nar_need(out, have, module, @"i64", @"air.simd_ballot.i64", @"i1"); [b appendString:@"  %q = tail call i64 @air.simd_ballot.i64(i1 true)\n  %m = trunc i64 %q to i32\n"]; }
    if (scan) [b appendFormat:@"  %%k = tail call i32 @nvmtl.%@_rank()\n", g];
    NSString *acc = nar_splat(vt, elem, lanes, none), *before = @"0"; const int n = quad ? 4 : 32;
    for (int l = 0; l < n; l++) {
        [b appendFormat:@"  %%t%d = and i32 %%m, %d\n  %%a%d = icmp ne i32 %%t%d, 0\n", l, (int)(1u << l), l, l];
        NSString *in = [NSString stringWithFormat:@"%%a%d", l];
        if (scan) {
            [b appendFormat:@"  %%w%d = icmp %@ i32 %@, %%k\n  %%i%d = and i1 %%a%d, %%w%d\n  %%z%d = zext i1 %%a%d to i32\n  %%n%d = add i32 %@, %%z%d\n", l, scan == 1 ? @"ule" : @"ult", before, l, l, l, l, l, l, before, l];
            in = [NSString stringWithFormat:@"%%i%d", l]; before = [NSString stringWithFormat:@"%%n%d", l];
        }
        [b appendFormat:@"  %%v%d = tail call %@ @%@(%@ %%a, i16 %d)\n", l, vt, shuffle, vt, l];
        if (step) [b appendFormat:@"  %%o%d = %@ %@ %@, %%v%d\n", l, step, vt, acc, l];
        else [b appendFormat:@"  %%o%d = tail call %@ @%@(%@ %@, %@ %%v%d)\n", l, vt, call, vt, acc, vt, l];
        NSString *r = l == n - 1 ? @"%r" : [NSString stringWithFormat:@"%%r%d", l];
        [b appendFormat:@"  %@ = select i1 %@, %@ %%o%d, %@ %@\n", r, in, vt, l, vt, acc]; acc = r;
    }
    return b;
}
static NSString *nvmtl_air_define_group(NSString *ll) {
    NSMutableString *made = [NSMutableString new]; NSMutableSet *have = [NSMutableSet new]; NSMutableDictionary *swap = [NSMutableDictionary new];
    NSMutableArray *lines = [[ll componentsSeparatedByString:@"\n"] mutableCopy]; NSMutableIndexSet *gone = [NSMutableIndexSet new];
    for (NSUInteger i = 0; i < lines.count; i++) {
        if (![lines[i] hasPrefix:@"declare "]) continue;
        NSString *name = nil, *vt = nil, *body = nil; NSArray *ps = nil;
        NSArray *m = nar_match(@"^declare (<([234]) x (i8|i16|i32|i64|half|float)>|i8|i16|i32|i64|half|float) @(air\\.(quad|simd)_(product|and|or|xor|sum|min|max|broadcast_first|shuffle_rotate_up|shuffle_and_fill_up|shuffle_and_fill_down|prefix_inclusive_sum|prefix_exclusive_sum|prefix_inclusive_product|prefix_exclusive_product)((?:\\.[su])?\\.(?:v[234])?[if]\\d+))\\((.*?)\\)", lines[i]);
        if (m) {
            vt = m[1]; name = m[4]; NSString *op = m[6]; const BOOL quad = [m[5] isEqual:@"quad"], f = nar_int_bits([m[2] length] ? m[3] : vt) == 0;
            if (!quad && ![op isEqual:@"product"] && ![op hasSuffix:@"_product"] && ![op isEqual:@"shuffle_rotate_up"]) continue;       /* the translator's own */
            if (quad && ([op isEqual:@"sum"] || (!f && ([op isEqual:@"min"] || [op isEqual:@"max"])))) continue;
            ps = [op isEqual:@"shuffle_rotate_up"] ? @[ vt, @"i16" ] : [op hasPrefix:@"shuffle_and_fill_"] ? @[ vt, vt, @"i16", @"i16" ] : @[ vt ];
            if (![[[m[8] stringByReplacingOccurrencesOfString:@" zeroext" withString:@""] stringByReplacingOccurrencesOfString:@" signext" withString:@""] isEqual:[ps componentsJoinedByString:@", "]]) continue;
            body = nar_group_body(made, have, ll, quad, op, vt, [m[2] length] ? m[3] : vt, [m[2] intValue], m[7]);
        } else if (nar_match(@"^declare i64 @air\\.simd_active_threads_mask\\.i64\\(\\)", lines[i])) {
            vt = @"i64"; name = @"air.simd_active_threads_mask.i64"; ps = @[]; nar_need(made, have, ll, vt, @"air.simd_ballot.i64", @"i1");
            body = @"  %r = tail call i64 @air.simd_ballot.i64(i1 true)\n";
        } else if ((m = nar_match(@"^declare <3 x (float|half)> @(air\\.unpack\\.unorm\\.rgb565\\.v3f(?:32|16))\\(i16(?: zeroext)?\\)", lines[i]))) {
            vt = [NSString stringWithFormat:@"<3 x %@>", m[1]]; name = m[2]; ps = @[ @"i16" ]; nar_need(made, have, ll, @"float", @"air.convert.f.f32.u.i32", @"i32");
            NSMutableString *b = [NSMutableString stringWithString:@"  %w = zext i16 %a to i32\n"]; NSString *from = @"undef"; static const int at[] = { 0, 5, 11 }, top[] = { 31, 63, 31 };
            for (int k = 0; k < 3; k++) {
                [b appendFormat:@"  %%s%d = lshr i32 %%w, %d\n  %%f%d = and i32 %%s%d, %d\n  %%x%d = tail call float @air.convert.f.f32.u.i32(i32 %%f%d)\n  %%q%d = fdiv float %%x%d, %d.0\n", k, at[k], k, k, top[k], k, k, k, k, top[k]];
                if ([m[1] isEqual:@"half"]) [b appendFormat:@"  %%h%d = fptrunc float %%q%d to half\n", k, k];
                NSString *to = k == 2 ? @"%r" : [NSString stringWithFormat:@"%%v%d", k];
                [b appendFormat:@"  %@ = insertelement %@ %@, %@ %%%@%d, i64 %d\n", to, vt, from, m[1], [m[1] isEqual:@"half"] ? @"h" : @"q", k, k]; from = to;
            }
            body = b;
        }
        if (!body) continue;
        NSMutableArray *sig = [NSMutableArray new]; static NSString *const N[] = { @"%a", @"%b", @"%c", @"%d" };
        for (NSUInteger k = 0; k < ps.count; k++) [sig addObject:[NSString stringWithFormat:@"%@ %@", ps[k], N[k]]];
        NSString *own = [@"nvmtl." stringByAppendingString:[name substringFromIndex:4]];
        [made appendFormat:@"\ndefine internal %@ @%@(%@) {\n%@  ret %@ %%r\n}\n", vt, own, [sig componentsJoinedByString:@", "], body, vt];
        swap[[NSString stringWithFormat:@"@%@(", name]] = [NSString stringWithFormat:@"@%@(", own]; [gone addIndex:i];
    }
    if (!swap.count) return nil;
    [lines removeObjectsAtIndexes:gone];
    for (NSUInteger i = 0; i < lines.count; i++) {
        NSRange at = [lines[i] rangeOfString:@"@air."]; if (at.location == NSNotFound) continue;
        NSRange open = [lines[i] rangeOfString:@"(" options:0 range:NSMakeRange(at.location, [lines[i] length] - at.location)]; if (open.location == NSNotFound) continue;
        NSRange r = NSMakeRange(at.location, NSMaxRange(open) - at.location); NSString *to = swap[[lines[i] substringWithRange:r]];
        if (to) lines[i] = [lines[i] stringByReplacingCharactersInRange:r withString:to];
    }
    return [[lines componentsJoinedByString:@"\n"] stringByAppendingString:made];
}
/* ---- atomics ----
 * A 2D, 2D array or 3D texture atomic carries an offset after its coordinate, which the translator takes for the value. It is
 * a constant zero (the language has no way to give one), so it is left out. An exchange or a compare-exchange of a float is
 * the same operation on its bits. */
static NSString *nvmtl_air_texture_atomics(NSString *ll) {
    NSMutableArray *lines = [[ll componentsSeparatedByString:@"\n"] mutableCopy]; NSUInteger calls = 0;
    for (NSUInteger i = 0; i < lines.count; i++) {
        NSArray *m = nar_match(@"^(.*@air\\.atomic_(?:fetch_\\w+|exchange|compare_exchange_weak)_explicit_texture_(2d|2d_array|3d)\\.[su]\\.v4i32\\()", lines[i]); if (!m) continue;
        const NSUInteger open = [m[1] length] - 1, at = [m[2] isEqual:@"2d_array"] ? 3 : 2; NSUInteger end = 0;
        NSMutableArray *a = [nar_arguments_at(lines[i], open, &end) mutableCopy]; NSString *t = [m[2] isEqual:@"3d"] ? @"<3 x i32>" : @"<2 x i32>";
        if (a.count < at + 4 || ![a[1] hasPrefix:t] || ![a[at] hasPrefix:t]) return nil;
        if (![lines[i] hasPrefix:@"declare "]) { if (![a[at] isEqual:[t stringByAppendingString:@" zeroinitializer"]]) return nil; calls++; }
        [a removeObjectAtIndex:at];
        lines[i] = [NSString stringWithFormat:@"%@%@%@", m[1], [a componentsJoinedByString:@", "], [lines[i] substringFromIndex:end]];
    }
    return calls ? [lines componentsJoinedByString:@"\n"] : nil;
}
static NSString *nvmtl_air_float_atomics(NSString *ll) {
    NSMutableDictionary *declares = [NSMutableDictionary new];
    NSString *t = nar_edit_functions(ll, ^BOOL(NSMutableArray *f) {
        NSString *tag = nar_fresh_prefix(f, 0); NSMutableArray *slots = [NSMutableArray new]; NSUInteger n = 0, entry = 1;
        if (f.count > 1 && nar_match(@"^[\\w.$-]+:", f[1])) entry = 2;
        for (NSUInteger i = 1; i < f.count; i++) {
            NSArray *m = nar_match(@"^(\\s*)(?:(%[\\w.$-]+) = )?(?:tail )?call (?:(?:fast|nnan|ninf|nsz|arcp|contract|afn|reassoc) )*(float|void) @(air\\.atomic\\.(?:global|local)\\.(xchg|cmpxchg\\.weak|load|store))\\.f32\\(", f[i]); if (!m) continue;
            /* the operand that is a float (-1: a load has none) and how many there are */
            NSString *op = m[5]; const BOOL cas = [op hasPrefix:@"cmpxchg"]; const NSInteger at = cas ? 2 : [op isEqual:@"load"] ? -1 : 1; const NSUInteger count = cas ? 7 : at < 0 ? 4 : 5;
            NSUInteger end = 0; NSMutableArray *a = [nar_arguments_at(f[i], [m[0] length] - 1, &end) mutableCopy];
            if (a.count != count || ![a[0] hasPrefix:@"ptr addrspace("] || (at >= 0 && ![a[at] hasPrefix:@"float "]) || (cas && ![a[1] hasPrefix:@"ptr "]) || [m[3] isEqual:@"void"] != [op isEqual:@"store"]) continue;
            NSString *v = [NSString stringWithFormat:@"%@fa%lu", tag, (unsigned long)n++]; NSMutableString *o = [NSMutableString new];
            if (at >= 0) { [o appendFormat:@"  %@n = bitcast %@ to i32\n", v, a[at]]; a[at] = [NSString stringWithFormat:@"i32 %@n", v]; }
            NSString *expected = cas ? nar_last_word(a[1]) : nil;
            if (cas) {
                [slots addObject:[NSString stringWithFormat:@"  %@e = alloca i32, align 4", v]];
                [o appendFormat:@"  %@x = load float, ptr %@, align 4\n  %@y = bitcast float %@x to i32\n  store i32 %@y, ptr %@e, align 4\n", v, expected, v, v, v, v]; a[1] = [NSString stringWithFormat:@"ptr %@e", v];
            }
            NSString *args = [a componentsJoinedByString:@", "], *space = nar_match(@"^ptr addrspace\\((\\d+)\\)", a[0])[1], *result = [m[3] isEqual:@"void"] ? @"void" : @"i32";
            if ([result isEqual:@"void"]) [o appendFormat:@"  call void @%@.i32(%@)", m[4], args]; else [o appendFormat:@"  %@r = call i32 @%@.i32(%@)", v, m[4], args];
            if (cas) [o appendFormat:@"\n  %@z = load i32, ptr %@e, align 4\n  %@w = bitcast i32 %@z to float\n  store float %@w, ptr %@, align 4", v, v, v, v, v, expected];
            if ([m[2] length]) [o appendFormat:@"\n  %@ = bitcast i32 %@r to float", m[2], v];
            f[i] = o;
            declares[[NSString stringWithFormat:@"%@ @%@.i32(", result, m[4]]] = [NSString stringWithFormat:@"ptr addrspace(%@), %@", space, cas ? @"ptr, i32, i32, i32, i32, i1" : at < 0 ? @"i32, i32, i1" : @"i32, i32, i32, i1"];
        }
        if (slots.count) [f insertObjects:slots atIndexes:[NSIndexSet indexSetWithIndexesInRange:NSMakeRange(entry, slots.count)]];
        return n != 0;
    });
    for (NSString *d in declares) if (!nar_match([NSString stringWithFormat:@"(?m)^declare %@", [NSRegularExpression escapedPatternForString:d]], t)) t = [t stringByAppendingFormat:@"\ndeclare %@%@)\n", d, declares[d]];
    return t;
}

NSString *nvmtl_air_pair_selects(NSString *ll) {
    if (ll.length > NVMTL_REPAIR_MAX_TEXT || ![ll containsString:@" = phi ptr addrspace(2) "]) return nil;
    return nar_edit_functions(ll, ^BOOL(NSMutableArray *f) { return nar_split_resource_phis(f, 0); });
}
NSString *nvmtl_air_repair(NSString *ll, NSString *why) {
    if (!ll || !why || ll.length > NVMTL_REPAIR_MAX_TEXT) return nil;
    if ([why containsString:@"sampler operand is a pointer whose exact sampler state was not recovered"])
        return nar_edit_functions(ll, ^BOOL(NSMutableArray *f) { return nar_split_resource_phis(f, 2); });
    if ([why containsString:@"selected pointer load type mismatch"] || [why containsString:@"unknown SSA value"])   /* the second: a vector load through the same selection */
        return nar_edit_functions(ll, ^BOOL(NSMutableArray *f) { return nar_split_buffer_selects(f, ll); });
    if ([why containsString:@"reinterpret load bit width mismatch"]) return nar_edit_functions(ll, ^BOOL(NSMutableArray *f) { return nar_load_in_own_type(f); });
    if (nar_match(@"air\\.(?:quad|simd)_(?:product|and|or|xor|min|max|broadcast_first|shuffle_rotate_up|shuffle_and_fill_|prefix_|active_threads_mask)|air\\.unpack\\.unorm\\.rgb565\\.", why)) return nvmtl_air_define_group(ll);
    if ([why containsString:@"_explicit_texture_"]) return nvmtl_air_texture_atomics(ll);
    if (nar_match(@"air\\.atomic\\.(?:global|local)\\.(?:xchg|cmpxchg\\.weak|load|store)\\.f32", why)) return nvmtl_air_float_atomics(ll);
    if ([why containsString:@"llvm.memmove."]) return nvmtl_air_split_memmove(ll);
    if (nar_match(@"(?:air\\.(?:fast_)?(?:rotate|clz|ctz|mul_hi|mad_hi|mad_sat|median3|extract_bits|insert_bits|nextafter|ldexp)\\.)|pi-scaled sine/cosine|owned OpBitReverse", why)) return nvmtl_air_define_missing(ll);
    if ([why containsString:@"owned ImageFetch violates its image"] && [ll containsString:@"_ms."]) {
        NSMutableSet *declares = [NSMutableSet new];
        NSString *t = nar_edit_functions(ll, ^BOOL(NSMutableArray *f) { BOOL a = nar_read_multisample_sample0(f, declares), b = nar_split_resource_phis(f, 1); return a || b; });
        for (NSString *d in declares) {
            NSArray *m = nar_match(@"(@[\\w.]+\\()", d); BOOL have = NO;
            for (NSString *l in [t componentsSeparatedByString:@"\n"]) if ([l hasPrefix:@"declare "] && [l containsString:m[1]]) { have = YES; break; }
            if (!have) t = [t stringByAppendingFormat:@"\n%@\n", d];
        }
        return t;
    }
    return nil;
}
int nvmtl_air_repair_knows(const char *why) {
    static const char *const known[] = { "sampler operand is a pointer whose exact sampler", "selected pointer load type mismatch", "unknown SSA value", "owned ImageFetch violates its image",
        "reinterpret load bit width mismatch",
        "llvm.memmove.", "pi-scaled sine/cosine", "owned OpBitReverse", "air.rotate.", "air.clz.", "air.ctz.", "air.mul_hi.", "air.mad_hi.", "air.mad_sat.",
        "air.quad_", "air.simd_product.", "air.simd_prefix_", "air.simd_shuffle_rotate_up.", "air.simd_active_threads_mask", "air.unpack.unorm.rgb565.", "_explicit_texture_", "air.atomic.",
        "air.median3.", "air.extract_bits.", "air.insert_bits.", "air.nextafter.", "ldexp." };
    for (size_t i = 0; why && i < sizeof known / sizeof *known; i++) if (strstr(why, known[i])) return 1;
    return 0;
}
NSUInteger nvmtl_spirv_texture_reads(const void *spv, size_t bytes) {
    const uint32_t *w = spv; NSUInteger n = 0; size_t count = bytes / 4;
    for (size_t i = 5; i < count; ) { uint32_t op = w[i] & 0xffff, len = w[i] >> 16; if (!len) break; if ((op >= 87 && op <= 98 && op != 99) ) n++; i += len; }
    return n;
}
NSUInteger nvmtl_air_texture_reads(NSString *ll) {
    return [nar_rx(@"call [^\\n@]*@air\\.(?:sample_|gather_|read_texture|read_depth)") numberOfMatchesInString:ll options:0 range:NSMakeRange(0, ll.length)];
}
