/* Exact sparse binary-mask and histogram operations used before Steger.
   No image resizing. Thresholding uses the whole frame and eight-connectivity. */
#include <stdint.h>
#include <string.h>
#include <stdlib.h>
#include <math.h>
#if defined(_WIN32)
#define API __declspec(dllexport)
#else
#define API __attribute__((visibility("default")))
#endif
#if defined(__x86_64__) && defined(__GNUC__)
#include <emmintrin.h>
#define USE_SSE2 1
#endif


typedef struct { int x0, x1, row, link, area; } Run;

static inline int root(Run *runs, int i) {
    while(runs[i].link!=i) {
        runs[i].link=runs[runs[i].link].link;
        i=runs[i].link;
    }
    return i;
}
static inline void join(Run *runs, int i, int j) {
    i=root(runs,i); j=root(runs,j);
    if(i==j) return;
    if(runs[i].area<runs[j].area) {int tmp=i; i=j; j=tmp;}
    runs[i].area+=runs[j].area;
    runs[j].link=i;
}

static inline int next_active(const float *p,int x,int w,float t) {
#if USE_SSE2
    const __m128 k=_mm_set1_ps(t);
    for(;x+16<=w;x+=16) {
        __m128 a=_mm_cmpge_ps(_mm_loadu_ps(p+x),k);
        __m128 b=_mm_cmpge_ps(_mm_loadu_ps(p+x+4),k);
        __m128 c=_mm_cmpge_ps(_mm_loadu_ps(p+x+8),k);
        __m128 d=_mm_cmpge_ps(_mm_loadu_ps(p+x+12),k);
        if(_mm_movemask_ps(_mm_or_ps(_mm_or_ps(a,b),_mm_or_ps(c,d)))) {
            unsigned bits=(unsigned)_mm_movemask_ps(a) | (unsigned)_mm_movemask_ps(b)<<4 |
                (unsigned)_mm_movemask_ps(c)<<8 | (unsigned)_mm_movemask_ps(d)<<12;
            return x+__builtin_ctz(bits);
        }
    }
#endif
    for(;x<w;++x) if(p[x]>=t) break;
    return x;
}

/* The caller owns a fresh zeroed destination. Dense/highly fragmented masks
   can use OpenCV without risking an unbounded run list. */
API int opt_components(const float *im, int width, int height, float cutoff,
                       int minimum, uint8_t *output) {
    if(width<=0 || height<=0 || (int64_t)width*height>16777216) return 0;
    int capacity=width*height/16+256;
    if(capacity>65536) capacity=65536;
    Run *runs=malloc((size_t)capacity*sizeof(Run));
    if(!runs) return 0;
    int n=0, prev=0;
    for(int y=0;y<height;++y) {
        const float *p=im+y*width;
        int x=0, prior=prev, start=n;
        while((x=next_active(p,x,width,cutoff))<width) {
            if(n==capacity) {free(runs);return 0;}
            int first=x++;
            while(x<width && p[x]>=cutoff) ++x;
            runs[n]=(Run){first,x,y,n,x-first};
            // Half-open runs may touch diagonally but cannot cross empty rows.
            while(prior<start && runs[prior].x1<first) ++prior;
            for(int j=prior;j<start && runs[j].x0<=x;++j) join(runs,n,j);
            ++n;
        }
        prev=start;
    }
    for(int i=0;i<n;++i) {
        if(runs[root(runs,i)].area>=minimum)
            memset(output+runs[i].row*width+runs[i].x0,255,(size_t)(runs[i].x1-runs[i].x0));
    }
    free(runs);
    return 1;
}
