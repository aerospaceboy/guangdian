/* Sparse separable derivative pass for the calibrated 25-sample kernels.
   The final incomplete 8-column group of each ROI follows OpenCV's scalar
   arithmetic. All other groups use explicit FMA. Runtime probes gate use. */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#if defined(_WIN32)
#define API __declspec(dllexport)
#else
#define API __attribute__((visibility("default")))
#endif
#if defined(__GNUC__) && defined(__x86_64__)
#include <immintrin.h>
#define WIDE __attribute__((target("avx2,fma")))
enum { R=12, K=25, BAND=64 };
typedef struct { int tag; float v[3][8]; } Row;

static inline int reflect(int x,int w){
    return x<0 ? -1-x : (x>=w? 2*w-x-1 :x);
}
static WIDE inline __m256 accumulate(__m256 a,float b,__m256 v,int tail){
    const __m256 k=_mm256_set1_ps(b);
    if(tail) return _mm256_add_ps(_mm256_mul_ps(a,k),v);
    return _mm256_fmadd_ps(a,k,v);
}
static WIDE inline Row *horizontal(Row *cache,const float *src,const float *kernels,
                                 int w,int h,int x,int y,int stride,int tail){
    int row=reflect(y,h);
    Row *r=cache+(row%K)*stride+x/8;
    int tag=(row*w+x+1)*2+tail;
    if(r->tag==tag) return r;
    const float *line=src+row*w;
    float padded[K+7];
    if(x<R || x+R+7>=w) {
        for(int i=0;i<K+7;++i) padded[i]=line[reflect(x+i-R,w)];
        line=padded;
    } else line+=x-R;
    __m256 a=_mm256_setzero_ps(), b=a, c=a;
    for(int i=0;i<K;++i){
        __m256 v=_mm256_loadu_ps(line+i);
        a=accumulate(v,kernels[i],a,tail);
        b=accumulate(v,kernels[K+i],b,tail);
        c=accumulate(v,kernels[2*K+i],c,tail);
    }
    _mm256_storeu_ps(r->v[0],a);
    _mm256_storeu_ps(r->v[1],b);
    _mm256_storeu_ps(r->v[2],c);
    r->tag=tag;
    return r;
}

static WIDE inline void tile(Row *cache,const float *src,const float *k,int w,int h,
                            int x,int y,int stride,int tail,float *result) {
    Row *mid=horizontal(cache,src,k,w,h,x,y,stride,tail);
    __m256 s=_mm256_loadu_ps(mid->v[0]);
    __m256 d=_mm256_loadu_ps(mid->v[1]);
    __m256 dd=_mm256_loadu_ps(mid->v[2]);
    __m256 gx=_mm256_mul_ps(d,_mm256_set1_ps(k[R]));
    __m256 gy=_mm256_setzero_ps(),gxy=gy;
    __m256 gxx=_mm256_mul_ps(dd,_mm256_set1_ps(k[R]));
    __m256 gyy=_mm256_mul_ps(s,_mm256_set1_ps(k[2*K+R]));
    for(int j=1;j<=R;++j){
        Row *lo=horizontal(cache,src,k,w,h,x,y-j,stride,tail);
        Row *hi=horizontal(cache,src,k,w,h,x,y+j,stride,tail);
        __m256 u=_mm256_loadu_ps(lo->v[0]),v=_mm256_loadu_ps(hi->v[0]);
        __m256 du=_mm256_loadu_ps(lo->v[1]),dv=_mm256_loadu_ps(hi->v[1]);
        __m256 ddu=_mm256_loadu_ps(lo->v[2]),ddv=_mm256_loadu_ps(hi->v[2]);
        gx=accumulate(_mm256_add_ps(du,dv),k[R+j],gx,tail);
        gy=accumulate(_mm256_sub_ps(v,u),k[K+R+j],gy,tail);
        gxx=accumulate(_mm256_add_ps(ddu,ddv),k[R+j],gxx,tail);
        gxy=accumulate(_mm256_sub_ps(dv,du),k[K+R+j],gxy,tail);
        gyy=accumulate(_mm256_add_ps(u,v),k[2*K+R+j],gyy,tail);
    }
    _mm256_storeu_ps(result,gx);
    _mm256_storeu_ps(result+8,gy);
    _mm256_storeu_ps(result+16,gxx);
    _mm256_storeu_ps(result+24,gxy);
    _mm256_storeu_ps(result+32,gyy);
}

static WIDE int derivatives(const float *im,const uint8_t *mask,const float *k,
                            int w,int h,int n,int *ij,float *out){
    const int stride=(w+7)/8;
    Row *cache=calloc((size_t)K*stride,sizeof(Row));
    if(!cache) return 0;
    int total=0;
    for(int y0=0;y0<h;y0+=BAND) {
        int first=total,x0=w,x1=0;
        int end=(y0+BAND<h?y0+BAND:h)*w;
        int i=y0*w;
        for(;i+32<=end;i+=32){
            __m256i a=_mm256_loadu_si256((const __m256i*)(mask+i));
            unsigned active=~(unsigned)_mm256_movemask_epi8(_mm256_cmpeq_epi8(a,_mm256_setzero_si256()));
            while(active) {
                if(total>=n){free(cache);return 0;}
                int id=i+__builtin_ctz(active);
                active&=active-1u;
                int x=id%w;
                ij[total]=id/w;ij[n+total]=x;
                if(x<x0) x0=x;
                if(x>x1) x1=x;
                ++total;
            }
        }
        for(;i<end;++i) if(mask[i]){
            if(total>=n){free(cache);return 0;}
            int x=i%w;
            ij[total]=i/w;ij[n+total]=x;
            if(x<x0) x0=x;
            if(x>x1) x1=x;
            ++total;
        }
        x0=(x0>R?x0-R:0);
        x1=(x1+R+1<w?x1+R+1:w);
        int j=first;
        while(j<total){
            int y=ij[j],x=x0+((ij[n+j]-x0)/8)*8;
            float values[40];
            tile(cache,im,k,w,h,x,y,stride,x+8>x1,values);
            do{
                int lane=ij[n+j]-x;
                for(int l=0;l<5;++l) out[l*n+j]=values[8*l+lane];
                ++j;
            }while(j<total && ij[j]==y && ij[n+j]<x+8);
        }
    }
    free(cache);
    return total==n;
}
#endif

API int opt_ridges(const float *im,const uint8_t *mask,const float *k,
                   int w,int h,int n,int *ij,float *out){
#if defined(__GNUC__) && defined(__x86_64__)
    if(w>=32 && h>=32 && w<=4096 && h<=4096 && n>0 && n<=w*h &&
       __builtin_cpu_supports("avx2") && __builtin_cpu_supports("fma"))
        return derivatives(im,mask,k,w,h,n,ij,out);
#else
    (void)im;(void)mask;(void)k;(void)w;(void)h;(void)n;(void)ij;(void)out;
#endif
    return 0;
}
