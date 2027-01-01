// Qwen3-8B independent prefill. Compiled with the original decode.cu helpers.
__device__ __forceinline__ float square_sum25(float x) {
    float s = x * x;
    #pragma unroll
    for (int mask = 16; mask; mask /= 2)
        s += __shfl_xor_sync(FULL, s, mask);
    return s;
}

// One warp owns a head. The four former warps remain four independent trees.
// Their partial sums are combined in the original xor-2, xor-1 order.
extern "C" __global__ void head_rope25(const u16* in, u16* q, u16* k, u16* v,
                                     const float* qnorm, const float* knorm,
                                     const float2* rope) {
    const int row = blockIdx.x / 5;
    const int head = (blockIdx.x % 5) * 8 + threadIdx.x / 32;
    const int j = threadIdx.x % 32;
    const int base = row * 6144 + head * 128 + j;
    const int dst = row * 1024 + (head - 32) * 128 + j;
    const float* norm = head < 32 ? qnorm : knorm;
    float x[4], gain[4], sum[4];
    #pragma unroll
    for (int i = 0; i < 4; ++i) {
        x[i] = f16(in[base + 32*i]);
        gain[i] = norm[j + 32*i];
        if (head >= 32) v[dst + 32*i] = in[base + 1024 + 32*i];
    }
    #pragma unroll
    for (int i = 0; i < 4; ++i) sum[i] = square_sum25(x[i]);
    const float total = (sum[0] + sum[2]) + (sum[1] + sum[3]);
    const float inv = rsqrtf(total / 128.f + 1e-6f);
    u16* target = head < 32 ? q + row * 4096 + head * 128 + j : k + dst;
    #pragma unroll
    for (int i = 0; i < 4; ++i) {
        float2 rot = rope[row*64 + j + 32*(i % 2)];
        float a = x[i], b = x[i ^ 2];
        // Match the reference PTX even when unrolling exposes the opposite
        // sign of the paired component to common-subexpression elimination.
        float side = (i<2?-b:b)*inv*gain[i^2]*rot.y;
        float value = __fmaf_rn(a*inv*gain[i], rot.x, side);
        target[32*i] = bits16(value);
    }
}

__device__ __forceinline__ u32 gated25(u32 a, u32 b) {
    float lo = f16(a), hi = f16(a >> 16);
    return u32(bits16(lo / (1.f + __expf(-lo)) * f16(b))) |
        (u32(bits16(hi / (1.f + __expf(-hi)) * f16(b >> 16))) << 16);
}

// Each row contains 3072 groups of four gate values, then the same number
// of up values. The launch covers twelve complete CTAs per output row.
extern "C" __global__ void activate25(const uint2* in, uint2* out) {
    const int i = blockIdx.x * 256 + threadIdx.x;
    const int a = i + (blockIdx.x / 12) * 3072;
    const uint2 gate = in[a], up = in[a + 3072];
    out[i] = make_uint2(gated25(gate.x, up.x), gated25(gate.y, up.y));
}
