/* Fused row-streaming, 8 pixels at a time. Mirrors OpenCV 5x5 on AVX2/FMA.
   Enabled only after an independent parity probe on the installed OpenCV.
   Lo/hi are output rows. The input halo is shared read-only between workers. */
#include <stdint.h>
#include <stdlib.h>
#if defined(_WIN32)
#define API __declspec(dllexport)
#else
#define API __attribute__((visibility("default")))
#endif

#if defined(__GNUC__) && defined(__x86_64__)
#include <immintrin.h>
#define WIDE __attribute__((target("avx2,fma")))
static WIDE inline __m256 signal8(const uint8_t *src,__m256 alpha) {
    // Two overlapping 16-byte reads span exactly eight BGR triples.
    __m128i lo=_mm_loadu_si128((const __m128i*)src);
    __m128i hi=_mm_loadu_si128((const __m128i*)(src+8));
    const __m128i r0=_mm_setr_epi8(2,5,8,11,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1);
    const __m128i r1=_mm_setr_epi8(6,9,12,15,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1);
    const __m128i b0=_mm_setr_epi8(0,3,6,9,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1);
    const __m128i b1=_mm_setr_epi8(4,7,10,13,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1);
    __m128i rr=_mm_unpacklo_epi32(_mm_shuffle_epi8(lo,r0),_mm_shuffle_epi8(hi,r1));
    __m128i bg=_mm_unpacklo_epi32(
        _mm_shuffle_epi8(_mm_max_epu8(lo,_mm_srli_si128(lo,1)),b0),
        _mm_shuffle_epi8(_mm_max_epu8(hi,_mm_srli_si128(hi,1)),b1));
    __m256 red=_mm256_cvtepi32_ps(_mm256_cvtepu8_epi32(rr));
    __m256 rest=_mm256_cvtepi32_ps(_mm256_cvtepu8_epi32(bg));
    return _mm256_max_ps(_mm256_sub_ps(red,_mm256_mul_ps(rest,alpha)),_mm256_setzero_ps());
}
static WIDE inline __m256 pair8(const float *a,const float *b){
    return _mm256_add_ps(_mm256_loadu_ps(a),_mm256_loadu_ps(b));
}
static WIDE int process(const uint8_t *a,const uint8_t *b,const uint8_t *dark,
                        int w,int h,int lo,int hi,float alpha,const float *kernel,
                        float *left,float *right,uint32_t *hist) {
    if(!a || !dark || !left || (!!b!=!!right) || w<16 || w>4096 || w%16 ||
       h<5 || h>4096 || lo<0 || lo>=hi || hi>h) return 0;
    const int step=w+4, lanes=b?2:1;
    float *buf=malloc((size_t)lanes*6*step*sizeof(float));
    if(!buf) return 0;
    uint32_t counts[2][8][256]={0};
    float *outputs[]={left,right};
    const __m256 k0=_mm256_set1_ps(kernel[0]),k1=_mm256_set1_ps(kernel[1]);
    const __m256 k2=_mm256_set1_ps(kernel[2]),factor=_mm256_set1_ps(alpha);
    for(int y=lo-2;y<hi+2;++y) {
        // BORDER_REFLECT_101 at sensor edges, never at worker boundaries.
        int r=y<0?-y:(y>=h?2*h-y-2:y);
        float *s=buf+2;
        for(int x=0;x<w;x+=8) {
            size_t i=3*(size_t)(r*w+x);
            __m256 bg=signal8(dark+i,factor);
            __m256 u=_mm256_sub_ps(signal8(a+i,factor),bg);
            _mm256_storeu_ps(s+x,_mm256_max_ps(u,_mm256_setzero_ps()));
            if(b) {
                __m256 v=_mm256_sub_ps(signal8(b+i,factor),bg);
                _mm256_storeu_ps(s+step+x,_mm256_max_ps(v,_mm256_setzero_ps()));
            }
        }
        for(int j=0;j<lanes;++j) {
            float *p=s+j*step;
            p[-2]=p[2];p[-1]=p[1];p[w]=p[w-2];p[w+1]=p[w-3];
            float *ring=buf+(lanes+j*5)*step;
            float *row=ring+((y+5)%5)*step;
            for(int x=0;x<w;x+=8) {
                float *q=p+x;
                __m256 acc=_mm256_mul_ps(pair8(q-1,q+1),k1);
                acc=_mm256_fmadd_ps(_mm256_loadu_ps(q),k2,acc);
                _mm256_storeu_ps(row+x,_mm256_fmadd_ps(pair8(q-2,q+2),k0,acc));
            }
            if(y<lo+2) continue;
            float *dst=outputs[j]+(y-2)*w;
            const float *v0=ring+((y+1)%5)*step,*v1=ring+((y+2)%5)*step;
            const float *v2=ring+((y+3)%5)*step,*v3=ring+((y+4)%5)*step;
            for(int x=0;x<w;x+=8) {
                __m256 v=_mm256_mul_ps(_mm256_loadu_ps(v2+x),k2);
                v=_mm256_fmadd_ps(pair8(v1+x,v3+x),k1,v);
                v=_mm256_fmadd_ps(pair8(v0+x,row+x),k0,v);
                _mm256_storeu_ps(dst+x,v);
                uint32_t q[8];
                _mm256_storeu_si256((__m256i*)q,_mm256_cvttps_epi32(v));
                for(int k=0;k<8;++k) ++counts[j][k][q[k]&255];
            }
        }
    }
    free(buf);
    for(int j=0;j<lanes;++j) for(int k=0;k<256;++k) {
        uint32_t sum=0;
        for(int i=0;i<8;++i) sum+=counts[j][i][k];
        hist[256*j+k]=sum;
    }
    return 1;
}
#endif

API int opt_prepare(const uint8_t *a,const uint8_t *b,const uint8_t *dark,
                    int w,int h,int lo,int hi,float alpha,const float *kernel,
                    float *left,float *right,uint32_t *hist) {
#if defined(__GNUC__) && defined(__x86_64__)
    if(__builtin_cpu_supports("avx2") && __builtin_cpu_supports("fma"))
        return process(a,b,dark,w,h,lo,hi,alpha,kernel,left,right,hist);
#else
    (void)a;(void)b;(void)dark;(void)w;(void)h;(void)lo;(void)hi;
    (void)alpha;(void)kernel;(void)left;(void)right;(void)hist;
#endif
    return 0;
}
