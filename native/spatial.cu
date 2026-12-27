// Device-only spatial index, in millimetres. XY bins are exactly 1/4 mm.
// A bin index is only a candidate filter. Every distance is tested in binary64.
using u32 = unsigned int;
struct P {double x,y,z;};
constexpr int W=1024, HALF=W/2;
__device__ inline int cell(double x) {return __double2int_rd(4.0*x)+HALF;}
__device__ inline int key(P p) {return W*cell(p.y)+cell(p.x);}
__device__ inline int tid() {return blockIdx.x*blockDim.x+threadIdx.x;}

extern "C" __global__ void count_cells(const P *in, int n, u32 *offset, u32 *overflow) {
    int i=tid();
    if(i>=n) return;
    P p=in[i];
    // Never launch a long-running quadratic job for coincident clouds or
    // index invalid coordinates, even if an external input was malformed.
    if(!(p.x>=-124. && p.x<124. && p.y>=-124. && p.y<124. && isfinite(p.z))) {
        atomicExch(overflow,1u); return;
    }
    if(atomicAdd(offset+key(p),1u)>=8192u) atomicExch(overflow,1u);
}

// 1024 lanes, 32 warps. The same inclusive scan is used for block totals.
__device__ inline u32 warp_sum(u32 v) {
    int lane=threadIdx.x%32;
    #pragma unroll
    for(int i=1;i<32;i*=2) {
        u32 u=__shfl_up_sync(0xffffffffu,v,i);
        if(lane>=i) v+=u;
    }
    return v;
}
extern "C" __global__ void prefix(u32 *data, u32 *blocks) {
    __shared__ u32 sums[32];
    int i=tid(), j=threadIdx.x, w=j/32;
    u32 v=warp_sum(data[i]);
    if((j&31)==31) sums[w]=v;
    __syncthreads();
    if(w==0) sums[j]=warp_sum(sums[j]);
    __syncthreads();
    data[i]=v+(w?sums[w-1]:0u);
    if(j==0 && blocks) blocks[blockIdx.x]=sums[31];
}
extern "C" __global__ void add_blocks(u32 *offset,const u32 *blocks) {
    if(blockIdx.x) offset[tid()]+=blocks[blockIdx.x-1];
    if(!tid()) offset[W*W]=blocks[W-1];
}

extern "C" __global__ void order_cells(const P *in,int n,u32 *offset,P *out,int *ids) {
    int i=tid();
    if(i>=n) return;
    P p=in[i];
    u32 k=atomicSub(offset+key(p),1u)-1u;
    out[k]=p; ids[k]=i;
}

__device__ inline double sq(double x) {return x*x;}
__device__ inline double d3(P a,P b) {
    return (sq(a.x-b.x)+sq(a.y-b.y))+sq(a.z-b.z);
}

// We only need to know whether an opposite-channel point is within
// the strict gate, and whether the inclusive same-channel count reaches 4.
extern "C" __global__ void paired(const P *a,int n,const int *ids,const u32 *bins,
                                 const P *b,const u32 *other,double radius,unsigned char *flags) {
    int i=tid();
    if(i>=n) return;
    P p=a[i];
    const double r2=radius*radius;
    int x=cell(p.x),y=cell(p.y);
    int s=__double2int_ru(radius*4.0);
    for(int j=y-s;j<=y+s;++j) {
        int k=j*W+x;
        u32 end=other[k+s+1];
        for(u32 t=other[k-s];t<end;++t) {
            if(d3(b[t],p)<r2) {flags[ids[i]]=1;return;}
        }
    }
    int count=0;
    for(int j=y-2;j<=y+2;++j) {
        int k=j*W+x;
        u32 end=bins[k+3];
        for(u32 t=bins[k-2];t<end;++t) {
            if(d3(a[t],p)<=0.4*0.4 && ++count>=4) {flags[ids[i]]=0;return;}
        }
    }
    flags[ids[i]]=2;
}

// Sorted eight minima. Ignore precisely the current point, not all points at zero.
__device__ inline void insert8(double (&a)[8], double d) {
    if(d>=a[7]) return;
    #pragma unroll
    for(int k=0;k<8;++k) {
        double t=a[k]; a[k]=fmin(t,d); d=fmax(t,d);
    }
}
extern "C" __global__ void mean_eight(const P *p,int n,const int *ids,
                                      const u32 *bins,double *mean) {
    int i=tid();
    if(i>=n) return;
    P q=p[i];
    int x=cell(q.x), y=cell(q.y);
    double a[8];
    #pragma unroll
    for(int k=0;k<8;++k) a[k]=1.e100;
    // A point outside the square is at least s/4 mm away. Return a
    // sentinel if the proof fails; the host resolves the rest exactly.
    for(int s=0;s<=20;++s) {
        // Legal scan inputs can lie only 16 bins from an edge. Sparse
        // imports must fall back before any shell crosses the allocation.
        if(x<s || x+s>=W || y<s || y+s>=W) break;
        for(int j=y-s;j<=y+s;++j) {
            int k=j*W+x;
            u32 first=bins[k-s],end=bins[k+s+1];
            bool side=(abs(j-y)<s);
            u32 split=side?bins[k-s+1]:end;
            for(u32 t=first;t<split;++t)
                if(t!=(u32)i) insert8(a,d3(p[t],q));
            if(side) for(u32 t=bins[k+s];t<end;++t) insert8(a,d3(p[t],q));
        }
        if(a[7]<=sq(s*0.25)) {
            double lo=(sqrt(a[0])+sqrt(a[1]))+(sqrt(a[2])+sqrt(a[3]));
            double hi=(sqrt(a[4])+sqrt(a[5]))+(sqrt(a[6])+sqrt(a[7]));
            mean[ids[i]]=(lo+hi)*0.125;
            return;
        }
    }
    mean[ids[i]]=-1.;
}

// Isolated unmatched points only. A tied nearest XY return at different Z
// is delegated to the original tree. Other records remain unchanged.
extern "C" __global__ void conflicts(const P *a,int n,const int *ids,const u32 *bins,
                                     const unsigned char *flags,double radius,
                                     double gap,unsigned char *drop) {
    int i=tid();
    if(i>=n) return;
    int id=ids[i];
    drop[id]=0;
    if(flags[id]!=2) return;
    P p=a[i];
    double best=radius*radius;
    int chosen=-1;
    bool tie=false;
    int x=cell(p.x),y=cell(p.y);
    int s=__double2int_ru(radius*4.0);
    for(int j=y-s;j<=y+s;++j) {
        int k=j*W+x;
        u32 end=bins[k+s+1];
        for(u32 t=bins[k-s];t<end;++t) {
            if(flags[ids[t]]!=1) continue;
            double d=sq(a[t].x-p.x)+sq(a[t].y-p.y);
            if(d<best) {best=d;chosen=t;tie=false;}
            else if(d==best && chosen>=0 && a[chosen].z!=a[t].z) tie=true;
        }
    }
    if(chosen>=0 && sqrt(best)<radius)
        drop[id]=tie?2:(fabs(a[chosen].z-p.z)>gap);
}


// Use a stable sentinel for all distance ties with distinct coordinates.
__device__ inline int nearest(const P *p,const u32 *bins,double2 q,double radius,double &distance) {
    int winner=-1;
    double best=radius*radius;
    bool tie=false;
    if(fabs(q.x)<126. && fabs(q.y)<126.) {
        int x=cell(q.x), y=cell(q.y);
        int s=__double2int_ru(4.0*radius);
        for(int j=y-s;j<=y+s;++j) {
            int k=j*W+x;
            u32 end=bins[k+s+1];
            for(u32 t=bins[k-s];t<end;++t) {
                P v=p[t];
                double d=sq(v.x-q.x)+sq(v.y-q.y);
                if(d<best) {best=d;winner=t;tie=false;}
                // Adaptive support also tests the radius of the observed
                // point. Equal heights at different XY may disagree there.
                else if(d==best && winner>=0 &&
                        (p[winner].z!=v.z || p[winner].x!=v.x || p[winner].y!=v.y)) tie=true;
            }
        }
    }
    distance=winner<0 ? -1. : sqrt(best);
    return tie ? -2 : winner;
}

extern "C" __global__ void nearest_xy(const P *p, const int *ids,const u32 *bins,
                                      const double2 *xy,int n,double radius,
                                      int *indices,double *distance) {
    int i=tid();
    if(i>=n) return;
    int winner=nearest(p,bins,xy[i],radius,distance[i]);
    indices[i]=winner<0 ? winner : ids[winner];
}

// Small generators only: X and Y for a rectangular grid, or squared radius,
// within-sector rank, annulus area factor and direction for a polar grid.
extern "C" __global__ void sample_grid(const P *p,const u32 *bins,const double *axes,
                                      int start,int n,int cols,int rows,int polar,
                                      double mask2,double radius,double support,
                                      double angular,double *out) {
    int i=tid();
    if(i>=n) return;
    int row=(i+start)/cols, col=(i+start)%cols;
    const double *v=axes+cols;
    double2 q={axes[col],v[row]};
    if(polar) {
        const double *area=v+rows, *direction=area+cols+2*row;
        double r=sqrt(q.x+q.y*area[col]);
        q.x=direction[0]*r; q.y=direction[1]*r;
    }
    double r2=sq(q.x)+sq(q.y),distance;
    out[i]=-1.;
    if(!(r2<=mask2)) return;
    int t=nearest(p,bins,q,radius,distance);
    if(t==-2) {out[i]=-2.;return;}
    if(t<0) return;
    P hit=p[t];
    if(angular>0. && radius>support && distance>=support) {
        double r=sqrt(r2),observed=sqrt(sq(hit.x)+sq(hit.y));
        if(fabs(observed-r)>support || sq(distance)>=sq(.16)+sq(r*angular)) return;
    }
    out[i]=hit.z;
}
