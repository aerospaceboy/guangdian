/* E5 dispatcher with the E2 wire protocol. Hardware and the native test executable
   supply separate clock, GPIO, ADC, USB-state and UART adapters.
   Only the target translation unit links to STM32 HAL. */
#ifndef OPTO_E2_CONTROLLER_H
#define OPTO_E2_CONTROLLER_H
#include "sequence.h"

static volatile uint8_t fault=0, busy=0, queued=0, live=0, lit=0;
static volatile uint8_t laser_latched;
enum { DARK_MS=4, SETTLE_MS=4 };
static volatile uint32_t exposure_start=0, command_start=0;
static char input[24], command[24];
static unsigned cursor;
static uint8_t drive_active;
static Cycle cycle={0};

static volatile uint32_t rx_start;
static volatile uint8_t partial;
static uint8_t carriage;
static void outputs_off(void){
    gpio_off();
    lit=0;
}
static void trip(void){
    outputs_off();fault=1;
}

/* Reset/power cycle only, never clear the latch on USB reconnect or ABORT.
   Read the wired flags again just before asserting a laser output. */
static int laser_alarm(void){
    if(laser_fault_pin())laser_latched=1;
    return laser_latched;
}

static void supervisor_tick(void){
    uint32_t now=HAL_GetTick();
    if((partial&&elapsed(now,rx_start,250u)) || (lit&&elapsed(now,exposure_start,LIGHT_MS)) ||
       (live&&(laser_alarm() || elapsed(now,command_start,IDLE_MS) || !usb_connected())))trip();
}

static void reset_rx(void){
    partial=0;cursor=0;queued=0;carriage=0;
}
static void receive_bytes(const uint8_t *buf,uint32_t n){
    for(uint32_t i=0;i<n;i++){
        unsigned c=buf[i];
        if(c=='!'){trip();reset_rx();break;}
        if(c=='\n'&&!cursor&&!carriage)continue;
        if(busy||queued||cursor>=sizeof(input)-1||(carriage&&c!='\n')){
            trip();reset_rx();break;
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
        else{trip();reset_rx();break;}
    }
}
static int drive_status(void){
    const uint8_t query[]={1,0x3A,0x6B};
    return exchange(query,sizeof(query));
}
static int valid_supply(void){
    uint32_t mv=vm_mv(sample());
    return mv>=MIN_VM_MV && mv<=MAX_VM_MV;
}
static int move_next(void){
    uint8_t frame[13];motion_frame(frame,cycle.pulses,cycle.direction);
    unsigned minimum=minimum_motion_ms(cycle.pulses);
    clear_uart();
    if(exchange(frame,sizeof(frame))!=2)return 0;
    uint32_t start=HAL_GetTick();unsigned count=0;
    while(!elapsed(HAL_GetTick(),start,850)){
        HAL_Delay(10);
        if(fault)return 0;
        if(!valid_supply())return -1;
        int x=drive_status();
        if(x<0 || (x&13)!=1)return 0;
        count=(ready(x)&&elapsed(HAL_GetTick(),start,minimum))?count+1:0;
        if(count==2){
            HAL_Delay(15);
            if(fault)return 0;
            if(!valid_supply())return -1;
            return !fault;
        }
    }
    return 0;
}
static void cancel_cycle(void){
    outputs_off();
    if(drive_active)motor_stop();
    drive_active=0;live=0;cycle=(Cycle){0};
}
static const char *handle(char *cmd){
    static char status[9];
    /* Extinguish immediately, before the ADC read or any serial exchange. */
    if(!strcmp(cmd,"OFF"))outputs_off();
    if(fault||!usb_connected())return "ABORT";
    Action passive=passive_request(&cycle,cmd);
    if(passive==LINK_ID || passive==ECHO){
        outputs_off();
        return passive==LINK_ID?"OP3D-E2":cmd+5;
    }
    if(cycle.phase==IDLE && !strcmp(cmd,"LSTAT?")){
        return laser_alarm()?"LASER":"E5 READY";
    }
    if(laser_alarm()){
        cancel_cycle();
        return "LASER";
    }
    uint32_t mv=vm_mv(sample());
    if(fault||!usb_connected())return "ABORT";
    command_start=HAL_GetTick();
    Action a=advance(&cycle,cmd,mv);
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
        if(!ready(drive_status()) || fault){cancel_cycle();return "MOTOR";}
        drive_active=1;
        if(a==BEGIN)return "OK";
    }
    if(a==POSE_START){outputs_off();live=1;return "OK";}
    if(a==POSE_END||a==DARK){
        outputs_off();
        HAL_Delay(DARK_MS);
        if(a==POSE_END)live=0;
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
        }else trip();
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
        int result=move_next();
        if(result!=1){cancel_cycle();return result<0?"VOLT":"MOTOR";}
        if(a==JOG){drive_active=0;live=0;cycle=(Cycle){0};return "OK";}
        if(a==LAST){drive_active=0;live=0;return "DONE";}
        return "OK";
    }
    cancel_cycle();
    return (mv<MIN_VM_MV||mv>MAX_VM_MV)?"VOLT":"ORDER";
}

#endif
