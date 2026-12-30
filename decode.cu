// X288 single-query attention. Built by NVRTC without toolkit headers.
// One (group, position) contains K[128] then V[128]. Little-endian representation.
// All strides and alignments below are in bytes unless the pointer says otherwise.
using u8 = unsigned char;
using u16 = unsigned short;
using u32 = unsigned int;
constexpr u32 FULL = 0xffffffffu;

__device__ __forceinline__ float f16(u16 bits) {
    float x;
    asm("cvt.f32.f16 %0, %1;" : "=f"(x) : "h"(bits));
    return x;
}
__device__ __forceinline__ u16 bits16(float x) {
    u16 bits;
    asm("cvt.rn.f16.f32 %0, %1;" : "=h"(bits) : "f"(x));
    return bits;
}
__device__ __forceinline__ int chunk(int lane) { return (lane >= 12) + (lane >= 24); }
__device__ __forceinline__ int first(int c) { return 12*c; }
__device__ __forceinline__ int native_scale(int c) { return 38*c; }

__device__ __forceinline__ float4 expand(u32 word, float scale) {
    float4 a;
    a.x = (int(((word      ) & 63) ^ 32) - 32) * scale;
    a.y = (int(((word >>  6) & 63) ^ 32) - 32) * scale;
    a.z = (int(((word >> 12) & 63) ^ 32) - 32) * scale;
    a.w = (int(((word >> 18) & 63) ^ 32) - 32) * scale;
    return a;
}
__device__ __forceinline__ float4 unpack16(uint2 b) {
    return make_float4(f16(b.x), f16(b.x >> 16), f16(b.y), f16(b.y >> 16));
}
__device__ __forceinline__ u32 read3(const u8* b) {
    return u32(b[0]) | (u32(b[1]) << 8) | (u32(b[2]) << 16);
}
__device__ __forceinline__ void write3(u8* b, u32 x) {
    b[0]=x; b[1]=x >> 8; b[2]=x >> 16;
}

__device__ __forceinline__ float4 expand8(u32 w,float s) {
    return make_float4(int((signed char)(w))*s, int((signed char)(w>>8))*s,
                       int((signed char)(w>>16))*s, int((signed char)(w>>24))*s);
}

// All layouts encode the same logical (K,V) input. Layout 1 is the RTL wire
// format. Layout 2 separates 16+8 bits of each four-code word across 32 lanes.
template<int LAYOUT>
__device__ __forceinline__ void load_pair(const u8* cache, int row, int lane,
                                          float4 &k, float4 &v) {
    const int c=chunk(lane);
    if constexpr (LAYOUT==0) {
        const uint2* p=reinterpret_cast<const uint2*>(cache)+row*64+lane;
        k=unpack16(p[0]); v=unpack16(p[32]);
    } else if constexpr (LAYOUT==1) {
        const u8* p=cache+row*204+native_scale(c);
        const int offset=2+3*(lane-first(c));
        k=expand(read3(p+offset),f16(*reinterpret_cast<const u16*>(p)));
        v=expand(read3(p+102+offset),f16(*reinterpret_cast<const u16*>(p+102)));
    } else if constexpr (LAYOUT==2) {
        const u8* tile=cache+(row/16)*3264;
        const u8* p=tile+(row%16)*192;
        u32 low=reinterpret_cast<const u32*>(p)[lane];
        u32 hi=reinterpret_cast<const u16*>(p+128)[lane];
        u32 scales=reinterpret_cast<const u32*>(tile+3072)[(row%16)*3+c];
        k=expand((low&65535)|((hi&255)<<16), f16(scales));
        v=expand((low>>16)|((hi>>8)<<16), f16(scales>>16));
    } else if constexpr (LAYOUT==5 || LAYOUT==6) {
        constexpr int step=LAYOUT==5?352:384;
        const u8* tile=cache+(row/16)*16*(step+8);
        const u8* p=tile+(row%16)*step;
        k=unpack16(reinterpret_cast<const uint2*>(p)[lane]);
        float s=f16(reinterpret_cast<const u16*>(tile+16*step)[(row%16)*4+c]);
        if constexpr (LAYOUT==5) {
            u32 lo=reinterpret_cast<const u16*>(p+256)[lane];
            v=expand(lo|(u32(p[320+lane])<<16),s);
        } else {
            v=expand8(reinterpret_cast<const u32*>(p+256)[lane],s);
        }
    } else {
        constexpr int step=LAYOUT==3?224:256;
        const u8* tile=cache+(row/16)*16*(step+12);
        const u8* p=tile+(row%16)*step;
        u32 scales=reinterpret_cast<const u32*>(tile+16*step)[(row%16)*3+c];
        k=expand8(reinterpret_cast<const u32*>(p)[lane],f16(scales));
        if constexpr (LAYOUT==3) {
            u32 lo=reinterpret_cast<const u16*>(p+128)[lane];
            v=expand(lo|(u32(p[192+lane])<<16),f16(scales>>16));
        } else {
            v=expand8(reinterpret_cast<const u32*>(p+128)[lane],f16(scales>>16));
        }
    }
}

// Warp-level reduction within 12, 12, 8 lanes, four components per lane.
template<int BITS>
__device__ __forceinline__ u32 compress(float4 x, int c, u16 &s) {
    constexpr int limit=(1<<(BITS-1))-1;
    float m=fmaxf(fmaxf(fabsf(x.x),fabsf(x.y)), fmaxf(fabsf(x.z),fabsf(x.w)));
    m=fmaxf(m,__shfl_xor_sync(FULL,m,1));
    m=fmaxf(m,__shfl_xor_sync(FULL,m,2));
    float a=__shfl_sync(FULL,m,first(c));
    float b=__shfl_sync(FULL,m,first(c)+4);
    float d=__shfl_sync(FULL,m,first(c)+(c==2?4:8));
    float peak=fmaxf(a,fmaxf(b,d));
    s=bits16(peak==0.0f?1.0f:fmaxf(peak/float(limit),0x1p-24f));
    float scale=f16(s);
    auto code = [scale](float z) -> u32 {
        return u32(max(-limit,min(limit,__float2int_rn(z/scale)))) & ((1<<BITS)-1);
    };
    return code(x.x)|(code(x.y)<<BITS)|(code(x.z)<<(2*BITS))|(code(x.w)<<(3*BITS));
}

// One scale per key channel. Use the same frozen prefix for all subsequent
// positions, without looking at the query. A zero channel gets unit scale.
extern "C" __global__ void fit(const u16* kv, float* scale, int pitch, int used) {
    int col=threadIdx.x, group=blockIdx.x;
    float m=0;
    for(int t=0;t<used;t++)
        m=fmaxf(m,fabsf(f16(kv[(group*pitch+t)*256+col])));
    scale[group*128+col] = m==0 ? 1.f : fmaxf(0x1p-14f,m);
}

// Fetching each scale only once per split keeps the inner loop unchanged.
// Use FP16 rounding for the normalized key, matching the software encoder.
__device__ __forceinline__ float4 normalize_key(float4 k,float4 s) {
    return make_float4(f16(bits16(k.x/s.x)),f16(bits16(k.y/s.y)),
                       f16(bits16(k.z/s.z)),f16(bits16(k.w/s.w)));
}

// The cache is zeroed before initial fill. No padding bytes are written by updates.
// For online append, start selects the first sequence position to update per group.
extern "C" __global__ void store6(const u8* source,u8* target,int groups,int pitch,
                                   int start,int count,int layout,const float4* scales,int dense_source,int* ctl) {
    if(ctl) start=ctl[0];
    const int w=(blockIdx.x*blockDim.x+threadIdx.x)/32;
    if(w>=groups*count) return;
    const int lane=threadIdx.x%32, c=chunk(lane);
    const int row=(w/count)*pitch+start+(w%count);
    float4 k,v; load_pair<0>(source,dense_source?w:row,lane,k,v);
    if(scales) {
        k=normalize_key(k,scales[(w/count)*32+lane]);
        if(ctl && !isfinite(k.x+k.y+k.z+k.w)) atomicOr(ctl+2,4);
    }
    u16 sk,sv;
    u32 a=layout>=3?compress<8>(k,c,sk):compress<6>(k,c,sk);
    u32 b=layout==4?compress<8>(v,c,sv):compress<6>(v,c,sv);
    if(layout==1) {
        u8* p=target+204*row+native_scale(c);
        if(lane==first(c)) {
            *reinterpret_cast<u16*>(p)=sk;
            *reinterpret_cast<u16*>(p+102)=sv;
        }
        int j=2+3*(lane-first(c));
        write3(p+j,a); write3(p+j+102,b);
    } else if(layout==2) {
        u8* tile=target+(row/16)*3264;
        u8* p=tile+(row%16)*192;
        reinterpret_cast<u32*>(p)[lane]=(a&65535)|(b<<16);
        reinterpret_cast<u16*>(p+128)[lane]=(a>>16)|((b>>16)<<8);
        if(lane==first(c))
            reinterpret_cast<u32*>(tile+3072)[(row%16)*3+c]=u32(sk)|(u32(sv)<<16);
    } else {
        const int step=layout==3?224:256;
        u8* tile=target+(row/16)*16*(step+12);
        u8* p=tile+(row%16)*step;
        reinterpret_cast<u32*>(p)[lane]=a;
        if(layout==3) {
            reinterpret_cast<u16*>(p+128)[lane]=b;
            p[192+lane]=b>>16;
        } else {
            reinterpret_cast<u32*>(p+128)[lane]=b;
        }
        if(lane==first(c))
            reinterpret_cast<u32*>(tile+16*step)[(row%16)*3+c]=u32(sk)|(u32(sv)<<16);
    }
}

// Preserve the original half key exactly. Each row has three half value scales
// and a reserved zero halfword, keeping the tile a whole number of 64-byte beats.
extern "C" __global__ void store_wide(const u8* src,u8* dst,int groups,int pitch,
                                       int start,int count,int layout,int dense,int* ctl) {
    if(ctl) start=ctl[0];
    int w=(blockIdx.x*blockDim.x+threadIdx.x)/32;
    if(w>=groups*count) return;
    int lane=threadIdx.x%32, c=chunk(lane);
    int row=(w/count)*pitch+start+w%count;
    int step=layout==5?352:384;
    u8* tile=dst+(row/16)*16*(step+8);
    u8* p=tile+(row%16)*step;
    const uint2* in=reinterpret_cast<const uint2*>(src)+(dense?w:row)*64;
    reinterpret_cast<uint2*>(p)[lane]=in[lane];
    float4 v=unpack16(in[32+lane]);
    u16 scale;
    u32 a=layout==5?compress<6>(v,c,scale):compress<8>(v,c,scale);
    if(layout==5) {
        reinterpret_cast<u16*>(p+256)[lane]=a;
        p[320+lane]=a>>16;
    } else reinterpret_cast<u32*>(p+256)[lane]=a;
    if(lane==first(c)) reinterpret_cast<u16*>(tile+step*16)[4*(row%16)+c]=scale;
    if(lane==31) reinterpret_cast<u16*>(tile+step*16)[4*(row%16)+3]=0;
}

__device__ __forceinline__ float dot(float4 x,float4 y) {
    float t=x.x*y.x+x.y*y.y+x.z*y.z+x.w*y.w;
    #pragma unroll
    for(int i=16;i;i/=2) t+=__shfl_xor_sync(FULL,t,i);
    return t*0.08838834764831844f; // 1/sqrt(128)
}
__device__ __forceinline__ float4 blend(float4 x,float a,float4 y,float b) {
    return make_float4(x.x*a+y.x*b,x.y*a+y.y*b,x.z*a+y.z*b,x.w*a+y.w*b);
}
__device__ __forceinline__ float weight(float diff) {
    return exp2f(diff*1.4426950408889634f);
}

// Split each KV sequence into disjoint contiguous intervals. One warp consumes
// one interval for H adjacent query heads, reusing K and V in registers.
template<int LAYOUT,int H,class Query>
__device__ __forceinline__ void partial(const Query* __restrict__ q,const u8* __restrict__ cache,
                                       float4* __restrict__ num,float2* __restrict__ stats,
                                       int groups,int heads,int n,int pitch,int splits,const float4* scales) {
    int w=(blockIdx.x*blockDim.x+threadIdx.x)/32;
    if(w>=groups*(heads/H)*splits) return;
    int lane=threadIdx.x%32, sid=w%splits, h0=(w/splits)*H;
    int begin=n*sid/splits, end=n*(sid+1)/splits;
    float4 query[H],acc[H];
    float den[H],peak[H];
    #pragma unroll
    for(int h=0;h<H;h++) {
        if constexpr (sizeof(Query)==sizeof(uint2))
            query[h]=unpack16(q[(h0+h)*32+lane]);
        else query[h]=q[(h0+h)*32+lane];
        if constexpr (LAYOUT!=0 && LAYOUT<5) {
            if(scales) {
                float4 s=scales[(h0/heads)*32+lane];
                query[h].x*=s.x; query[h].y*=s.y;
                query[h].z*=s.z; query[h].w*=s.w;
            }
        }
        acc[h]=make_float4(0,0,0,0); den[h]=0.f; peak[h]=-3.40282346e38f;
    }
    #pragma unroll 1
    for(int t=begin;t<end;t++) {
        float4 k,v;
        load_pair<LAYOUT>(cache,(h0/heads)*pitch+t,lane,k,v);
        float score[H];
        #pragma unroll
        for(int h=0;h<H;h++) score[h]=dot(query[h],k);
        #pragma unroll
        for(int h=0;h<H;h++) {
            float m=fmaxf(peak[h],score[h]);
            float a=weight(peak[h]-m), b=weight(score[h]-m);
            acc[h]=blend(acc[h],a,v,b);
            den[h]=den[h]*a+b;
            peak[h]=m;
        }
    }
    #pragma unroll
    for(int h=0;h<H;h++) {
        int dst=(h0+h)*splits+sid;
        num[dst*32+lane]=acc[h];
        if(lane==0) stats[dst]=make_float2(peak[h],den[h]);
    }
}

// Parallel stable merge: each of eight warps reduces a strided subset, then
// warp zero combines the eight local softmax states at a common maximum.
template<class Output>
__device__ __forceinline__ void merge_impl(const float4* num,const float2* stats,Output* out,int splits) {
    __shared__ float4 vectors[8][32];
    __shared__ float2 meta[8];
    const int h=blockIdx.x,lane=threadIdx.x%32,warp=threadIdx.x/32;
    float4 a=make_float4(0,0,0,0);
    float m=-3.40282346e38f,d=0;
    for(int s=warp;s<splits;s+=8) {
        int pos=h*splits+s;
        float2 st=stats[pos];
        float mm=fmaxf(m,st.x);
        float l=weight(m-mm), r=weight(st.x-mm);
        a=blend(a,l,num[pos*32+lane],r); m=mm; d=d*l+st.y*r;
    }
    vectors[warp][lane]=a;
    if(lane==0) meta[warp]=make_float2(m,d);
    __syncthreads();
    if(warp!=0) return;
    #pragma unroll
    for(int j=1;j<8;j++) {
        float2 st=meta[j];
        float mm=fmaxf(m,st.x), l=weight(m-mm), r=weight(st.x-mm);
        a=blend(a,l,vectors[j][lane],r); m=mm; d=d*l+st.y*r;
    }
    float inv=1.0f/d;
    if constexpr (sizeof(Output)==sizeof(uint2)) {
        out[h*32+lane]=make_uint2(u32(bits16(a.x*inv)) | (u32(bits16(a.y*inv))<<16),
                                  u32(bits16(a.z*inv)) | (u32(bits16(a.w*inv))<<16));
    } else {
        out[h*32+lane]=make_float4(a.x*inv,a.y*inv,a.z*inv,a.w*inv);
    }
}
extern "C" __global__ void merge(const float4* n,const float2* s,float4* o,int p) {
    merge_impl(n,s,o,p);
}
extern "C" __global__ void half_merge(const float4* n,const float2* s,uint2* o,int p) {
    merge_impl(n,s,o,p);
}

// Write a contiguous [groups,count,2,128] host-staged batch into a pitched FP16 cache.
extern "C" __global__ void store16(const uint4* src,uint4* dst,int groups,int pitch,
                                     int start,int count,int* ctl) {
    if(ctl) start=ctl[0];
    const int w=(blockIdx.x*blockDim.x+threadIdx.x)/32;
    if(w>=groups*count) return;
    const int row=(w/count)*pitch+start+(w%count);
    dst[row*32+threadIdx.x%32]=src[w*32+threadIdx.x%32];
}

