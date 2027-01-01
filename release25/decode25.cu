// Four query heads belong to one physical KV group. Map each group to
// consecutive query positions so they can revisit the same resident tiles.
// Each warp still visits exactly its old causal interval in the same order.
template<int H>
__device__ __forceinline__ void grouped25(const uint2* q,const u8* cache,
        float4* num,float2* meta,const int* ctl,int pitch,int splits,int width) {
    const int group=blockIdx.y/width, t=blockIdx.y%width;
    const int h=t*32+4*group;
    partial<6,H>(q+h*32,cache+group*pitch*392,num+h*splits*32,
                 meta+h*splits,1,4,ctl[0]+t+1,pitch,splits,(const float4*)0);
}

#define GROUPED25(H) \
extern "C" __global__ void group25_##H(const uint2* q,const u8* cache,float4* num, \
        float2* meta,const int* ctl,int pitch,int splits,int width) { \
    grouped25<H>(q,cache,num,meta,ctl,pitch,splits,width); \
}
GROUPED25(2)
GROUPED25(4)
#undef GROUPED25

// One warp per new group and token. Preserve each 16-bit key and use
// exactly the value quantizer and tile layout of the reference engine.
extern "C" __global__ void append25(const uint2* k,const uint2* v,
                                     u8* dst,int pitch,const int* ctl) {
    const int token=blockIdx.x, lane=threadIdx.x%32, group=threadIdx.x/32;
    const int src=token*256 + threadIdx.x, c=chunk(lane);
    const int row=group*pitch+ctl[0]+token;
    u8* tile=dst+(row/16)*16*392;
    u8* p=tile+(row%16)*384;
    reinterpret_cast<uint2*>(p)[lane]=k[src];
    u16 scale;
    reinterpret_cast<u32*>(p+256)[lane]=compress<8>(unpack16(v[src]),c,scale);
    u16* scales=reinterpret_cast<u16*>(tile+16*384)+4*(row%16);
    if(lane==first(c)) scales[c]=scale;
    if(lane==31) scales[3]=0;
}
