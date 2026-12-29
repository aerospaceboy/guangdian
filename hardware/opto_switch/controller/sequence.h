/* Shared by the target and host tests. No camera I/O, no home opcode.
 * PC sends one newline-terminated command at a time and waits for one reply.
 */
#ifndef OPTO_D_SEQUENCE_H
#define OPTO_D_SEQUENCE_H
#include <stdint.h>
#include <string.h>
#define LIGHT_MS 180u
#define IDLE_MS 3000u
#define MIN_VM_MV 10800u
#define MAX_VM_MV 13000u
#ifndef VDDA_MV
#define VDDA_MV 3300u
#endif
static inline uint32_t vm_mv(uint16_t n){
    return (uint32_t)(((uint64_t)n*VDDA_MV*122u+45045u)/(4095u*22u));
}
typedef enum {IDLE, WAIT_A, LIGHT_A, WAIT_B, LIGHT_B, WAIT_MOVE} Phase;
typedef struct {
    Phase phase;
    unsigned pulses, remaining;
} Cycle;
typedef enum {REJECT, IDENT, BEGIN, A_ON, B_ON, DARK, STEP, LAST, STOP} Action;

static inline Action advance(Cycle *s, const char *line, uint32_t mv){
    if(!strcmp(line,"!")){s->phase=IDLE;return STOP;}
    if(s->phase==IDLE && !strcmp(line,"ID?"))return IDENT;
    if(mv<MIN_VM_MV || mv>MAX_VM_MV)goto error;
    switch(s->phase){
    case IDLE:
        if(!strcmp(line,"START 1"))s->pulses=10;
        else if(!strcmp(line,"START 2"))s->pulses=20;
        else if(!strcmp(line,"START 4"))s->pulses=40;
        else goto error;
        s->remaining=14400u/s->pulses;
        s->phase=WAIT_A;return BEGIN;
    case WAIT_A:
        if(strcmp(line,"A"))goto error;
        s->phase=LIGHT_A;return A_ON;
    case LIGHT_A:
        if(strcmp(line,"OFF"))goto error;
        s->phase=WAIT_B;return DARK;
    case WAIT_B:
        if(strcmp(line,"B"))goto error;
        s->phase=LIGHT_B;return B_ON;
    case LIGHT_B:
        if(strcmp(line,"OFF"))goto error;
        s->phase=WAIT_MOVE;return DARK;
    case WAIT_MOVE:
        if(strcmp(line,"STEP") || !s->remaining)goto error;
        if(!--s->remaining){s->phase=IDLE;return LAST;}
        s->phase=WAIT_A;return STEP;
    }
error:
    s->phase=IDLE;return REJECT;
}
static inline void position_frame(uint8_t *out,unsigned pulses){
    /* Emm V5 Receive ACK mode, 1.8°, 16 subdivisions, 72:16 reduction.
       Relative move, DIR=1, 60 rpm motor speed, acceleration setting 120. */
    const uint8_t frame[]={1,0xFD,1,0,60,120,0,0,0,(uint8_t)pulses,0,0,0x6B};
    memcpy(out,frame,sizeof(frame));
}
static inline int reply_value(uint8_t opcode,const uint8_t *r){
    if(r[0]!=1||r[1]!=opcode||r[3]!=0x6B)return -1;
    return r[2];
}
static inline int ready(int status){
    return status>=0 && (status&15)==3;
}
static inline int elapsed(uint32_t now,uint32_t start,uint32_t span){
    return (uint32_t)(now-start)>=span;
}
#endif
