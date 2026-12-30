// Qwen3 inference, batch one. All control updates run in the same graph.
// ctl[0] input position, [1] teacher forcing flag, [2] sticky arithmetic flags,
// [3] selected token, [4] live KV length, [8] number of queries, [16:] token IDs.
constexpr int D=WIDTH_D, FF=WIDTH_FF, VOCAB=151936, QH=QUERY_HEADS;
extern "C" __global__ void init_request(int* ctl,int length) {
    ctl[0]=length-1; ctl[2]=0; ctl[3]=-1; ctl[4]=length; ctl[8]=1;
}
extern "C" __global__ void make_rope(float2* table,int cap) {
    int i=blockDim.x*blockIdx.x+threadIdx.x;
    if(i>=cap*64) return;
    float angle=float(i/64)/powf(1000000.0f,float(i%64)/64.f);
    float s,c; sincosf(angle,&s,&c);
    table[i]=make_float2(c,s);
}
__device__ __forceinline__ float warp_sum(float s) {
    #pragma unroll
    for(int mask=16;mask;mask/=2) s+=__shfl_xor_sync(FULL,s,mask);
    return s;
}
__device__ __forceinline__ float block_sum(float s) {
    __shared__ float part[8];
    float sum=warp_sum(s);
    if(!(threadIdx.x%32)) part[threadIdx.x/32]=sum;
    __syncthreads();
    if(threadIdx.x<32){
        float aggregate=warp_sum(threadIdx.x<blockDim.x/32?part[threadIdx.x]:0.f);
        if(!threadIdx.x) part[0]=aggregate;
    }
    __syncthreads();
    return part[0];
}

// Split sign/exponent and mantissa planes for the bounded 12-bit weight encoding.
// The high half exponent bit is known to be zero for this verified checkpoint.
__device__ __forceinline__ u16 as_half12(u32 a,u32 b) {
    return ((a&255u)<<3)|((b&7u)<<11)|((b&8u)<<12);
}
// Load one token embedding or update the residual, then normalize for the next projection.
extern "C" __global__ void residual_norm(const void* input,float* residual,u16* out,
        const float* gain,int* ctl,int mode,int single,int last,const u16* scales) {
    int row=blockIdx.x;
    int dst=row*D+threadIdx.x;
    int src=mode?ctl[16+(single?ctl[0]+row:row)]*D+threadIdx.x:dst;
    float x[D/256],sum=0;
    #pragma unroll
    for(int i=0;i<D/256;i++) {
        int j=src+i*256;
        float z;
        if(mode==3) z=f16(as_half12(((const u8*)input)[j],scales[j/4]>>(4*(j%4))));
        else if(mode==2) z=float(((const signed char*)input)[j])*f16(scales[j/128]);
        else if(mode==1) z=f16(((const u16*)input)[j]);
        else z=residual[j]+f16(((const u16*)input)[j]);
        x[i]=z; sum+=z*z;
        residual[dst+i*256]=z;
    }
    if(last && row+1!=gridDim.x) return;
    float inv=rsqrtf(block_sum(sum)/float(D)+1e-6f);
    if(!isfinite(inv) && !threadIdx.x) atomicOr(ctl+2,1);
    #pragma unroll
    for(int i=0;i<D/256;i++) {
        int col=threadIdx.x+256*i;
        out[(last?0:row*D)+col]=bits16(x[i]*inv*gain[col]);
    }
}

// Q and K are normalized independently per head, then rotary position encoding is applied.
// K,V are planar [sequence, 8, 128] for cuDNN. For X288 decode pass a one-row staging pair.
extern "C" __global__ void head_norm_rope(const u16* in,u16* q,u16* k,u16* v,
                const float* qnorm,const float* knorm,const float2* rope,
                const int* ctl,int step,int native) {
    int row=blockIdx.x/(QH+8), head=blockIdx.x%(QH+8), j=threadIdx.x;
    int pos=step?(ctl[0]+(step==2?row:0)):row;
    const u16* z=in+row*((QH+16)*128)+head*128;
    int dst=(native?pos:row)*1024+(head-QH)*128+j;
    if(head>=QH) v[dst]=z[1024+j];
    float a=f16(z[j]), b=f16(z[j^64]);
    float inv=rsqrtf(block_sum(a*a)/128.f+1e-6f);
    const float* norm=head<QH?qnorm:knorm;
    float2 rot=rope[pos*64+(j%64)];
    float value=(a*inv*norm[j])*rot.x+(j<64?-b:b)*inv*norm[j^64]*rot.y;
    if(head<QH) q[row*QH*128+head*128+j]=bits16(value);
    else k[dst]=bits16(value);
}
extern "C" __global__ void kv_pairs(const uint4* k,const uint4* v,uint4* src,int n) {
    int i=blockIdx.x*blockDim.x+threadIdx.x;
    if(i>=8*n*32) return;
    int g=i/(n*32),t=(i/32)%n,j=i%32;
    src[i]=(j<16?k:v)[(t*8+g)*16+j%16];
}
extern "C" __global__ void activate(const u16* in,u16* out,int n) {
    int i=blockIdx.x*blockDim.x+threadIdx.x;
    if(i>=n*FF) return;
    const u16* a=in+(i/FF)*(2*FF)+i%FF;
    float g=f16(*a);
    out[i]=bits16(g/(1.f+__expf(-g))*f16(a[FF]));
}

#define ACTIVE(L,H) \
extern "C" __global__ void active_##L##_##H(const uint2* q,const u8* cache, \
    float4* num,float2* meta,const int* ctl,int pitch,int splits,const float4* scales) { \
    partial<L,H>(q,cache,num,meta,8,QH/8,ctl[4],pitch,splits,scales); \
}
ACTIVE(0,1) ACTIVE(0,2) ACTIVE(3,1) ACTIVE(3,2)
ACTIVE(4,1) ACTIVE(4,2) ACTIVE(5,1) ACTIVE(5,2) ACTIVE(6,1) ACTIVE(6,2)

__device__ __forceinline__ void choose(float& v,int& id,float other,int j) {
    if(other>v || (other==v && j<id)) {v=other;id=j;}
}
__device__ __forceinline__ void reduce_max(float& v,int& id) {
    #pragma unroll
    for(int i=16;i;i/=2) {
        float other=__shfl_xor_sync(FULL,v,i);
        int j=__shfl_xor_sync(FULL,id,i);
        choose(v,id,other,j);
    }
}
extern "C" __global__ void pick(const float* logits,float2* state,int* ctl,int last) {
    __shared__ float2 buf[8];
    float v=-3.40282346e38f;
    int id=VOCAB;
    if(last) {
        float2 s=state[threadIdx.x];
        v=s.x; id=int(s.y);
    } else {
        for(int i=blockIdx.x*256+threadIdx.x;i<VOCAB;i+=256*256) {
            float x=logits[i];
            if(!isfinite(x)) atomicOr(ctl+2,2);
            choose(v,id,x,i);
        }
    }
    reduce_max(v,id);
    if(threadIdx.x%32==0) buf[threadIdx.x/32]=make_float2(v,float(id));
    __syncthreads();
    if(threadIdx.x>=32) return;
    float2 z=buf[threadIdx.x%8]; v=z.x;id=int(z.y);
    reduce_max(v,id);
    if(threadIdx.x!=0) return;
    if(!last) state[blockIdx.x]=make_float2(v,float(id));
    else {
        if(id==VOCAB){atomicOr(ctl+2,8); id=0;}
        ctl[3]=id;
        int pos=ctl[0]+1;
        if(!ctl[1]) ctl[16+pos]=id;
        ctl[0]=pos;
        ctl[4]=pos+1;
    }
}

// Per-group symmetric eight-bit weights. A whole group fits a warp at vector width four.
extern "C" __global__ void restore(const signed char* quant,const u16* scales,u16* out,int n) {
    int t=blockIdx.x*blockDim.x+threadIdx.x;
    if(t>=n/4) return;
    float4 a=expand8(reinterpret_cast<const u32*>(quant)[t],f16(scales[t>>5]));
    reinterpret_cast<uint2*>(out)[t]=make_uint2(u32(bits16(a.x)) | (u32(bits16(a.y))<<16),
                                                u32(bits16(a.z)) | (u32(bits16(a.w))<<16));
}
template<bool PACKED,int VEC>
__device__ __forceinline__ void project(const void* weights,const u16* scales,
      const uint2* a,void* y,int m,int k,int fp32) {
    int lane=threadIdx.x%32,row=(blockIdx.x*blockDim.x+threadIdx.x)/32;
    if(row>=m) return;
    float sum=0.f;
    #pragma unroll 2
    for(int col=lane*VEC;col<k/4;col+=VEC*32) {
        int base=row*(k/4)+col;
        float gain=1.f;
        if constexpr (PACKED) gain=f16(scales[base/32]);
        float subtotal=0.f;
        #pragma unroll
        for(int p=0;p<VEC;p++) {
            float4 b;
            if constexpr(PACKED) b=expand8(((const u32*)weights)[base+p],1.f);
            else b=unpack16(((const uint2*)weights)[base+p]);
            float4 x=unpack16(a[col+p]);
            subtotal+=x.x*b.x+x.y*b.y+x.z*b.z+x.w*b.w;
        }
        sum+=subtotal*gain;
    }
    sum=warp_sum(sum);
    if(!lane) {
        if(fp32) ((float*)y)[row]=sum;
        else ((u16*)y)[row]=bits16(sum);
    }
}
#define PROJ(F,N) \
extern "C" __global__ void proj_##F##_##N(const void* w,const u16* s,const uint2* a, \
        void* y,int m,int k,int fp32) {project<F,N>(w,s,a,y,m,k,fp32);}
PROJ(0,1) PROJ(0,2) PROJ(0,4)
PROJ(1,1) PROJ(1,2) PROJ(1,4)


// Experimental projection path. Two signed nibbles per byte, scale per 32 weights.
__device__ __forceinline__ float4 nibble4(u32 code) {
    u32 a=code^0x8888u;
    return make_float4(int(a&15)-8,int((a>>4)&15)-8,int((a>>8)&15)-8,int((a>>12)&15)-8);
}
extern "C" __global__ void restore4(const u16* weights,const u16* scale,u16* out,int n) {
    int i=blockDim.x*blockIdx.x+threadIdx.x;
    if(i>=n/4) return;
    float s=f16(scale[i/8]);
    float4 a=nibble4(weights[i]);
    reinterpret_cast<uint2*>(out)[i]=make_uint2(u32(bits16(s*a.x)) | (u32(bits16(s*a.y))<<16),
                                                u32(bits16(s*a.z)) | (u32(bits16(s*a.w))<<16));
}
template<int V>
__device__ __forceinline__ void mat4(const u16* data,const u16* scale,const uint2* a,
                                     u16* y,int m,int k) {
    int lane=threadIdx.x%32,row=(blockIdx.x*blockDim.x+threadIdx.x)/32;
    if(row>=m) return;
    float sum=0;
    #pragma unroll 2
    for(int col=lane*V;col<k/4;col+=V*32) {
        int base=row*k/4+col;
        float gain=f16(scale[base/8]);
        float subtotal=0;
        #pragma unroll
        for(int p=0;p<V;p++) {
            float4 b=nibble4(data[base+p]);
            float4 x=unpack16(a[col+p]);
            subtotal+=x.x*b.x+x.y*b.y+x.z*b.z+x.w*b.w;
        }
        sum+=subtotal*gain;
    }
    sum=warp_sum(sum);
    if(!lane) y[row]=bits16(sum);
}
#define P4(N) \
extern "C" __global__ void proj_4_##N(const u16* w,const u16* s,const uint2* a, \
        u16* y,int m,int k,int unused) {mat4<N>(w,s,a,y,m,k);}
P4(1) P4(2) P4(4)


__device__ __forceinline__ uint2 read12(const u32* lo,const u16* hi,int t) {
    u32 a=lo[t],b=hi[t];
    return make_uint2(u32(as_half12(a,b))|(u32(as_half12(a>>8,b>>4))<<16),
                      u32(as_half12(a>>16,b>>8))|(u32(as_half12(a>>24,b>>12))<<16));
}
extern "C" __global__ void restore12(const u32* lo,const u16* hi,uint2* out,int n) {
    int t=blockIdx.x*blockDim.x+threadIdx.x;
    if(t<n/4) out[t]=read12(lo,hi,t);
}
template<int V>
__device__ __forceinline__ void mat12(const u32* data,const u16* high,const uint2* a,
                                      void* y,int m,int k,int fp32) {
    int lane=threadIdx.x%32,row=(blockIdx.x*blockDim.x+threadIdx.x)/32;
    if(row>=m) return;
    float sum=0;
    #pragma unroll 2
    for(int col=lane*V;col<k/4;col+=V*32) {
        int base=row*k/4+col;
        #pragma unroll
        for(int p=0;p<V;p++) {
            float4 b=unpack16(read12(data,high,base+p));
            float4 x=unpack16(a[col+p]);
            sum+=x.x*b.x+x.y*b.y+x.z*b.z+x.w*b.w;
        }
    }
    sum=warp_sum(sum);
    if(!lane) {
        if(fp32) ((float*)y)[row]=sum;
        else ((u16*)y)[row]=bits16(sum);
    }
}
#define P12(N) \
extern "C" __global__ void proj_12_##N(const u32* w,const u16* hi,const uint2* a, \
        void* y,int m,int k,int fp32) {mat12<N>(w,hi,a,y,m,k,fp32);}
P12(1) P12(2) P12(4)

