/* Test the production dispatcher, parser, timeout and alarm handling with simulated I/O. */
#include "mock_io.h"
#include <stdlib.h>
#define EXPECT(cmd,res) do {const char *out=push_bytes(cmd "\n");assert(out&&strcmp(out,res)==0);}while(0)

static void fully_off(void){
    assert(!hw.light && !drive_active && !live && !lit && cycle.phase==IDLE);
}
static void roundtrip(int step){
    static const char *begin[]={"","START 1\n","START 2\n","","START 4\n"};
    reset_mock();
    unsigned n=(unsigned)(1440/step);
    assert(!strcmp(push_bytes(begin[step]),"OK"));
    for(unsigned i=0;i<n;i++){
        EXPECT("A","OK");assert(hw.light==1);
        HAL_Delay(17);
        EXPECT("OFF","OK");assert(!hw.light);
        EXPECT("B","OK");assert(hw.light==2);
        HAL_Delay(15);
        EXPECT("OFF","OK");assert(!hw.light);
        EXPECT("STEP",i+1==n?"DONE":"OK");
    }
    fully_off();
    assert(hw.signed_pulses==14400 && hw.steps==(int)n);
    assert(hw.starts==2*(int)n && !hw.stops);
    assert(job.pulses==14400&&job.steps==n&&job.mode=='S'&&job.result=='O');
    assert(job.light_ms==SETTLE_MS+17);
}
static void test_transport(void){
    reset_mock();
    hw.adc=0;
    EXPECT("BOARD?","OP3D-E2");
    for(int i=0;i<10000;i++){
        char query[24];
        snprintf(query,sizeof(query),"ECHO %08X\r\n",i);
        char part[24]={0};int split=1+i%14;
        memcpy(part,query,(size_t)split);
        assert(!push_bytes(part));
        const char *result=push_bytes(query+split);
        assert(result && !strncmp(query+5,result,8) && strlen(result)==8);
    }
    fully_off();
    assert(hw.commands==0 && hw.samples==0);
    EXPECT("JOG +1","VOLT");
    EXPECT("A","VOLT");
    EXPECT("START 4","VOLT");
    EXPECT("MOTOR?","VOLT");
    EXPECT("POSE","VOLT");fully_off();
    assert(!hw.commands && !hw.starts);
    hw.adc=2685;
    assert(!push_bytes("JOG +1\nJOG +1\n"));
    assert(!push_bytes("JOG +1\r2\n"));
    assert(!push_bytes("JOG +1!\n"));
    assert(!push_bytes("01234567890123456789012345"));
    assert(!push_bytes("JOG +"));HAL_Delay(250);assert(fault);process_fault();
    EXPECT("1","ORDER");assert(hw.steps==0);
    busy=1;assert(!push_bytes("STEP\n"));fully_off();assert(hw.steps==0);
    EXPECT("STAT?","E1 11999");EXPECT("ID?","OP3D-D");EXPECT("MOTOR?","READY");
    hw.status=0;EXPECT("MOTOR?","DISABLED");EXPECT("JOG +4","MOTOR");
    hw.status=1;EXPECT("MOTOR?","BUSY");
    hw.status=7;EXPECT("MOTOR?","FAULT");
    hw.status=-1;EXPECT("MOTOR?","NO_REPLY");fully_off();
}
static void timing(void){
    reset_mock();
    hw.now=UINT32_MAX-60;
    EXPECT("POSE","OK");EXPECT("A","OK");
    assert(hw.now-exposure_start==SETTLE_MS);
    HAL_Delay(LIGHT_MS-SETTLE_MS-1);assert(hw.light==1 && !fault);
    HAL_Delay(1);assert(!hw.light&&fault);process_fault();fully_off();
    assert(!hw.commands && !hw.stops);
    EXPECT("START 1","OK");HAL_Delay(3000);process_fault();fully_off();assert(hw.stops==1);
    EXPECT("START 2","OK");EXPECT("A","OK");
    hw.connected=0;HAL_Delay(1);assert(fault&&!hw.light);process_fault();fully_off();
    hw.connected=1;EXPECT("POSE","OK");EXPECT("A","OK");
    EXPECT("B","ORDER");fully_off();
    EXPECT("POSE","OK");EXPECT("A","OK");hw.adc=0;EXPECT("OFF","VOLT");fully_off();
    assert(!hw.steps);
}
static void boundary_cases(void){
    reset_mock();
    assert(!push_bytes("\n\r\n"));
    assert(!push_bytes("BOA"));
    HAL_Delay(249);
    assert(!strcmp(push_bytes("RD?\r\n"),"OP3D-E2"));
    EXPECT("ECHO ","ORDER");
    EXPECT("ECHO a0000001","ORDER");
    EXPECT("ECHO /0000000","ORDER");
    EXPECT("ECHO :0000000","ORDER");
    EXPECT("JOG 4","ORDER");
    EXPECT("JOG +0","ORDER");
    EXPECT("JOG +004","ORDER");
    EXPECT("JOG -61","ORDER");
    EXPECT("JOG +1x","ORDER");
    assert(!hw.steps&&!hw.starts);
    EXPECT("JOG +1","OK");EXPECT("JOG -2","OK");EXPECT("JOG +1","OK");
    assert(hw.steps==3&&!hw.signed_pulses);
    reset_mock();
    EXPECT("POSE","OK");EXPECT("A","OK");EXPECT("OFF","OK");EXPECT("B","OK");EXPECT("OFF","OK");
    fully_off();assert(!hw.commands&&!hw.steps&&hw.starts==2);
    EXPECT("POSE","OK");EXPECT("STEP","ORDER");fully_off();
    EXPECT("POSE","OK");EXPECT("A","OK");EXPECT("OFF","OK");EXPECT("A","ORDER");fully_off();
    EXPECT("POSE","OK");EXPECT("A","OK");EXPECT("OFF","OK");EXPECT("B","OK");
    EXPECT("STEP","ORDER");fully_off();
    EXPECT("START 1","OK");EXPECT("A","OK");EXPECT("OFF","OK");EXPECT("B","OK");
    EXPECT("OFF","OK");EXPECT("STEP STEP","ORDER");fully_off();
    assert(!hw.steps);
    reset_mock();hw.adc=0;EXPECT("ID?","VOLT");
    hw.adc=4095;EXPECT("ID?","VOLT");EXPECT("START 1","VOLT");fully_off();
    reset_mock();hw.surge_at=6;EXPECT("JOG +60","VOLT");fully_off();
    reset_mock();hw.stuck=-1;EXPECT("JOG +1","MOTOR");fully_off();
    reset_mock();hw.status=-1;EXPECT("START 1","MOTOR");fully_off();
    reset_mock();hw.connected=0;EXPECT("START 1","ABORT");fully_off();
    reset_mock();hw.disconnect_during_adc=1;EXPECT("JOG +60","ABORT");fully_off();
    reset_mock();hw.abort_during_adc=1;assert(!push_bytes("JOG -60\n"));fully_off();assert(!hw.commands);
    reset_mock();hw.abort_during_status=1;assert(!push_bytes("JOG +60\n"));fully_off();assert(!hw.steps);
    reset_mock();EXPECT("POSE","OK");hw.disconnect_before_gpio=1;
    assert(!push_bytes("A\n"));fully_off();assert(!hw.starts);
    reset_mock();trip();assert(!strcmp(handle("POSE"),"ABORT"));process_fault();fully_off();
    /* Exercise the pure sequencer too, including corrupt state recovery. */
    Cycle c={.phase=WAIT_MOVE};
    assert(advance(&c,"STEP",12000)==REJECT && c.phase==IDLE);
    c.phase=(Phase)99;
    assert(advance(&c,"A",12000)==REJECT && c.phase==IDLE);
    assert(advance(&c,"BOARD?",0)==LINK_ID);
    assert(advance(&c,"!",0)==STOP);
}
static void fault_paths(void){
    reset_mock();EXPECT("JOG +60","OK");fully_off();
    assert(hw.now>=188+10+15 && hw.steps==1 && hw.signed_pulses==600);
    reset_mock();EXPECT("JOG -20","OK");fully_off();
    assert(hw.now>=63+10+15 && hw.steps==1 && hw.signed_pulses==-200);
    reset_mock();hw.ack=-1;
    EXPECT("JOG +60","MOTOR");fully_off();assert(hw.steps==1 && hw.stops==1);
    reset_mock();hw.stuck=1;
    EXPECT("JOG +4","MOTOR");fully_off();assert(hw.now>=850&&hw.steps==1&&hw.stops==1);
    reset_mock();hw.stuck=5;
    EXPECT("JOG -4","MOTOR");fully_off();assert(hw.stops==1);
    reset_mock();hw.drop_at=8;
    EXPECT("JOG +60","VOLT");fully_off();assert(hw.stops==1);
    for(int i=1;i<=214;i++){
        reset_mock();hw.abort_at=i;
        assert(!push_bytes("JOG +60\n"));fully_off();assert(hw.stops==1);
        reset_mock();hw.unplug_at=i;
        assert(!push_bytes("JOG -60\n"));fully_off();assert(hw.stops==1);
    }
    for(int i=1;i<=4;i++){
        reset_mock();EXPECT("POSE","OK");hw.abort_at=i;
        assert(!push_bytes("A\n"));fully_off();assert(!hw.starts);
    }
    reset_mock();
    EXPECT("START 2","OK");EXPECT("A","OK");EXPECT("JOG +4","ORDER");
    fully_off();assert(hw.steps==0 && hw.stops==1);
}
static void laser_faults(void){
    /* Passive link checks also work when the battery divider is disconnected. */
    reset_mock();hw.adc=0;
    EXPECT("LSTAT?","E5 READY");
    assert(!hw.commands && !hw.samples && !hw.starts);
    hw.adc=2685;hw.laser_low=1;
    EXPECT("LSTAT?","LASER");
    EXPECT("START 2","LASER");EXPECT("JOG +1","LASER");EXPECT("POSE","LASER");
    assert(!hw.commands && !hw.samples && !hw.starts);fully_off();
    hw.laser_low=0;
    EXPECT("BOARD?","OP3D-E2");EXPECT("LSTAT?","LASER");
    EXPECT("MOTOR?","LASER");EXPECT("START 1","LASER");fully_off();
    /* One low tick in the dead time, on either channel, during OFF or
       during a move is sufficient. Neither USB reconnection nor ! clears it. */
    for(unsigned step=0;step<2;step++){
        for(int when=1;when<=((int)(DARK_MS+SETTLE_MS)+8);when++){
            reset_mock();hw.now=UINT32_MAX-13;
            EXPECT("START 2","OK");
            if(step){EXPECT("A","OK");EXPECT("OFF","OK");}
            hw.laser_after=when;
            const char *resp=push_bytes(step?"B\n":"A\n");
            if(when<=(int)(DARK_MS+SETTLE_MS)){
                assert(!resp);
                if(when<=(int)DARK_MS)assert(hw.starts==(int)step);
            }else{
                assert(resp&&!strcmp(resp,"OK"));HAL_Delay(8);
                assert(fault&&!hw.light);process_fault();
            }
            assert(hw.stops==1 && !hw.steps);fully_off();
            hw.laser_low=0;hw.connected=0;HAL_Delay(1);hw.connected=1;
            assert(!push_bytes("!\n"));
            EXPECT("OFF","LASER");EXPECT("LSTAT?","LASER");
            EXPECT("POSE","LASER");assert(hw.stops==1);fully_off();
        }
    }
    reset_mock();EXPECT("POSE","OK");EXPECT("A","OK");
    hw.laser_after=1;assert(!push_bytes("OFF\n"));
    fully_off();assert(!hw.commands && !hw.stops);
    reset_mock();EXPECT("POSE","OK");EXPECT("A","OK");EXPECT("OFF","OK");
    EXPECT("B","OK");hw.laser_after=1;assert(!push_bytes("OFF\n"));
    fully_off();assert(!hw.commands && !hw.stops);
    reset_mock();hw.laser_after=6;assert(!push_bytes("JOG +60\n"));
    assert(hw.steps==1 && hw.stops==1);fully_off();EXPECT("LSTAT?","LASER");
    reset_mock();EXPECT("LSTAT?","E5 READY");EXPECT("POSE","OK");
    hw.low_before_gpio=1;assert(!push_bytes("A\n"));fully_off();assert(!hw.starts);
    reset_mock();EXPECT("POSE","OK");hw.abort_before_gpio=1;
    assert(!push_bytes("A\n"));fully_off();assert(!hw.starts);
    reset_mock();hw.drop_at=25;
    EXPECT("JOG +1","VOLT");fully_off();assert(hw.steps==1 && hw.stops==1);
    reset_mock();EXPECT("POSE","OK");hw.drop_at=DARK_MS;
    EXPECT("A","VOLT");assert(!hw.starts);fully_off();
    reset_mock();EXPECT("POSE","OK");hw.surge_at=DARK_MS+1;
    EXPECT("A","VOLT");fully_off();
    reset_mock();EXPECT("POSE","OK");EXPECT("LSTAT?","ORDER");fully_off();
}
static void check_record(char mode,char result){
    fully_off();assert(!job.active);
    int calls=hw.commands,samples=hw.samples,starts=hw.starts;
    const char *report=push_bytes("DIAG?\n");
    assert(report && strlen(report)==39 && !strncmp(report,"E6 ",3));
    assert(report[3]==mode && report[4]==result);
    assert((unsigned)atoi(report+6)==job.last_mv);
    assert((unsigned)atoi(report+12)==job.low_mv);
    assert((unsigned)atoi(report+18)==job.pulses);
    assert((unsigned)atoi(report+24)==job.steps);
    assert((unsigned)atoi(report+29)==job.light_ms);
    assert((unsigned)atoi(report+33)==job.motion_ms);
    assert(atoi(report+38)==laser_latched);
    assert(calls==hw.commands && samples==hw.samples && starts==hw.starts);
}
static void diagnostics(void){
    reset_mock();check_record('B','R');
    EXPECT("DIAG?","E6 BR 00000 00000 00000 0000 000 0000 0");
    EXPECT("JOG +1","OK");
    EXPECT("DIAG?","E6 +O 11999 11999 00010 0001 000 0035 0");
    reset_mock();hw.status_after=4;hw.late_state=1;
    EXPECT("JOG +1","MOTOR");check_record('+','M');
    assert(!job.steps && !job.pulses && hw.stops==1 && hw.steps==1);
    reset_mock();hw.status_after=4;hw.late_state=-1;
    EXPECT("JOG +1","MOTOR");check_record('+','N');
    reset_mock();hw.status_after=4;hw.late_state=7;
    EXPECT("JOG -1","MOTOR");check_record('-','M');
    reset_mock();hw.drop_on_status=4;
    EXPECT("JOG -1","VOLT");check_record('-','V');
    assert(job.low_mv==0 && job.steps==0);
    reset_mock();hw.delay_at_status=4;hw.delay_ms=815;
    EXPECT("JOG +1","MOTOR");check_record('+','T');
    reset_mock();hw.ack=0;EXPECT("JOG +1","MOTOR");check_record('+','K');
    reset_mock();hw.status=-1;EXPECT("START 1","MOTOR");check_record('S','N');
    reset_mock();hw.disconnect_on_status=1;
    assert(!push_bytes("JOG +1\n") && !hw.steps);
    hw.connected=1;check_record('+','U');
    reset_mock();hw.laser_on_status=1;
    assert(!push_bytes("JOG +1\n") && !hw.steps);
    check_record('+','P');assert(laser_latched);
    reset_mock();hw.laser_on_status=4;
    assert(!push_bytes("JOG +1\n") && hw.steps==1 && !job.steps);
    check_record('+','P');
    reset_mock();hw.now=UINT32_MAX-22;EXPECT("START 2","OK");
    EXPECT("A","OK");HAL_Delay(13);EXPECT("OFF","OK");
    EXPECT("B","OK");EXPECT("OFF","OK");EXPECT("STEP","OK");
    assert(job.pulses==20 && job.steps==1);
    hw.adc=0;EXPECT("A","VOLT");check_record('S','V');
    assert(job.last_mv==0 && job.low_mv==0 && job.light_ms==17);
    hw.adc=2685;EXPECT("ID?","OP3D-D");EXPECT("STAT?","E1 11999");
    assert(!push_bytes("!\n"));check_record('S','V');
    assert(job.steps==1 && !job.low_mv && !job.last_mv);
    reset_mock();EXPECT("POSE","OK");EXPECT("A","OK");EXPECT("DIAG?","ORDER");
    check_record('P','C');assert(hw.starts==1);
    reset_mock();EXPECT("POSE","OK");EXPECT("A","OK");
    HAL_Delay(LIGHT_MS);process_fault();check_record('P','L');
    assert(job.light_ms==180);
    reset_mock();EXPECT("POSE","OK");EXPECT("A","OK");
    hw.now=exposure_start+1005;trip();process_fault();
    check_record('P','A');assert(job.light_ms==999);
    reset_mock();hw.delay_at_status=4;hw.delay_ms=10500;
    assert(!push_bytes("JOG +1\n"));check_record('+','I');assert(job.motion_ms==9999);
    reset_mock();EXPECT("START 1","OK");assert(!push_bytes("A"));
    HAL_Delay(250);process_fault();check_record('S','F');
    assert(!hw.steps && !hw.starts);
}
static void close_port(void){
    reset_mock();control_lines(0);assert(!fault);
    control_lines(3);EXPECT("POSE","OK");EXPECT("A","OK");
    control_lines(2);assert(fault&&!hw.light);process_fault();
    assert(!push_bytes("POSE\n"));control_lines(1);check_record('P','U');
    reset_mock();control_lines(1);hw.dtr_drop_at=15;
    assert(!push_bytes("JOG +60\n") && hw.stops==1 && hw.steps==1);
    control_lines(3);check_record('+','U');assert(!job.steps);
    reset_mock();receive_bytes((const uint8_t *)"JOG +1\n",7);
    assert(queued);control_lines(0);assert(!queued && fault);process_fault();
    control_lines(1);check_record('B','R');assert(!hw.steps);
    reset_mock();busy=1;control_lines(0);assert(fault);process_fault();
    reset_mock();assert(!push_bytes("JOG +"));control_lines(0);
    assert(fault && !partial);process_fault();
    reset_mock();EXPECT("START 2","OK");control_lines(0);process_fault();
    control_lines(3);check_record('S','U');
}
static void randomized(void){
    /* Every iteration starts with fresh virtual power. Interleave arbitrary
       byte streams, line endings, voltage changes, stops and timer rollovers. */
    unsigned x=1234567;
    for(unsigned i=0;i<100000;i++){
        reset_mock();
        x=x*1664525u+1013904223u;
        hw.now=x;
        uint8_t buf[64];unsigned n=1+(x%64);
        for(unsigned j=0;j<n;j++){x=x*1664525u+1013904223u;buf[j]=(uint8_t)(x>>24);}
        receive_bytes(buf,n);
        HAL_Delay(1);process_fault();
        assert(cursor<sizeof(input));
        assert(hw.commands==0 && hw.starts==0 && !hw.light);
        if(queued)assert(memchr(command,0,sizeof(command)));
        assert(!push_bytes("!\n"));
        fully_off();
    }
}
int main(void){
    test_transport();timing();boundary_cases();fault_paths();laser_faults();diagnostics();close_port();randomized();
    for(unsigned j=0;j<40;j++){roundtrip(1);roundtrip(2);roundtrip(4);}
    puts("E6 production C dispatcher: 10000 loopbacks, 100000 stream fragments, 120 turns / 100800 steps OK");
    puts("DIAG? passive read, confirmed counts, DTR close, delayed stall and late voltage drop OK");
    puts("PB14 sticky fault, optical guard windows and final supply check OK");
    puts("Abort, disconnect, wrap, light timeout, supply, stall, status and order checks OK");
    return 0;
}
