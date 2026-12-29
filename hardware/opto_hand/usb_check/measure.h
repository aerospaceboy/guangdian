#ifndef OPTO3D_MEASURE_H
#define OPTO3D_MEASURE_H
#include <stdint.h>
#include <string.h>
#ifndef VDDA_MV
#define VDDA_MV 3300u
#endif
static inline uint32_t vm_mv(uint16_t n) {
    /* 100k / 22k divider. 64 bit intermediate supports a calibrated VDDA. */
    return (uint32_t)(((uint64_t)n*VDDA_MV*122u+45045u)/(4095u*22u));
}
static inline void decimal(uint8_t *s,unsigned width,uint32_t n) {
    while(width){s[--width]=(uint8_t)('0'+n%10);n/=10;}
}
static inline unsigned snapshot(uint8_t *out,uint16_t raw,int armed,int hall,int expo) {
    static const char format[]="OP3C ARM=0 HALL=0 EXP=0 ADC=0000 VM_mV=00000\r\n";
    memcpy(out,format,sizeof(format));
    decimal(out+9,1,armed);decimal(out+16,1,hall);decimal(out+22,1,expo);
    decimal(out+28,4,raw);decimal(out+39,5,vm_mv(raw));
    return sizeof(format)-1;
}
#endif
