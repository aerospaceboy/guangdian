/* E5: ordered double precision accumulators. Keep -ffp-contract=off.
   All arrays belong to one call and the native path retains no pointers. */
#include <math.h>
#include <stdint.h>
#include <stddef.h>

#ifdef _WIN32
#define API __declspec(dllexport)
#else
#define API __attribute__((visibility("default")))
#endif

API int opt_metric_abi(void) { return 3; }

/* Compact only a freshly rotated, private profile. Never modify source XYZ. */
API int opt_clip_profile(double *p, int n, double radius2) {
    int j=0;
    for (int i=0; i<n; ++i) {
        const double x=p[3*i], y=p[3*i+1], z=p[3*i+2];
        if (!isfinite(x) || !isfinite(y) || !isfinite(z) ||
            !(x*x+y*y<=radius2)) continue;
        if (i!=j) { p[3*j]=x; p[3*j+1]=y; p[3*j+2]=z; }
        ++j;
    }
    return j;
}

/* Normalize measured zeros exactly once. The two squared radii describe
   all accepted observations and the subset able to contribute volume. */
API int opt_surface_samples(const double *in, int n, double tol, double height,
                            double *points, double *out_z, double *radii) {
    int j=0;
    double full=0, raised=0;
    for (int i=0; i<n; ++i) {
        double x=in[3*i], y=in[3*i+1], z=in[3*i+2];
        if (!isfinite(x) || !isfinite(y) || !isfinite(z) || z>height+tol) return -1;
        if (z < -tol) continue;
        if (z <= tol) z=0;
        const double r2=x*x+y*y;
        if (r2>full) full=r2;
        if (z>0 && r2>raised) raised=r2;
        points[3*j]=x; points[3*j+1]=y; points[3*j+2]=z;
        out_z[j++]=z;
    }
    out_z[j]=NAN;
    radii[0]=full; radii[1]=raised;
    return j;
}

/* Keep separate per-block totals in the same row-major order as bincount.
   Combining fractional and whole layers in one accumulator changes rounding. */
API int opt_layers(const double *z, int rows, int cols, const double *area,
                   double dz, int levels, double *whole, double *fraction) {
    if (!(dz>0) || rows<=0 || cols<=0 || levels<2) return 0;
    for (int r=0; r<rows; ++r) {
        for (int c=0; c<cols; ++c) {
            double v=z[(size_t)r*cols+c];
            if (!(v>0) || !isfinite(v)) continue;
            double layer=v/dz;
            if (!(layer<levels-1)) return 0;
            int k=(int)layer;
            double f=layer-k;
            whole[k]+=area[c]*(1.-f);
            fraction[k+1]+=area[c]*f;
        }
    }
    return 1;
}

/* Same cell numbering and within-bin addition order as four np.bincounts. */
API int opt_moments(const double *p, size_t n, int width, double step,
                    int32_t *ids, int64_t *counts, double *sums) {
    if (width < 4 || width > 1024 || !(step > 0.0) || !isfinite(step)) return 0;
    const int m = width * width;
    for (size_t i = 0; i < n; ++i, p += 3) {
        double x = floor(p[0] / step) + width / 2;
        double y = floor(p[1] / step) + width / 2;
        /* The tangent calculation also reads the four cardinal neighbours. */
        if (!(x >= 1 && x < width-1 && y >= 1 && y < width-1 && isfinite(p[2]))) return 0;
        int key = (int)y * width + (int)x;
        ids[i] = key;
        ++counts[key];
        sums[key] += p[0];
        sums[m + key] += p[1];
        sums[2*m + key] += p[2];
        sums[3*m + key] += p[2] * p[2];
    }
    return 1;
}

API int opt_scatter(const double *p, size_t n, const int32_t *ids, int m,
                    const double *cx, const double *cy, const double *cz,
                    const double *sx, const double *sy, const uint8_t *half,
                    double *scatter, int64_t *counts, double *stats) {
    if (m <= 0 || m > 1024*1024) return 0;
    for (size_t i = 0; i < n; ++i, p += 3) {
        int j = ids[i];
        if (j < 0 || j >= m) return 0;
        double dz = p[2] - cz[j] - sx[j] * (p[0] - cx[j]) - sy[j] * (p[1] - cy[j]);
        double sq = dz * dz;
        scatter[j] += sq;
        if (half != NULL) {
            int k = j + (half[i] ? m : 0);
            ++counts[k];
            stats[k] += dz;
            stats[2*m + k] += sq;
        }
    }
    return 1;
}

/* Stream exactly the oriented fan mesh used by closed_surface(). The
   reference point lies on Z=0, so the two basal triangles contribute zero.
   No explicit vertex and face arrays or point-cloud-sized temporary. */
typedef struct { double x, y, z; } Vec;
typedef struct { double sum, compensation; } Acc;

static inline void tetra(Acc *v, Vec a, Vec b, Vec c) {
    const double det = a.x*(b.y*c.z - b.z*c.y)
                     + a.y*(b.z*c.x - b.x*c.z)
                     + a.z*(b.x*c.y - b.y*c.x);
    double y = det - v->compensation;
    double total = v->sum + y;
    v->compensation = (total - v->sum) - y;
    v->sum = total;
}

static inline double height(const double *grid, int cols, int rows, int x, int y) {
    if ((unsigned)x >= (unsigned)cols || (unsigned)y >= (unsigned)rows) return 0.0;
    const double v = grid[(size_t)y * cols + x];
    return v > 0.0 && isfinite(v) ? v : 0.0;
}

static inline double corner(double center, double side, double next, double diagonal) {
    /* A diagonal-only contact shares no vertex. This preserves holes and
       disconnected islands even when they meet at the same XY coordinate. */
    if (!side && !next) return center;
    return (center + side + next + diagonal) /
           (1 + (side > 0.0) + (next > 0.0) + (diagonal > 0.0));
}

API double opt_fan_volume(const double *grid, int cols, int rows, double pitch,
                          const double *xs, const double *ys) {
    if (cols < 1 || rows < 1 || !(pitch > 0.0)) return NAN;
    Acc acc = {0, 0};
    const double rx = xs[cols/2], ry = ys[rows/2];
    const double x0 = xs[0] - pitch/2, y0 = ys[0] - pitch/2;
    for (int r = 0; r < rows; ++r) {
        for (int c = 0; c < cols; ++c) {
            const double z = height(grid, cols, rows, c, r);
            if (z == 0.0) continue;
            const double neighbours[4] = {
                height(grid,cols,rows,c,r-1), height(grid,cols,rows,c+1,r),
                height(grid,cols,rows,c,r+1), height(grid,cols,rows,c-1,r)
            };
            Vec point[4];
            for (int k = 0; k < 4; ++k) {
                int right = k == 1 || k == 2, upper = k >= 2;
                double diag = height(grid,cols,rows,c+(right?1:-1),r+(upper?1:-1));
                point[k] = (Vec){ (c+right)*pitch+x0-rx, (r+upper)*pitch+y0-ry,
                    corner(z, neighbours[(k+3)%4], neighbours[k], diag) };
            }
            const Vec center = { xs[c]-rx, ys[r]-ry, z };
            for (int k = 0; k < 4; ++k) {
                const Vec a = point[k], b = point[(k+1)%4];
                tetra(&acc, a, b, center);
                if (!neighbours[k]) {
                    const Vec low_a = { a.x, a.y, 0 }, low_b = { b.x, b.y, 0 };
                    tetra(&acc, a, low_a, low_b);
                    tetra(&acc, a, low_b, b);
                }
            }
        }
    }
    return acc.sum / 6.0;
}
