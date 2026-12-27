/* E6 dispatcher with the E2 wire protocol. Hardware and the native test executable
   supply separate clock, GPIO, ADC, USB-state and UART adapters.
   Only the target translation unit links to STM32 HAL. */
#ifndef OPTO_E2_CONTROLLER_H
#define OPTO_E2_CONTROLLER_H
#include "sequence.h"

static volatile uint8_t fault=0, busy=0, queued=0, live=0, lit=0;
static volatile uint8_t laser_latched;
static volatile char fault_reason;
static volatile uint8_t line_open; /* 0 unknown, 1 DTR asserted, 2 explicitly closed */
enum { DARK_MS=4, SETTLE_MS=4 };
static volatile uint32_t exposure_start=0, command_start=0;
static char input[24], command[24];
static unsigned cursor;
static uint8_t drive_active;
static Cycle cycle={0};

static volatile uint32_t rx_start;
static volatile uint8_t partial;
static uint8_t carriage;
/* Last job only, RAM only. A successful read or an idle abort never erases
   a failed job. Steps count completed confirmations, not encoder readings. */
typedef struct {
    char mode, result;
    unsigned last_mv, low_mv, pulses, steps, light_ms, motion_ms;
    uint8_t active;
} Job;
static volatile Job job={.mode='B',.result='R'};
static char reason;
static void begin_job(char mode, unsigned mv){
    job=(Job){.mode=mode,.result='R',.last_mv=mv,.low_mv=mv,.active=1};
    reason='C';
}
static void remember_mv(unsigned mv){
    if(job.active){
        job.last_mv=mv;
        if(mv<job.low_mv)job.low_mv=mv;
    }
}
static void finish_job(char result){
    if(job.active){
        job.result=fault?fault_reason:result;
        job.active=0;
    }
}
static void digits(char *p,unsigned value,unsigned width){
    while(width){p[--width]=(char)('0'+value%10);value/=10;}
}
static const char *job_text(void){
    static char text[]="E6 BR 00000 00000 00000 0000 000 0000 0";
    text[3]=job.mode;text[4]=job.result;
    digits(text+6,job.last_mv,5);digits(text+12,job.low_mv,5);
    digits(text+18,job.pulses,5);digits(text+24,job.steps,4);
    digits(text+29,job.light_ms,3);digits(text+33,job.motion_ms,4);
    text[38]=(char)('0'+laser_latched);
    return text;
}
static void outputs_off(void){
    gpio_off();
    if(lit){
        lit=0;
        uint32_t duration=HAL_GetTick()-exposure_start;
        if(duration>job.light_ms)job.light_ms=duration>999?999:duration;
    }
}
static void trip_as(char why){
    outputs_off();
    if(!fault){fault_reason=why;fault=1;}
}
static void trip(void){trip_as('A');}

/* Reset/power cycle only, never clear the latch on USB reconnect or ABORT.
   Read the wired flags again just before asserting a laser output. */
static int laser_alarm(void){
    if(laser_fault_pin())laser_latched=1;
    return laser_latched;
}

static void supervisor_tick(void){
    uint32_t now=HAL_GetTick();
    if(live && laser_alarm())trip_as('P');
    else if(lit && elapsed(now,exposure_start,LIGHT_MS))trip_as('L');
    else if(partial && elapsed(now,rx_start,250u))trip_as('F');
    else if(live && elapsed(now,command_start,IDLE_MS))trip_as('I');
    else if(live && !usb_connected())trip_as('U');
}

static void reset_rx(void){
    partial=0;cursor=0;queued=0;carriage=0;
}
/* Hosts that never send DTR retain the USB and timeout guards. A falling
   edge invalidates even a queued move that has not been dispatched yet. */
static void control_lines(unsigned value){
    if(value&1u)line_open=1;
    else if(line_open==1 || live || busy || queued || partial){
        line_open=2;trip_as('U');reset_rx();
    }
}
static void receive_bytes(const uint8_t *buf,uint32_t n){
    if(line_open==2)return;
    for(uint32_t i=0;i<n;i++){
        unsigned c=buf[i];
        if(c=='!'){trip();reset_rx();break;}
        if(c=='\n'&&!cursor&&!carriage)continue;
        if(busy||queued||cursor>=sizeof(input)-1||(carriage&&c!='\n')){
            trip_as('F');reset_rx();break;
        }
        if(!partial){rx_start=HAL_GetTick();partial=1;}
        if(c=='\r'){carriage=1;continue;}
        if(c=='\n'){
            carriage=0;partial=0;
            if(!cursor)continue;
            input[cursor]=0;
            memcpy(command,input,cursor+1);
            cursor=0;queued=1;
        }else if(c>=32&&c<=126)input[cursor++]=(char)c;
        else{trip_as('F');reset_rx();break;}
    }
}
static int drive_status(void){
    const uint8_t query[]={1,0x3A,0x6B};
    return exchange(query,sizeof(query));
}
static int valid_supply(void){
    uint32_t mv=vm_mv(sample());
    remember_mv(mv);
    if(mv>=MIN_VM_MV && mv<=MAX_VM_MV)return 1;
    reason='V';return 0;
}
static int checked_status(void){
    int state=drive_status();
    if(state<0)reason='N';
    else if((state&13)!=1)reason='M';
    else return state;
    return -1;
}
static int motion_permitted(void){
    if(!usb_connected()){trip_as('U');return 0;}
    if(laser_alarm()){trip_as('P');return 0;}
    return !fault;
}
static int move_next(void){
    uint8_t frame[13];motion_frame(frame,cycle.pulses,cycle.direction);
    unsigned minimum=minimum_motion_ms(cycle.pulses);
    clear_uart();
    if(!motion_permitted())return 0;
    if(exchange(frame,sizeof(frame))!=2){reason='K';return 0;}
    uint32_t start=HAL_GetTick();unsigned count=0;
    while(!elapsed(HAL_GetTick(),start,850)){
        HAL_Delay(10);
        if(fault)return 0;
        if(!valid_supply())return -1;
        int x=checked_status();
        if(x<0)return 0;
        count=(ready(x)&&elapsed(HAL_GetTick(),start,minimum))?count+1:0;
        if(count==2){
            HAL_Delay(15);
            if(fault)return 0;
            if(!valid_supply())return -1;
            /* A late stall after the first two READY replies must not
               release the next camera frame or increment the counter. */
            int final=checked_status();
            if(final<0)return 0;
            if(!ready(final)){reason='M';return 0;}
            if(!valid_supply())return -1;
            if(elapsed(HAL_GetTick(),start,850))break;
            return motion_permitted();
        }
    }
    reason='T';return 0;
}
static void cancel_cycle(void){
    outputs_off();
    if(drive_active)motor_stop();
    drive_active=0;live=0;cycle=(Cycle){0};
    finish_job(reason);
}
static const char *handle(char *cmd){
    static char status[9];
    /* Extinguish immediately, before the ADC read or any serial exchange. */
    if(lit || !strcmp(cmd,"OFF"))outputs_off();
    if(fault||!usb_connected())return "ABORT";
    Action passive=passive_request(&cycle,cmd);
    if(passive==LINK_ID || passive==ECHO){
        outputs_off();
        return passive==LINK_ID?"OP3D-E2":cmd+5;
    }
    if(cycle.phase==IDLE && !strcmp(cmd,"DIAG?"))return job_text();
    if(cycle.phase==IDLE && !strcmp(cmd,"LSTAT?")){
        return laser_alarm()?"LASER":"E5 READY";
    }
    if(laser_alarm()){
        reason='P';cancel_cycle();
        return "LASER";
    }
    uint32_t mv=vm_mv(sample());
    if(fault||!usb_connected())return "ABORT";
    command_start=HAL_GetTick();
    remember_mv(mv);
    Action a=advance(&cycle,cmd,mv);
    if(a==BEGIN)begin_job('S',mv);
    if(a==JOG)begin_job(cmd[4],mv);
    if(a==POSE_START)begin_job('P',mv);
    if(a==STATUS){status_text(status,mv);return status;}
    if(a==PROBE_DRIVE){
        /* Read status only. No enable, homing, movement or laser output. */
        outputs_off();
        clear_uart();
        int state=drive_status();
        if(state<0)return "NO_REPLY";
        if(state&12)return "FAULT";
        if(!(state&1))return "DISABLED";
        return ready(state)?"READY":"BUSY";
    }
    if(a==IDENT){
        if(mv<MIN_VM_MV || mv>MAX_VM_MV)return "VOLT";
        return "OP3D-D";
    }
    if(a==BEGIN||a==JOG){
        outputs_off();
        clear_uart();
        live=1;
        int s=checked_status();
        if(!ready(s) || fault){
            if(s>=0)reason='M';
            cancel_cycle();return "MOTOR";
        }
        drive_active=1;
        if(a==BEGIN)return "OK";
    }
    if(a==POSE_START){outputs_off();live=1;return "OK";}
    if(a==POSE_END||a==DARK){
        outputs_off();
        HAL_Delay(DARK_MS);
        if(a==POSE_END){live=0;finish_job('O');}
        return fault?"ABORT":"OK";
    }
    if(a==A_ON||a==B_ON){
        outputs_off();
        HAL_Delay(DARK_MS);
        if(fault)return "ABORT";
        if(!valid_supply()){cancel_cycle();return "VOLT";}
        __disable_irq();
        if(!fault && usb_connected() && !laser_alarm()){
            exposure_start=HAL_GetTick();lit=1;
            gpio_on(a==A_ON);
        }else trip_as(laser_latched?'P':'U');
        __enable_irq();
        /* Count settling inside the 180 ms exposure cap. A response is
           never proof of optical extinction or of actual light output. */
        HAL_Delay(SETTLE_MS);
        if(fault)return "ABORT";
        if(!valid_supply()){cancel_cycle();return "VOLT";}
        return "OK";
    }
    if(a==STEP||a==LAST||a==JOG){
        outputs_off();
        uint32_t start=HAL_GetTick();
        int result=move_next();
        unsigned duration=HAL_GetTick()-start;
        if(duration>job.motion_ms)job.motion_ms=duration>9999?9999:duration;
        if(result!=1){cancel_cycle();return result<0?"VOLT":"MOTOR";}
        job.pulses+=cycle.pulses;job.steps++;
        if(a==JOG){drive_active=0;live=0;cycle=(Cycle){0};finish_job('O');return "OK";}
        if(a==LAST){drive_active=0;live=0;finish_job('O');return "DONE";}
        return "OK";
    }
    reason=(mv<MIN_VM_MV||mv>MAX_VM_MV)?'V':'C';
    cancel_cycle();
    return reason=='V'?"VOLT":"ORDER";
}

#endif
