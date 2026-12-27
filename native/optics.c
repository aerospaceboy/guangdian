/* Optional E4 image kernel. Keep the order of operations identical to float32
   OpenCV/NumPy: V=max(R-alpha*max(G,B),0), then D=max(Von-Voff,0).
   No global buffers or retained pointers. Both channels share the same dark term. */
#include <stdint.h>
#include <stddef.h>
#if defined(_WIN32)
#define API __declspec(dllexport)
#else
#define API __attribute__((visibility("default")))
#endif

#if defined(__GNUC__) && (defined(__x86_64__) || defined(__i386__))
#include <tmmintrin.h>
#define VEC __attribute__((target("ssse3")))
#define OPT_X86 1

static VEC inline __m128 red4(const uint8_t *im, __m128 alpha){
    const __m128i red_index=_mm_setr_epi8(2,-1,-1,-1,5,-1,-1,-1,8,-1,-1,-1,11,-1,-1,-1);
    const __m128i bg_index=_mm_setr_epi8(0,-1,-1,-1,3,-1,-1,-1,6,-1,-1,-1,9,-1,-1,-1);
    const __m128i src=_mm_loadu_si128((const __m128i*)im);
    const __m128i bg=_mm_max_epu8(src,_mm_srli_si128(src,1));
    const __m128 r=_mm_cvtepi32_ps(_mm_shuffle_epi8(src,red_index));
    const __m128 rest=_mm_cvtepi32_ps(_mm_shuffle_epi8(bg,bg_index));
    return _mm_max_ps(_mm_sub_ps(r,_mm_mul_ps(alpha,rest)),_mm_setzero_ps());
}

static VEC size_t block(const uint8_t *a,const uint8_t *b,const uint8_t *dark,
                            size_t n,float alpha,float *left,float *right){
    size_t i=0;
    const __m128 k=_mm_set1_ps(alpha);
    /* A load is 16 bytes; six BGR pixels suffice. The final 2..5 pixels
       are handled with scalar loads. No padding between rows is assumed. */
    for(;i+6<=n;i+=4){
        const __m128 bg=red4(dark+3*i,k);
        _mm_storeu_ps(left+i,_mm_max_ps(_mm_sub_ps(red4(a+3*i,k),bg),_mm_setzero_ps()));
        if(b)_mm_storeu_ps(right+i,_mm_max_ps(_mm_sub_ps(red4(b+3*i,k),bg),_mm_setzero_ps()));
    }
    return i;
}
#endif

static inline float red(const uint8_t *p,float alpha){
    const float r=p[2]-alpha*(float)(p[0]>p[1]?p[0]:p[1]);
    return r>0.f?r:0.f;
}
API int opt_version(void){
#if OPT_X86
    __builtin_cpu_init();
    return __builtin_cpu_supports("ssse3")?41:40;
#else
    return 40;
#endif
}
API void opt_difference(const uint8_t *a,const uint8_t *b,const uint8_t *dark,
                         size_t n,float alpha,float *left,float *right,int vectorized){
    size_t i=0;
#if OPT_X86
    if(vectorized && __builtin_cpu_supports("ssse3"))
        i=block(a,b,dark,n,alpha,left,right);
#else
    (void)vectorized;
#endif
    for(;i<n;i++){
        const float bg=red(dark+3*i,alpha);
        const float u=red(a+3*i,alpha)-bg;
        left[i]=u>0.f?u:0.f;
        if(b){
            const float v=red(b+3*i,alpha)-bg;
            right[i]=v>0.f?v:0.f;
        }
    }
}


/* Two neighbouring unblurred transverse sections. All indices are checked
   before touching an image, including the optional transpose. */
API int opt_sections(const uint8_t *on, const uint8_t *off, const int32_t *uv,
                     size_t n, int width, int height, int transpose,
                     float alpha, float *out, uint8_t *lit) {
    const int w=transpose?height:width;
    const int h=transpose?width:height;
    if(w<3 || h<17)return 0;
    for(size_t i=0;i<n;i++){
        int u=uv[3*i],v=uv[3*i+1],s=uv[3*i+2];
        if(u<1 || u>=w-1 || v<8 || v>=h-8 || (s!=-1 && s!=1))return 0;
        for(int dx=0;dx<2;dx++){
            int a=u+s*dx;
            for(int b=v-8;b<=v+8;b++){
                size_t pixel=transpose?(size_t)a*width+b:(size_t)b*width+a;
                const uint8_t *p=on+3*pixel;
                *out++=red(p,alpha)-red(off+3*pixel,alpha);
                *lit++=p[2];
            }
        }
    }
    return 1;
}
