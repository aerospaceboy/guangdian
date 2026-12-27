/* CPU cross-view validation on a 0.5 mm XY lattice. Bins only reject
   impossible candidates. All final decisions use binary64 distances. */
#include <math.h>
#include <stdint.h>
#include <stdlib.h>

#ifdef _WIN32
#define API __declspec(dllexport)
#else
#define API __attribute__((visibility("default")))
#endif

enum { W = 512, N = W*W, MAX_BIN = 8192, MAX_POINTS = 4000000 };
typedef struct { double x,y,z; uint32_t id; } Point;
typedef struct { uint32_t *start, length; Point *points; } Grid;

static inline int bin(double x, double y) {
    return ((int)floor(y*2.0) + W/2)*W + (int)floor(x*2.0) + W/2;
}
static inline double sq(double x) { return x*x; }
static inline double xy2(Point a, Point b) { return sq(a.x-b.x) + sq(a.y-b.y); }

static int build(Grid *g, const double *p, uint32_t n) {
    g->length = n;
    g->start = calloc(N+1, sizeof(*g->start));
    g->points = malloc(n * sizeof(Point));
    if (!g->start || !g->points) return 0;
    for (uint32_t i=0; i<n; ++i) {
        const double *v = p + 3*i;
        if (!(fabs(v[0]) < 126 && fabs(v[1]) < 126 && isfinite(v[2]))) return 0;
        if (++g->start[bin(v[0],v[1])] > MAX_BIN) return 0;
    }
    for (int k=1; k<=N; ++k) g->start[k] += g->start[k-1];
    for (uint32_t i=n; i>0; --i) {
        const double *v = p + 3*(i-1);
        uint32_t j = --g->start[bin(v[0],v[1])];
        g->points[j] = (Point){v[0], v[1], v[2], i-1};
    }
    return 1;
}

/* Strict cross-view match, inclusive own-view count (including self). */
static inline int enough(const Grid *g, Point v, int k, double limit, int paired) {
    int need = paired ? 1 : 4;
    const int offset[3] = {0, -W, W};
    for (int r=0; r<3; ++r) {
        int j = k + offset[r];
        uint32_t end = g->start[j+2];
        for (uint32_t t=g->start[j-1]; t<end; ++t) {
            const Point u = g->points[t];
            double d = xy2(u,v) + sq(u.z-v.z);
            if ((paired ? d < limit : d <= limit) && --need==0) return 1;
        }
    }
    return 0;
}

/* Classification reads the entire opposite channel but writes only
   flags[first:end]. Join these tiles before reading neighbouring flags. */
API void opt_grid_flags(const Grid *a, uint32_t first, uint32_t end, const Grid *b,
                        double radius, uint8_t *flags) {
    if (end>a->length) return;
    for (uint32_t i=first; i<end; ++i) {
        Point p = a->points[i];
        int k = bin(p.x,p.y);
        if (enough(b,p,k,sq(radius),1)) flags[i] = 1;
        else flags[i] = enough(a,p,k,sq(.4),0) ? 0 : 2;
    }
}

API int opt_grid_drop(const Grid *a, double radius, double gap,
                      const uint8_t *flags, uint8_t *drop) {
    for (uint32_t i=0; i<a->length; ++i) {
        if (flags[i] != 2) continue;
        Point p = a->points[i];
        int k = bin(p.x,p.y), found=0, tie=0;
        double best=sq(radius), z=0;
        for (int j=k-W; j<=k+W; j+=W) {
            uint32_t end=a->start[j+2];
            for (uint32_t t=a->start[j-1]; t<end; ++t) {
                if (flags[t] != 1) continue;
                const Point q = a->points[t];
                double d = xy2(p,q);
                if (d < best) { best=d; z=q.z; found=1; tie=0; }
                else if (d == best && found && z != q.z) tie=1;
            }
        }
        if (found && sqrt(best) < radius) {
            if (tie) return 0; /* Need scipy's exact tie order. */
            drop[p.id] = fabs(z-p.z) > gap;
        }
    }
    return 1;
}

static int classify(const Grid *a, const Grid *b, double radius, double gap,
                    uint8_t *flags, uint8_t *drop) {
    opt_grid_flags(a,0,a->length,b,radius,flags);
    for (uint32_t i=0; i<a->length; ++i) drop[i]=0;
    return opt_grid_drop(a,radius,gap,flags,drop);
}

API int opt_conflicts(const double *a, uint32_t n, const double *b, uint32_t m,
                      double radius, double gap, uint8_t *da, uint8_t *db) {
    if (!n || !m || n>MAX_POINTS || m>MAX_POINTS || n+m>MAX_POINTS ||
        !(radius>0 && radius<=0.5 && isfinite(gap))) return 0;
    Grid left={0}, right={0};
    uint8_t *flags = malloc(n>m?n:m);
    int ok = flags && build(&left,a,n) && build(&right,b,m) &&
             classify(&left,&right,radius,gap,flags,da) &&
             classify(&right,&left,radius,gap,flags,db);
    free(flags);
    free(left.start); free(left.points);
    free(right.start); free(right.points);
    return ok;
}


/* Read-only shared index for CPU tile queries. The caller joins every
   worker before releasing the index. All accumulation is per point. */
API Grid *opt_grid_new(const double *points, uint32_t n) {
    if (!n || n>MAX_POINTS) return NULL;
    Grid *g = calloc(1, sizeof(*g));
    if (!g) return NULL;
    if (build(g,points,n)) return g;
    free(g->start); free(g->points); free(g);
    return NULL;
}

API void opt_grid_free(Grid *g) {
    if (!g) return;
    free(g->start); free(g->points); free(g);
}

static inline void append8(double *best, double d) {
    if (d >= best[7]) return;
    int i=7;
    for (; i>0 && d<best[i-1]; --i) best[i]=best[i-1];
    best[i]=d;
}

API void opt_grid_means(const Grid *g, uint32_t first, uint32_t end, double *out) {
    if (end > g->length) return;
    for (uint32_t i=first; i<end; ++i) {
        Point p=g->points[i];
        int k=bin(p.x,p.y);
        double dx=p.x-(k%W-W/2)*.5;
        double dy=p.y-(k/W-W/2)*.5;
        double px=dx<.25?dx:.5-dx, py=dy<.25?dy:.5-dy;
        double margin=px<py?px:py;
        double d[8] = {INFINITY, INFINITY, INFINITY, INFINITY,
                       INFINITY, INFINITY, INFINITY, INFINITY};
        out[p.id] = -1.0;
        /* Each shell extends the covered square. Certify the eighth
           distance before returning it. Sparse tails go back to the tree. */
        for (int s=0; s<=8; ++s) {
            if (k%W<s || k%W+s>=W || k/W<s || k/W+s>=W) break;
            for (int row=-s; row<=s; ++row) {
                /* A whole row can be rejected by its distance along Y.
                   Compare in mm before reading the candidate point array. */
                if (row && d[7]<sq(row>0 ? row*.5-dy : (-row-1)*.5+dy)) continue;
                int x=k+row*W;
                int whole = row==-s || row==s;
                uint32_t begin=g->start[x-s], stop=g->start[x+s+1];
                uint32_t split=whole ? stop : g->start[x-s+1];
                for (uint32_t u=begin; u<split; ++u) {
                    if (u==i) continue;
                    Point q=g->points[u];
                    append8(d, xy2(p,q)+sq(p.z-q.z));
                }
                if (!whole) for (uint32_t u=g->start[x+s]; u<stop; ++u) {
                    Point q=g->points[u];
                    append8(d, xy2(p,q)+sq(p.z-q.z));
                }
            }
            if (d[7] <= sq(s*0.5+margin)) {
                double lo=(sqrt(d[0])+sqrt(d[1]))+(sqrt(d[2])+sqrt(d[3]));
                double hi=(sqrt(d[4])+sqrt(d[5]))+(sqrt(d[6])+sqrt(d[7]));
                out[p.id]=(lo+hi)*0.125;
                break;
            }
        }
    }
}


static inline int nearest(const Grid *g, double x, double y, double radius, double *dist) {
    const int s=radius<=.5 ? 1 : 2;
    double best=radius*radius;
    int win=-1, tie=0;
    if (fabs(x)<127 && fabs(y)<127) {
        int k=bin(x,y);
        for (int r=-s; r<=s; ++r) {
            int j=k+r*W;
            uint32_t stop=g->start[j+s+1];
            for (uint32_t t=g->start[j-s]; t<stop; ++t) {
                const Point q=g->points[t];
                double d=sq(q.x-x)+sq(q.y-y);
                if (d<best) { best=d; win=(int)t; tie=0; }
                else if (d==best && win>=0 && (q.z!=g->points[win].z ||
                         q.x!=g->points[win].x || q.y!=g->points[win].y)) tie=1;
            }
        }
    }
    *dist=win<0 ? INFINITY : sqrt(best);
    return tie ? -2 : win;
}

API void opt_grid_nearest(const Grid *g, uint32_t first, uint32_t end, const double *xy,
                          double radius, double *dist, int32_t *index) {
    if (!(radius>0 && radius<=1.)) return;
    for (uint32_t i=first; i<end; ++i) {
        const int t=nearest(g,xy[2*i],xy[2*i+1],radius,dist+i);
        index[i]=t==-2 ? -2 : (t<0 ? (int)g->length : (int)g->points[t].id);
    }
}

/* Implicit queries: no per-cell XY, point IDs or distances cross the ABI.
   -2 asks Python to resolve the tie, -1 is outside the support. Valid surface
   heights are nonnegative, including an observed zero inside a through hole. */
API void opt_grid_samples(const Grid *g, uint32_t first, uint32_t end, const double *axes,
                          int cols, int rows, int polar, double mask2, double radius,
                          double support, double angular, double *out) {
    const double *v=axes+cols, *area=v+rows;
    for (uint32_t i=first; i<end; ++i) {
        int row=(int)i/cols, col=(int)i%cols;
        double x=axes[col], y=v[row];
        if (polar) {
            const double *direction=area+cols+2*row;
            double r=sqrt(x+y*area[col]);
            x=direction[0]*r; y=direction[1]*r;
        }
        double r2=sq(x)+sq(y), distance;
        out[i]=-1;
        if (!(r2<=mask2)) continue;
        int t=nearest(g,x,y,radius,&distance);
        if (t==-2) { out[i]=-2; continue; }
        if (t<0) continue;
        Point q=g->points[t];
        if (angular>0 && radius>support && distance>=support) {
            double r=sqrt(r2), observed=sqrt(sq(q.x)+sq(q.y));
            if (fabs(observed-r)>support || sq(distance)>=sq(.16)+sq(r*angular)) continue;
        }
        out[i]=q.z;
    }
}
