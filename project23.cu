// W4 projection for multi-position verification. One word holds eight signed nibbles.
// Form two biased half values from nibbles i and i+4. The half ULP at 1024 is 1.
// Exact subtraction gives two integer weights in [-8,7], including +0 for code 0.
__device__ __forceinline__ u32 signed_pair23(u32 word) {
    u32 value=(word & 0x000f000fu) ^ 0x64086408u;
    u32 result;
    asm("sub.rn.f16x2 %0, %1, %2;" : "=r"(result) : "r"(value), "r"(0x64086408u));
    return result;
}

template<int B>
__device__ __forceinline__ void project23(const u32* __restrict__ weights,
        const u16* __restrict__ scales,const uint4* __restrict__ x,
        void* __restrict__ y,int m,int k,int fp32) {
    const int lane=threadIdx.x%32, row=(blockIdx.x*blockDim.x+threadIdx.x)/32;
    if(row>=m) return;
    const int stride=k/8;
    float sum[B]={};
    // Keep only one K tile live. The independent positions supply instruction parallelism.
    #pragma unroll 1
    for(int col=lane;col<stride;col+=32) {
        const int base=row*stride+col;
        const u32 word=weights[base];
        const float gain=f16(scales[base/4]);
        const u32 a=signed_pair23(word), b=signed_pair23(word>>4);
        const u32 c=signed_pair23(word>>8), d=signed_pair23(word>>12);
        const float4 low=make_float4(f16(a),f16(b),f16(c),f16(d));
        const float4 high=make_float4(f16(a>>16),f16(b>>16),f16(c>>16),f16(d>>16));
        #pragma unroll
        for(int j=0;j<B;j++) {
            const uint4 v=x[j*stride+col];
            const float4 l=unpack16(make_uint2(v.x,v.y));
            const float4 h=unpack16(make_uint2(v.z,v.w));
            // Match many<B,4>: two separate four-term dots, then one scaled update.
            float subtotal=0.f;
            subtotal+=l.x*low.x+l.y*low.y+l.z*low.z+l.w*low.w;
            subtotal+=h.x*high.x+h.y*high.y+h.z*high.z+h.w*high.w;
            sum[j]+=subtotal*gain;
        }
    }
    #pragma unroll
    for(int j=0;j<B;j++) {
        const float s=warp_sum(sum[j]);
        if(!lane) {
            if(fp32) ((float*)y)[j*m+row]=s;
            else ((u16*)y)[j*m+row]=bits16(s);
        }
    }
}

#define ALIGNED23(B) \
extern "C" __global__ void aligned_##B##_4(const void* w,const u16* h,const uint2* x, \
        void* y,int m,int k,int f) { \
    project23<B>((const u32*)w,h,(const uint4*)x,y,m,k,f); \
}
ALIGNED23(2)
ALIGNED23(4)
ALIGNED23(8)
#undef ALIGNED23
