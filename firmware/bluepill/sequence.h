/* Shared by the target and host tests. No camera I/O, no home opcode.
 * PC sends one newline-terminated command at a time and waits for one reply.
 */
#ifndef OPTO_E2_SEQUENCE_H
#define OPTO_E2_SEQUENCE_H
#include <stdint.h>
#include <string.h>
#define LIGHT_MS 180u
#define IDLE_MS 3000u
#define MIN_VM_MV 10800u
#define MAX_VM_MV 13000u
#define MOTOR_RPM 60u
#define PULSES_PER_REV 3200u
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
    uint8_t direction;
} Cycle;
typedef enum {REJECT, IDENT, BEGIN, A_ON, B_ON, DARK, STEP, LAST, STOP,
              STATUS, PROBE_DRIVE, POSE_START, POSE_END, LINK_ID, ECHO, JOG} Action;

/* Both commands are passive even when the voltage divider on PA4 is absent.
   A challenge is exactly eight hexadecimal digits. No general command echo. */
static inline Action passive_request(const Cycle *s, const char *cmd) {
    if (s->phase!=IDLE) return REJECT;
    if (!strcmp(cmd,"BOARD?")) return LINK_ID;
    if (strncmp(cmd,"ECHO ",5)!=0 || strlen(cmd)!=13) return REJECT;
    for (unsigned i=5;i<13;i++) {
        if (!(('0'<=cmd[i]&&cmd[i]<='9') || ('A'<=cmd[i]&&cmd[i]<='F'))) return REJECT;
    }
    return ECHO;
}

static inline unsigned jog_pulses(const char *cmd) {
    if (strncmp(cmd,"JOG ",4) || !(cmd[4]=='+' || cmd[4]=='-')) return 0;
    /* Explicit allow-list, in quarters of a table degree. */
    if (!strcmp(cmd+5,"1")) return 10;
    if (!strcmp(cmd+5,"2")) return 20;
    if (!strcmp(cmd+5,"4")) return 40;
    if (!strcmp(cmd+5,"20")) return 200;
    if (!strcmp(cmd+5,"60")) return 600;
    return 0;
}

static inline void status_text(char text[9], uint32_t mv) {
    memcpy(text,"E1 00000",9);
    for(int i=7;i>=3;--i){text[i]=(char)('0'+mv%10);mv/=10;}
}

static inline Action advance(Cycle *s, const char *line, uint32_t mv){
    if(!strcmp(line,"!")){*s=(Cycle){0};return STOP;}
    Action passive=passive_request(s,line);
    if(passive!=REJECT)return passive;
    if(s->phase==IDLE && !strcmp(line,"ID?"))return IDENT;
    if(s->phase==IDLE && !strcmp(line,"STAT?"))return STATUS;
    if(mv<MIN_VM_MV || mv>MAX_VM_MV)goto error;
    switch(s->phase){
    case IDLE:
        if(!strcmp(line,"MOTOR?"))return PROBE_DRIVE;
        if(jog_pulses(line)){
            *s=(Cycle){.pulses=jog_pulses(line),.direction=(uint8_t)(line[4]=='+')};
            return JOG;
        }
        /* POSE never arms the motor. Zero remaining steps distinguish this
           cycle from a scan, including after a previous complete revolution. */
        if(!strcmp(line,"POSE")){
            *s=(Cycle){.phase=WAIT_A};
            return POSE_START;
        }
        if(!strcmp(line,"START 1"))s->pulses=10;
        else if(!strcmp(line,"START 2"))s->pulses=20;
        else if(!strcmp(line,"START 4"))s->pulses=40;
        else goto error;
        s->direction=1;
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
        if(!s->remaining){*s=(Cycle){0};return POSE_END;}
        s->phase=WAIT_MOVE;return DARK;
    case WAIT_MOVE:
        if(strcmp(line,"STEP") || !s->remaining)goto error;
        if(!--s->remaining){s->phase=IDLE;return LAST;}
        s->phase=WAIT_A;return STEP;
    }
error:
    *s=(Cycle){0};return REJECT;
}
static inline void motion_frame(uint8_t *out,unsigned pulses,uint8_t direction){
    /* Emm V5 Receive ACK mode, 1.8°, 16 subdivisions, 72:16 reduction.
       Relative move, 60 rpm motor speed, acceleration setting 120. */
    const uint8_t frame[]={1,0xFD,direction,0,MOTOR_RPM,120,
        (uint8_t)(pulses>>24),(uint8_t)(pulses>>16),(uint8_t)(pulses>>8),(uint8_t)pulses,0,0,0x6B};
    memcpy(out,frame,sizeof(frame));
}
static inline void position_frame(uint8_t *out,unsigned pulses){motion_frame(out,pulses,1);}
/* Valid only for the bounded relative moves allowed above. The speed ceiling
   bounds arrival time even if the first READY responses predate the move. */
static inline unsigned minimum_motion_ms(unsigned pulses){
    const unsigned divisor=MOTOR_RPM*PULSES_PER_REV;
    return (60000u*pulses+divisor-1u)/divisor;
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
