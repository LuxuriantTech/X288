// Compiled after decode.cu to reuse its exact K16/V8 quantizer.
// Each lane extracts two signed nibbles 16 bits apart. Half values in
// [1024, 1039] have unit spacing. Bias by 8 before subtracting 1032.
__device__ __forceinline__ u32 scaled_pair24(u32 word, u32 scale) {
    u32 a = (word & 0x000f000fu) ^ 0x64086408u;
    u32 signed_pair, result;
    asm("sub.rn.f16x2 %0, %1, %2;" : "=r"(signed_pair) : "r"(a), "r"(0x64086408u));
    asm("mul.rn.f16x2 %0, %1, %2;" : "=r"(result) : "r"(signed_pair), "r"(scale));
    return result;
}

extern "C" __global__ void restore4_24(const u32* weights, const u16* scales,
                                       uint4* out, int count) {
    const int i = blockDim.x * blockIdx.x + threadIdx.x;
    if (i >= count / 8) return;
    const u32 word = weights[i];
    const u32 scale = u32(scales[i / 4]) * 0x00010001u;
    const u32 a = scaled_pair24(word, scale);
    const u32 b = scaled_pair24(word >> 4, scale);
    const u32 c = scaled_pair24(word >> 8, scale);
    const u32 d = scaled_pair24(word >> 12, scale);
    out[i] = make_uint4(__byte_perm(a, b, 0x5410), __byte_perm(c, d, 0x5410),
                        __byte_perm(a, b, 0x7632), __byte_perm(c, d, 0x7632));
}

// One CTA reads all eight heads of one token in contiguous source order.
// Warp g writes row g*pitch+t, including three scale halves and a zero.
extern "C" __global__ void planar_k16v8_24(const uint2* k, const uint2* v,
                                            u8* dst, int pitch) {
    const int t = blockIdx.x;
    const int lane = threadIdx.x % 32, c = chunk(lane);
    const int src = t * 256 + threadIdx.x;
    const int row = (threadIdx.x / 32) * pitch + t;
    u8* tile = dst + (row / 16) * 16 * 392;
    u8* p = tile + (row % 16) * 384;
    reinterpret_cast<uint2*>(p)[lane] = k[src];
    u16 scale;
    const u32 codes = compress<8>(unpack16(v[src]), c, scale);
    reinterpret_cast<u32*>(p + 256)[lane] = codes;
    u16* meta = reinterpret_cast<u16*>(tile + 16 * 384) + 4 * (row % 16);
    if (lane == first(c)) meta[c] = scale;
    if (lane == 31) meta[3] = 0;
}
