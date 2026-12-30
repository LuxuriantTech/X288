// Seek the longest available 1-, 2- or 3-token ending in sorted 40-byte rows.
// Each column consumes 32 bits. The two key columns form a little-endian uint64.
__device__ __forceinline__ int seek23(const u32* table,int rows,unsigned long long key) {
    int a=1,b=rows;
    while(a<b) {
        const int m=(a+b)/2;
        const auto candidate=((unsigned long long)table[10*m+1]<<32)|table[10*m];
        if(candidate==key) return m;
        if(candidate<key) a=m+1;
        else b=m;
    }
    return 0;
}

extern "C" __global__ void propose23(int* ctl,int B,int max_match,const u32* table,int rows) {
    if(ctl[1]) return;
    __shared__ int keys[256],choice;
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
    // Search three possible suffix lengths in parallel. No speculative token
    // enters the history until commit validates the contiguous greedy prefix.
    const int overlap=keys[0]>>15;
    int index=0;
    if(overlap<2 && i<3 && i<=cur) {
        unsigned long long key=0;
        for(int p=cur-i;p<=cur;p++) key=(key<<18)|(unsigned)(ids[p]+1);
        index=seek23(table,rows,key);
    }
    if(i<3) keys[i+3]=index;
    __syncthreads();
    if(!i) {
        ctl[7]=overlap;
        int row=keys[5]?keys[5]:(keys[4]?keys[4]:keys[3]);
        choice=(!overlap || (overlap==1 && table[10*row+2])) ? row : -1;
    }
    __syncthreads();
    if(i<B-1) {
        int start=keys[0]&32767;
        int id=choice<0 ? ids[start+1+i%(cur-start)] : int(table[10*choice+3+i]);
        if((unsigned)id>=VOCAB) { atomicExch(ctl+2,1); id=0; }
        ids[cur+i+1]=id;
    }
}
