"""Cycle-level resource reservation and numerical reconstruction of one M12 GEMM."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import random
from struct import pack, unpack

ROOT = Path(__file__).parent
M,K,N = 64,64,256
# Each bank stores 64 payload bits per word. Accumulators are local trial state.
SPEC = {'L2':(16,4096,1,1), 'panel':(2,1024,1,1),
        'shared':(32,512,1,1), 'RF':(128,256,2,1)}
A_BASE,B_BASE,C_BASE = 0,1024,5120  # Packed 64-bit L2 words


class Ports:
    def __init__(self):
        self.mem = {name:[{} for _ in range(banks)] for name,(banks,*_) in SPEC.items()}
        self.tick = -1
        self.totals = Counter()
        self.peak = Counter()
        self.begin()

    def begin(self):
        self.tick += 1
        self.count = Counter()
        self.loads = Counter()
        self.seen = {}

    def touch(self,name,b,row,op):
        n,depth,read,write = SPEC[name]
        if not (0<=b<n and 0<=row<depth):
            raise ValueError(f'{name} address out of range')
        key = (name,b,'RW' if name=='L2' else op)
        self.count[key] += 1
        if self.count[key] > (read if op=='R' else write):
            raise ValueError(f'{name} bank {b} port conflict at tick {self.tick}')
        if self.seen.setdefault((name,b,row),op)!=op:
            raise ValueError('same-word collision')
        typ = name+'_'+op
        self.totals[typ] += 1
        self.loads[typ] += 1
        self.peak[typ] = max(self.peak[typ],self.loads[typ])

    def read(self,name,b,row):
        self.touch(name,b,row,'R')
        return self.mem[name][b][row]

    def write(self,name,b,row,value):
        self.touch(name,b,row,'W')
        self.mem[name][b][row] = value

    def load(self,word):
        return self.read('L2',word%16,word//16)


def bf16(x):
    # Input fixtures are exactly representable. Reject accidental rounding.
    bits = unpack('>I',pack('>f',x))[0]
    if bits & 65535:
        raise ValueError('input is not exact BF16')
    return bits>>16


def decode(x):
    return unpack('>f',pack('>I',x<<16))[0]


def f32(x):
    return unpack('>f',pack('>f',x))[0]


def problem(seed):
    rng = random.Random(seed)
    a = [[rng.randrange(-31,32) for _ in range(K)] for _ in range(M)]
    b = [[rng.randrange(-31,32) for _ in range(N)] for _ in range(K)]
    # Independent integer GEMM in original row/column order. No packed indexing.
    reference = [[sum(x*y for x,y in zip(row,col))/256 for col in zip(*b)] for row in a]
    return a,b,reference


def initial_l2(p,a,b):
    # Inputs are already tiled and B is transposed within each K group.
    words = [tuple(bf16(a[m+i][k+t]/16) for t in range(4))
             for m in range(0,M,16) for k in range(0,K,4) for i in range(16)]
    words += [tuple(bf16(b[k+t][n+j]/16) for t in range(4))
              for n in range(0,N,32) for k in range(0,K,4) for j in range(32)]
    if len(words)!=C_BASE:
        raise ValueError('input packing')
    for w,vals in enumerate(words):
        p.mem['L2'][w%16][w//16] = vals


def run(feedback=1,seed=288):
    if not isinstance(feedback,int) or feedback<1:
        raise ValueError('positive integral feedback interval required')
    p = Ports()
    a,b,reference = problem(seed)
    initial_l2(p,a,b)
    # First 256 ticks load B. Then 512 ticks preload A.
    for i in range(256):
        for j in range(16):
            p.write('shared',(i%2)*16+j,i//2,p.load(B_BASE+16*i+j))
        p.begin()
    for i in range(512):
        for j in range(2):
            p.write('panel',j,i,p.load(A_BASE+2*i+j))
        p.begin()

    def fill(block,t):
        for bank in range(2):
            p.write('RF',2*(t%8)+bank,16*(block%2)+t//8,
                    p.read('panel',bank,128*block+t))

    for t in range(128):
        fill(0,t)
        p.begin()
    first = p.tick
    pair_time = 16*feedback
    accum = [None,None]
    origin = [None,None]
    issue_count = [0,0]
    # One 16x32 pair uses 16 issues. Drain previous pair in 16 L2 writes.
    for tick in range(32*pair_time+16):
        pair,t = divmod(tick,pair_time)
        m,n = divmod(pair,8)
        parity = pair%2
        if pair>0 and t<16:
            if origin[1-parity]!=pair-1:
                raise ValueError('draining stale accumulator')
            for bank in range(16):
                p.write('L2',bank,C_BASE//16+16*(pair-1)+t,
                        tuple(accum[1-parity][t][2*bank:2*bank+2]))
        if pair<32:
            if t==0:
                accum[parity] = [[0.]*32 for i in range(16)]
                origin[parity] = pair
            at = tick%(8*pair_time)
            if m<3 and at<128:
                fill(m+1,at)
            if t%feedback==0:
                k = t//feedback
                left = [tuple(map(decode,p.read('RF',i,16*(m%2)+k))) for i in range(16)]
                right = [tuple(map(decode,p.read('shared',j,16*n+k))) for j in range(32)]
                for pipe in (0,1):
                    issue_count[pipe] += 1
                    for i in range(16):
                        for j in range(16*pipe,16*pipe+16):
                            dot = sum(x*y for x,y in zip(left[i],right[j]))
                            accum[parity][i][j] = f32(accum[parity][i][j]+dot)
        p.begin()
    # Read the completed image offline. These reads are outside the timed interval.
    out = [[None]*N for _ in range(M)]
    for row in range(512):
        for bank in range(16):
            values = p.mem['L2'][bank][C_BASE//16+row]
            i = (row//128)*16+row%16
            j = (row//16%8)*32+bank*2
            out[i][j:j+2] = values
    err = max(abs(out[i][j]-reference[i][j]) for i in range(M) for j in range(N))
    if err!=0:
        raise ValueError(f'GEMM mismatch {err}')
    return dict(seed=seed,feedback_ticks=feedback,preload_ticks=first,compute_ticks=32*pair_time,
                drain_tail_ticks=16,total_ticks=p.tick,issues_per_pipe=issue_count,
                macs=M*N*K,results=M*N,max_abs_error=err,ideal_slot_fraction=M*N*K/(2048*p.tick),
                peak_words_per_tick=dict(p.peak),total_words=dict(p.totals),
                fp32_le_sha256=hashlib.sha256(b''.join(pack('<f',x) for row in out for x in row)).hexdigest())


def study():
    trial = json.loads((ROOT/'results.json').read_text())['base_core']
    spare = trial['residual_mm2']*trial['util']*1e6
    return dict(status='SCHEDULE_MODEL_ONLY',shape_MKN=[M,K,N],fresh_B_per_tick=512,
                panel_B_per_tick=16,blocked_A_read_B_per_issue=128,blocked_B_read_B_per_issue=256,
                resident_bytes=dict(panel=8192,RF=4096,shared=32768,L2=106496,local_accumulators=4096),
                extra_cell_budget_um2=round(spare,5),
                max_um2_per_local_bit_before_routing_and_control=round(spare/32768,6),
                schedules=[run(1),run(4)])


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true')
    data = (json.dumps(study(),indent=2)+'\n').encode()
    path = ROOT/'feed.json'
    if parser.parse_args().check:
        if path.read_bytes()!=data:
            raise SystemExit('stale feed.json')
        print('BF16 feed study reproduced')
    else:
        path.write_bytes(data)
        print(data.decode())
