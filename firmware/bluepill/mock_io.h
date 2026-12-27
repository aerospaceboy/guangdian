/* Host-only test doubles for the low-level I/O. Never included by build.py. */
#ifndef OPTO_MOCK_IO
#define OPTO_MOCK_IO
#include <assert.h>
#include <string.h>
#include <stdint.h>
#include <stdio.h>

static struct {
    uint32_t now;
    uint16_t adc;
    int connected, light, status, ack, stuck, steps, stops, commands;
    int samples, starts, abort_at, unplug_at, drop_at, surge_at;
    int abort_during_adc, disconnect_during_adc, abort_during_status;
    int disconnect_before_gpio;
    int status_calls, status_after, late_state, delay_at_status, delay_ms;
    int dtr_drop_at, disconnect_on_status, laser_on_status, drop_on_status;
    int laser_low, laser_after, low_before_gpio, abort_before_gpio;
    long long signed_pulses;
    uint8_t last_frame[13];
} hw;

static void supervisor_tick(void);
static void trip(void);
static void control_lines(unsigned value);
/* A USB state transition just after the last 1 ms supervisor tick, immediately
   before a GPIO write. The command must check the bus again inside the guard. */
static void __disable_irq(void) {
    if(hw.disconnect_before_gpio)hw.connected=0;
    if(hw.low_before_gpio)hw.laser_low=1;
    if(hw.abort_before_gpio)trip();
}
static void __enable_irq(void) {}
static uint32_t HAL_GetTick(void){return hw.now;}
static int usb_connected(void){return hw.connected;}
static int laser_fault_pin(void){return hw.laser_low;}
static void gpio_off(void){hw.light=0;}
static void gpio_on(int left){
    assert(!hw.light && hw.connected && !hw.laser_low);
    hw.light=left?1:2;
    hw.starts++;
}
static void HAL_Delay(unsigned count){
    for(unsigned i=0;i<count;i++){
        hw.now++;
        if(hw.abort_at && hw.now==(uint32_t)hw.abort_at)trip();
        if(hw.unplug_at && hw.now==(uint32_t)hw.unplug_at)hw.connected=0;
        if(hw.dtr_drop_at && hw.now==(uint32_t)hw.dtr_drop_at)control_lines(0);
        if(hw.drop_at && hw.now==(uint32_t)hw.drop_at)hw.adc=0;
        if(hw.surge_at && hw.now==(uint32_t)hw.surge_at)hw.adc=4095;
        if(hw.laser_after>0 && --hw.laser_after==0)hw.laser_low=1;
        supervisor_tick();
    }
}
static uint16_t sample(void){
    hw.samples++;
    if(hw.abort_during_adc)trip();
    if(hw.disconnect_during_adc)hw.connected=0;
    return hw.adc;
}
static void motor_stop(void){assert(!hw.light);hw.stops++;}
static void clear_uart(void){}
static int exchange(const uint8_t *buf,unsigned len){
    assert(hw.light==0);
    assert(buf[0]==1 && buf[len-1]==0x6B);
    hw.commands++;
    if(buf[1]==0x3A){
        assert(len==3);
        hw.status_calls++;
        if(hw.status_calls==hw.delay_at_status)HAL_Delay((unsigned)hw.delay_ms);
        if(hw.status_calls==hw.disconnect_on_status)hw.connected=0;
        if(hw.status_calls==hw.laser_on_status)hw.laser_low=1;
        if(hw.status_calls==hw.drop_on_status)hw.adc=0;
        if(hw.abort_during_status)trip();
        if(hw.status_calls==hw.status_after)return hw.late_state;
        if(hw.stuck && hw.steps)return hw.stuck;
        return hw.status;
    }
    assert(buf[1]==0xFD && len==13);
    assert(buf[2]<=1 && !buf[3] && buf[4]==60 && buf[5]==120);
    assert(buf[6]==0 && buf[7]==0 && buf[10]==0 && buf[11]==0);
    unsigned p=((unsigned)buf[8]<<8)|buf[9];
    assert(p==10 || p==20 || p==40 || p==200 || p==600);
    hw.signed_pulses+=(buf[2]?1LL:-1LL)*p;
    hw.steps++;
    memcpy(hw.last_frame,buf,13);
    return hw.ack;
}

#include "controller.h"
static void reset_mock(void){
    memset(&hw,0,sizeof(hw));
    hw.connected=1;
    hw.status=3;hw.ack=2;hw.adc=2685;
    cycle=(Cycle){0};reset_rx();
    job=(Job){.mode='B',.result='R'};
    line_open=0;reason=0;fault_reason=0;
    fault=0;drive_active=0;lit=0;live=0;busy=0;laser_latched=0;
}
static void process_fault(void){
    if(fault){cancel_cycle();reset_rx();fault=0;busy=0;}
}
static const char *push_bytes(const char *text){
    receive_bytes((const uint8_t*)text,(uint32_t)strlen(text));
    if(fault){process_fault();return NULL;}
    if(!queued)return NULL;
    busy=1;queued=0;
    const char *result=handle(command);
    busy=0;
    if(fault){process_fault();return NULL;}
    return result;
}
#endif
