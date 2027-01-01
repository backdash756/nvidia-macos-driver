// The functions behind Metal's precise:: names (and behind the plain names when a library is compiled without fast math).
// The translator lowers both kinds to the GPU's short forms, whose errors reach millions of units in the last place near a
// zero of the function. Bounds: the table "maximum errors with precise math" of the Metal Shading Language Specification.
// Source of plugin/nvmtl_air_math.inc; tools/gen_air_math.py writes that file. Compiled without fast math.
#include <metal_stdlib>
using namespace metal;
#define F static __attribute__((noinline)) float
#define I static inline __attribute__((always_inline))
#define C(x) as_type<float>(x##u)

// ---- e^(a+b), b a small correction; s is an extra power of two
I float expk(float a, float b, int s) {
    float k = rint(a * 1.44269504f);
    float r = fma(k, -0.693145752f, a);
    r = fma(k, -1.42860677e-6f, r) + b;
    float p = fma(1.3780593872e-3f, r, 8.3731245250e-3f);
    p = fma(p, r, 4.1669547558e-2f); p = fma(p, r, 1.6666483879e-1f); p = fma(p, r, 0.5f);
    p = fma(p * r, r, r);
    int n = int(k) + s, h = n >> 1;
    return (fma(p, 1.0f, 1.0f) * as_type<float>((h + 127) << 23)) * as_type<float>((n - h + 127) << 23);
}
I float expx(float x, int s) {
    float y = expk(clamp(x, -110.0f, 100.0f), 0.0f, s);
    return isnan(x) ? x : y;
}
F nmp_exp(float x) { return expx(x, 0); }
F nmp_exp10(float x) {
    float c = clamp(x, -50.0f, 42.0f), h = c * 2.30258512f, l = fma(c, 2.30258512f, -h) + c * -3.19754415e-8f;
    float y = expk(h, l, 0);
    return isnan(x) ? x : y;
}

// ---- logarithms: x = 2^k (1+f) with 1+f in [sqrt(1/2), sqrt(2)); returns f's part as in fdlibm's e_logf
struct Lg { float f, hfsq, s, R; float k; };
I Lg logk(float x) {
    int ix = as_type<int>(x) - 0x3f3504f3;
    Lg g; g.k = float(ix >> 23); ix = (ix & 0x7fffff) + 0x3f3504f3;
    g.f = as_type<float>(ix) - 1.0f;
    float d = 2.0f + g.f; g.s = g.f / d; g.s = fma(fma(-g.s, d, g.f), 0.5f, g.s);
    float z = g.s * g.s, w = z * z;
    g.R = fma(z, fma(w, 0.28498786688f, 0.66666662693f), w * fma(w, 0.24279078841f, 0.40000972152f));
    g.hfsq = 0.5f * g.f * g.f;
    return g;
}
I float logx(float x, float y) { return x > 0.0f ? (isinf(x) ? x : y) : (x == 0.0f ? -INFINITY : NAN); }
F nmp_log(float x) {
    Lg g = logk(x);
    return logx(x, g.k * 0.69313812256f - ((g.hfsq - (g.s * (g.hfsq + g.R) + g.k * 9.0580006145e-6f)) - g.f));
}
I void log1k(Lg g, thread float &hi, thread float &lo) {   // log(1+f) as hi+lo, hi with 12 bits
    hi = as_type<float>(as_type<uint>(g.f - g.hfsq) & 0xfffff000u);
    lo = fma(g.s, g.hfsq + g.R, (g.f - hi) - g.hfsq);
}
F nmp_log2(float x) {
    Lg g = logk(x); float h, l; log1k(g, h, l);
    return logx(x, ((l + h) * -1.7605285393e-4f + l * 1.4428710938f) + h * 1.4428710938f + g.k);
}
F nmp_log10(float x) {
    Lg g = logk(x); float h, l; log1k(g, h, l);
    return logx(x, g.k * 7.9034151668e-7f + (l + h) * -3.1689971365e-5f + l * 4.3432617188e-1f + h * 4.3432617188e-1f + g.k * 3.0102920532e-1f);
}
I float log1px(float x) {   // log(1+x), x > -1
    float u = 1.0f + x, c = (u >= 2.0f ? 1.0f - (u - x) : x - (u - 1.0f)) / u;
    Lg g = logk(u);
    bool tiny = abs(x) < 2.44140625e-4f;
    float y = g.k * 0.69313812256f - ((g.hfsq - (g.s * (g.hfsq + g.R) + (g.k * 9.0580006145e-6f + c))) - g.f);
    return tiny ? fma(x * x, fma(x, 0.333333333f, -0.5f), x) : y;
}

// ---- pow: log2(x) as a sum of two floats, times y, back through 2^n
I float powk(float x, float y) {   // x > 0, finite; y finite
    Lg g = logk(x);
    float f = g.f, d = 2.0f + f, dl = f - (d - 2.0f);
    float q = f / d, e = fma(-q, d, f); e = fma(-q, dl, e); float t = e / d;      // s = q + t
    float z = q * q;
    float p = fma(z, fma(z, 0.2420695f, 0.2857143f), 0.4f); p = fma(z, p, 0.666666667f);
    // log(1+f) = 2s + s^3 (2/3 + ...)
    float a = 2.0f * q, c = z * q; float b = fma(c, p, 2.0f * t) ;
    float h = a + b, l = b - (h - a);
    // times 1/ln 2 = 1.44269502 + 1.92596303e-8
    float mh = h * 1.44269502f, ml = fma(h, 1.44269502f, -mh) + (h * 1.92596303e-8f + l * 1.44269502f);
    float sh = g.k + mh, sl = (abs(g.k) >= abs(mh) ? mh - (sh - g.k) : g.k - (sh - mh)) + ml;
    float yy = clamp(y, -1e30f, 1e30f);
    float ph = yy * sh, pl = fma(yy, sh, -ph) + yy * sl;
    if (!(abs(ph) < 160.0f)) return ph > 0.0f ? INFINITY : 0.0f;
    float n = rint(ph), r = (ph - n) + pl;
    float v = fma(1.535336188e-4f, r, 1.339887440e-3f); v = fma(v, r, 9.618437357e-3f); v = fma(v, r, 5.550332548e-2f);
    v = fma(v, r, 2.402264791e-1f); v = fma(v, r, 6.931472028e-1f); v = fma(v, r, 1.0f);
    int i = int(n), j = i >> 1;
    return (v * as_type<float>((j + 127) << 23)) * as_type<float>((i - j + 127) << 23);
}
F nmp_pow(float x, float y) {
    float ax = abs(x), ay = abs(y);
    bool yint = ay >= 8388608.0f || rint(y) == y;
    bool odd = yint && ay < 16777216.0f && (int(y) & 1);
    float r;
    if (x == 1.0f || y == 0.0f) return 1.0f;
    if (isnan(x) || isnan(y)) return NAN;
    if (isinf(y)) return ax == 1.0f ? 1.0f : ((ax > 1.0f) == (y > 0.0f) ? INFINITY : 0.0f);
    if (ax == 0.0f || isinf(ax)) r = ((ax == 0.0f) == (y > 0.0f)) ? 0.0f : INFINITY;
    else { if (x < 0.0f && !yint) return NAN; r = powk(ax, y); }
    return odd ? copysign(r, x) : r;
}
F nmp_powr(float x, float y) {
    if (!(x >= 0.0f) || isnan(y)) return NAN;
    if (x == 0.0f) return y == 0.0f ? NAN : (y > 0.0f ? 0.0f : INFINITY);
    if (isinf(x)) return y == 0.0f ? NAN : (y > 0.0f ? INFINITY : 0.0f);
    if (isinf(y)) return x == 1.0f ? NAN : ((x > 1.0f) == (y > 0.0f) ? INFINITY : 0.0f);
    return powk(x, y);
}

// ---- trigonometry: x = q pi/2 + r
constant uint kTwoOverPi[7] = { 0x28be60dbu, 0x9391054au, 0x7f09d5f4u, 0x7d4d3770u, 0x36d8a566u, 0x4f10e410u, 0x7f9458eau };
static __attribute__((noinline)) float nmp_redbig(float x, thread int &q) {   // |x| > 48000, finite
    uint ix = as_type<uint>(x), m = (ix & 0x7fffffu) | 0x800000u; int e = int((ix >> 23) & 255u) - 150;   // |x| = m 2^e
    uint at = uint(e + 32) , w = at >> 5, s = at & 31u;
    // 96 bits of 2/pi that matter, beginning at bit `at` - 32 of its fraction
    uint p0 = w > 0u ? kTwoOverPi[w - 1u] : 0u, p1 = kTwoOverPi[w], p2 = kTwoOverPi[w + 1u], p3 = kTwoOverPi[w + 2u];
    if (s) { p0 = (p0 << s) | (p1 >> (32u - s)); p1 = (p1 << s) | (p2 >> (32u - s)); p2 = (p2 << s) | (p3 >> (32u - s)); }
    ulong hi = (ulong(p0) * ulong(m) << 32) + ulong(p1) * ulong(m) + (ulong(p2) * ulong(m) >> 32);
    uint n = uint(hi >> 62); long fr = long(hi << 2);
    if (fr < 0) n++;                                        // nearest quarter; fr is now the signed rest
    bool neg = fr < 0; ulong u = neg ? ulong(-fr) : ulong(fr);
    float r = float(u) * 8.51530395e-20f;                   // 2^-64 pi/2
    q = ix >> 31 ? -int(n) : int(n);
    return (neg != bool(ix >> 31)) ? -r : r;
}
I float red(float x, thread int &q) {
    float k = rint(x * 0.636619772f);
    float r = fma(k, -1.57079637f, x); r = fma(k, 4.37113883e-8f, r); r = fma(k, 1.71512489e-15f, r);
    q = int(k);
    if (abs(x) > 48000.0f) r = isinf(x) || isnan(x) ? NAN : nmp_redbig(x, q);
    return r;
}
I float ksin(float r) { float z = r * r; float p = fma(z, 2.86567956e-6f, -1.98559923e-4f); p = fma(p, z, 8.33338592e-3f); p = fma(p, z, -1.66666672e-1f); return fma(z * r, p, r); }
I float kcos(float r) { float z = r * r; float p = fma(z, 2.44677067e-5f, -1.38877297e-3f); p = fma(p, z, 4.16666567e-2f); p = fma(p, z, -0.5f); return fma(p, z, 1.0f); }
I float quarter(float r, int q) { float v = (q & 1) ? kcos(r) : ksin(r); return (q & 2) ? -v : v; }
F nmp_sin(float x) { int q; float r = red(x, q); return x == 0.0f ? x : quarter(r, q); }
F nmp_cos(float x) { int q; float r = red(x, q); return quarter(r, q + 1); }
F nmp_tan(float x) { int q; float r = red(x, q); float s = ksin(r), c = kcos(r); return x == 0.0f ? x : ((q & 1) ? -c / s : s / c); }
I float redpi(float x, thread int &q) { x = abs(x) < 16777216.0f ? x : (abs(x) < INFINITY ? 0.0f : NAN); float k = rint(2.0f * x); q = int(k - 4.0f * floor(k * 0.25f)); float r = fma(k, -0.5f, x); return fma(r, 3.14159274f, r * -8.74227766e-8f); }
F nmp_sinpi(float x) { int q; float r = redpi(x, q); float v = quarter(r, q); return v == 0.0f ? copysign(0.0f, x) : v; }
F nmp_cospi(float x) { int q; float r = redpi(x, q); float v = quarter(r, q + 1); return v + 0.0f; }
F nmp_tanpi(float x) { int q; float r = redpi(x, q); float s = ksin(r), c = kcos(r); return r == 0.0f ? ((q & 1) ? copysign(INFINITY, x) : copysign(0.0f, x)) : ((q & 1) ? -c / s : s / c); }

// ---- inverse trigonometry
I float kasin(float z) { float p = fma(z, 4.2163199048e-2f, 2.4181311049e-2f); p = fma(p, z, 4.5470025998e-2f); p = fma(p, z, 7.4953002686e-2f); return fma(p, z, 1.6666752422e-1f); }
I float root(float z) { float s = sqrt(z); return z > 0.0f ? fma(fma(-s, s, z), 0.5f / s, s) : 0.0f; }
F nmp_asin(float x) {
    float a = abs(x); bool big = a > 0.5f;
    float z = big ? fma(a, -0.5f, 0.5f) : a * a, s = big ? root(z) : a, r = fma(kasin(z) * z, s, s);
    float v = big ? fma(r, -2.0f, 1.57079637f) + -4.37113883e-8f : r;
    return a <= 1.0f ? (a < 1e-4f ? x : copysign(v, x)) : NAN;
}
F nmp_acos(float x) {
    float a = abs(x); bool big = a > 0.5f;
    float z = big ? fma(a, -0.5f, 0.5f) : a * a, s = big ? root(z) : x, r = fma(kasin(z) * z, s, s);
    float v = big ? (x < 0.0f ? (3.14159274f - 2.0f * r) - 8.74227766e-8f : 2.0f * r) : 1.57079637f - (r + 4.37113883e-8f);
    return a <= 1.0f ? v : NAN;
}
I float katan(float a) {   // 0 <= a <= 1
    float z = a * a;
    float p = fma(z, 2.82363896258175373e-3f, -1.59569028764963150e-2f); p = fma(p, z, 4.25049886107444763e-2f); p = fma(p, z, -7.48900920152664185e-2f);
    p = fma(p, z, 1.06347933411598206e-1f); p = fma(p, z, -1.42027363181114197e-1f); p = fma(p, z, 1.99926957488059998e-1f); p = fma(p, z, -3.33331018686294556e-1f);
    return fma(p * z, a, a);
}
F nmp_atan(float x) {
    float a = abs(x); bool inv = a > 1.0f;
    float r = katan(inv ? 1.0f / a : a);
    r = inv ? 1.57079637f - (r + 4.37113883e-8f) : r;
    return isnan(x) ? x : copysign(r, x);
}
F nmp_atan2(float y, float x) {
    float ax = abs(x), ay = abs(y), mx = max(ax, ay), mn = min(ax, ay);
    float sc = mx > 1e37f ? 0.0625f : (mx < 1e-30f ? 1.0995116e12f : 1.0f); mx *= sc; mn *= sc;   // the quotient's reciprocal stays in range
    float d = mn / mx; d = (mx > 0.0f && !isinf(mx)) ? fma(fma(-d, mx, mn), 1.0f / mx, d) : (isinf(mn) ? 1.0f : 0.0f);
    float r = katan(d);
    bool steep = ay > ax, back = as_type<int>(x) < 0;
    // a multiple of pi/2 plus or minus the small angle
    if (steep) r = back ? 1.57079637f + (r - 4.37113883e-8f) : 1.57079637f - (r + 4.37113883e-8f);
    else if (back) r = 3.14159274f - (r + 8.74227766e-8f);
    return isnan(x) || isnan(y) ? NAN : copysign(r, y);
}

// ---- hyperbolic functions
F nmp_sinh(float x) {
    float a = abs(x), z = a * a;
    float p = fma(z, 2.8107145e-6f, 1.9818020e-4f); p = fma(p, z, 8.3333589e-3f); p = fma(p, z, 1.6666667e-1f);
    float s = fma(p * z, a, a), c = min(a, 100.0f), e = expk(c, 0.0f, -1);
    float v = a < 1.0f ? s : (a > 20.0f ? e : e - 0.25f / e);
    return isnan(x) ? x : copysign(v, x);
}
F nmp_cosh(float x) {
    float a = min(abs(x), 100.0f), e = expk(a, 0.0f, -1);
    return isnan(x) ? x : (a > 20.0f ? e : e + 0.25f / e);
}
F nmp_tanh(float x) {
    float a = abs(x), z = a * a;
    float p = fma(z, -5.70498872745e-3f, 2.06390887954e-2f); p = fma(p, z, -5.37397155531e-2f); p = fma(p, z, 1.33314422036e-1f); p = fma(p, z, -3.33332819422e-1f);
    float s = fma(p * z, a, a), e = expk(min(2.0f * a, 40.0f), 0.0f, 0);
    float v = a < 0.625f ? s : 1.0f - 2.0f / (e + 1.0f);
    return isnan(x) ? x : copysign(v, x);
}
F nmp_asinh(float x) {
    float a = abs(x);
    float v = a > 4096.0f ? nmp_log(a) + 0.693147181f : log1px(a + a * a / (1.0f + sqrt(fma(a, a, 1.0f))));
    return isinf(x) || isnan(x) ? x : copysign(v, x);
}
F nmp_acosh(float x) {
    float t = x - 1.0f;
    float v = x > 4096.0f ? nmp_log(x) + 0.693147181f : log1px(t + sqrt(fma(t, t, 2.0f * t)));
    return x >= 1.0f ? (isinf(x) ? x : v) : NAN;
}
F nmp_atanh(float x) {
    float a = abs(x);
    float v = a < 1.0f ? 0.5f * log1px(2.0f * a / (1.0f - a)) : (a == 1.0f ? INFINITY : NAN);
    return copysign(v, x);
}

// ---- remainder: exact
F nmp_fmod(float x, float y) {
    float ax = abs(x), ay = abs(y);
    if (!(ax < INFINITY) || isnan(y) || ay == 0.0f) return NAN;
    if (ax < ay) return x;
    float d = ax / ay, r;
    if (d < 4194304.0f) {
        float q = trunc(d); r = fma(-q, ay, ax);
        q = r < 0.0f ? q - 1.0f : (r >= ay ? q + 1.0f : q); r = fma(-q, ay, ax);
    } else {
        uint ix = as_type<uint>(ax), iy = as_type<uint>(ay), mx = (ix & 0x7fffffu) | 0x800000u, my = (iy & 0x7fffffu) | 0x800000u;
        int n = int(ix >> 23) - int(iy >> 23); mx %= my;
        while (n > 0 && mx) { int s = min(n, 8); mx = (mx << s) % my; n -= s; }
        r = float(mx); int k = int(iy >> 23) - 150;
        int h = k >> 1; r = (r * as_type<float>((h + 127) << 23)) * as_type<float>((k - h + 127) << 23);
    }
    return copysign(r, x);
}
