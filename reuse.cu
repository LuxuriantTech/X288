// v1.0. Read two four-value groups per lane as in the v0.9 W12 path.
// One warp computes one output feature at several positions. The reduction
// order along K is fixed. Each position owns its own accumulator.
template<int B, int W>
__device__ __forceinline__ void many(const void* weights,const u16* aux,const uint2* x,
                                      void* y,int m,int k,int fp32) {
    const int lane=threadIdx.x%32, row=(blockIdx.x*blockDim.x+threadIdx.x)/32;
    if(row>=m) return;
    float sum[B]={};
    #pragma unroll 1
    for(int col=2*lane;col<k/4;col+=64) {
        const int base=row*k/4+col;
        float gain=1.f;
        if constexpr(W==4) gain=f16(aux[base/8]);
        if constexpr(W==8) gain=f16(aux[base/32]);
        float subtotal[B]={};
        #pragma unroll
        for(int p=0;p<2;p++) {
            float4 w;
            if constexpr(W==12)
                w=unpack16(read12((const u32*)weights,aux,base+p));
            else if constexpr(W==4) w=nibble4(((const u16*)weights)[base+p]);
            else w=expand8(((const u32*)weights)[base+p],1.f);
            #pragma unroll
            for(int j=0;j<B;j++) {
                float4 v=unpack16(x[j*(k/4)+col+p]);
                float t=v.x*w.x+v.y*w.y+v.z*w.z+v.w*w.w;
                if constexpr(W==12) sum[j]+=t;
                else subtotal[j]+=t;
            }
        }
        if constexpr(W!=12) {
            #pragma unroll
            for(int j=0;j<B;j++) sum[j]+=subtotal[j]*gain;
        }
    }
    #pragma unroll
    for(int j=0;j<B;j++) {
        float s=warp_sum(sum[j]);
        if(!lane) {
            if(fp32) ((float*)y)[j*m+row]=s;
            else ((u16*)y)[j*m+row]=bits16(s);
        }
    }
}
#define SWEEP(B,W) \
extern "C" __global__ void many_##B##_##W(const void* w,const u16* h,const uint2* x, \
        void* y,int m,int k,int f) {many<B,W>(w,h,x,y,m,k,f);}
SWEEP(2,12) SWEEP(4,12) SWEEP(8,12)
SWEEP(2,4) SWEEP(4,4) SWEEP(8,4)
SWEEP(2,8) SWEEP(4,8) SWEEP(8,8)

// The suffix search has no access to the future, a reference or a draft model.
// The key orders candidates by overlap first, then by recency. A short repeat
// can wrap around its period. Only indices through current are ever read.
extern "C" __global__ void suffix(int* ctl,int B,int max_match) {
    __shared__ int keys[256];
    if(ctl[1]) return;  // Fixed continuation for the independent numerical audit only.
    int* ids=ctl+16;
    int i=threadIdx.x,cur=ctl[0],best=0;
    for(int t=i;t<cur;t+=256) {
        if(ids[t]!=ids[cur]) continue;
        int n=1;
        while(n<max_match && n<=t && ids[t-n]==ids[cur-n]) ++n;
        best=max(best,n*32768+t);
    }
    keys[i]=best;
    __syncthreads();
    for(int gap=128;gap>0;gap>>=1) {
        if(i<gap) keys[i]=max(keys[i],keys[i+gap]);
        __syncthreads();
    }
    if(i==0) ctl[7]=keys[0]>>15;
    if(i<B-1) {
        int start=keys[0]&32767;
        ids[cur+i+1]=keys[0]?ids[start+1+i%(cur-start)]:ids[cur];
    }
}

// Rows in a speculative block share past KV but have different causal limits.
// grid.y selects the query without changing the split geometry of scalar attention.
extern "C" __global__ void check_prefix_6(const uint2* q,const u8* cache,float4* num,float2* meta,
                           const int* ctl,int pitch,int splits,const float4* scales) {
    int t=blockIdx.y;
    partial<6,2>(q+t*QH*32, cache, num+t*QH*splits*32, meta+t*QH*splits,
                8,QH/8,ctl[0]+t+1,pitch,splits,(const float4*)0);
}
extern "C" __global__ void check_prefix_3(const uint2* q,const u8* cache,float4* num,float2* meta,
                           const int* ctl,int pitch,int splits,const float4* scales) {
    int t=blockIdx.y;
    partial<3,2>(q+t*QH*32, cache, num+t*QH*splits*32, meta+t*QH*splits,
                8,QH/8,ctl[0]+t+1,pitch,splits,scales);
}
extern "C" __global__ void batch_pairs(const uint4* k,const uint4* v,uint4* dst,int rows) {
    int i=blockIdx.x*blockDim.x+threadIdx.x;
    if(i<rows*256) dst[i]=(i%32<16?k:v)[i/32*16+i%16];
}
#define STREAMS(L) \
extern "C" __global__ void streams_##L(const uint2* q,const u8* cache,float4* num,float2* meta, \
                           const int* ctl,int pitch,int splits,int rows,const float4* scales) { \
    partial<L,2>(q,cache,num,meta,8*rows,QH/8,ctl[4],pitch,splits,scales); \
}
STREAMS(3) STREAMS(6)

// Two-level maximum with the scalar path's tie rule. Each row emits a candidate.
extern "C" __global__ void multi_pick(const float* logits,float2* tmp,int* predictions,int* ctl,int last) {
    __shared__ float2 buf[8];
    int row=blockIdx.y;
    float2* state=tmp+row*256;
    int j=threadIdx.x,id=VOCAB;
    float v=-3.40282346e38f;
    if(last) {
        v=state[j].x; id=int(state[j].y);
    } else {
        for(int i=blockIdx.x*256+j;i<VOCAB;i+=256*256) {
            float x=logits[row*VOCAB+i];
            if(!isfinite(x)) atomicOr(ctl+2,2);
            choose(v,id,x,i);
        }
    }
    reduce_max(v,id);
    if(!(j%32)) buf[j/32]=make_float2(v,float(id));
    __syncthreads();
    if(j>=32) return;
    float2 z=buf[j%8]; v=z.x;id=int(z.y);
    reduce_max(v,id);
    if(j) return;
    if(!last) state[blockIdx.x]=make_float2(v,float(id));
    else {
        if(id==VOCAB){atomicOr(ctl+2,8); id=0;}
        predictions[row]=id;
    }
}
// Keep the first mismatch's *target* prediction. Every later trial row is
// unreachable until overwritten. ctl[0] points to the next uncached token.
extern "C" __global__ void commit(int* ctl,const int* predictions,int B) {
    int cur=ctl[0],p=cur;
    if(ctl[1]) {ctl[0]=cur+B;ctl[4]=cur+B+1;return;}
    int* ids=ctl+16;
    for(int i=0;i<B && p<ctl[5];i++) {
        int v=predictions[i];
        ++p;
        bool ok=(i+1==B || ids[p]==v);
        ids[p]=v;
        if(!ok || (ctl[11] && (v==151643 || v==151645))) break;
    }
    ctl[0]=p;ctl[4]=p+1;ctl[3]=ids[p];ctl[6]=p-cur;
}
// Independent requests have disjoint caches, histories and token choices.
extern "C" __global__ void collect(int* ctl,int* out,int slot,int stride) {
    out[slot*stride]=ctl[3];
    out[(slot+1)*stride-1]=ctl[2];
}
extern "C" __global__ void batch_start(int* ctl,const int* out,int n,int rows,int stride) {
    ctl[10]=n;
    for(int j=0;j<rows;j++){
        ctl[16+n+j]=out[j*stride];
        ctl[2]|=out[(j+1)*stride-1];
    }
}
extern "C" __global__ void batch_advance(int* ctl,int* out,const int* predictions,int rows,int stride) {
    int p=ctl[0]+1;
    for(int j=0;j<rows;j++) {
        ctl[16+p+j]=predictions[j];
        out[j*stride+p-ctl[10]]=predictions[j];
    }
    ctl[0]=p;ctl[4]=p+1;
}

