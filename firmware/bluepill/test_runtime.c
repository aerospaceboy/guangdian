/* Test the exact E2 dispatcher, parser, timeout and alarm handling with simulated I/O. */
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
    HAL_Delay(179);assert(hw.light==1 && !fault);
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
    test_transport();timing();boundary_cases();fault_paths();randomized();
    for(unsigned j=0;j<40;j++){roundtrip(1);roundtrip(2);roundtrip(4);}
    puts("E2 production C dispatcher: 10000 loopbacks, 100000 stream fragments, 120 turns / 100800 steps OK");
    puts("Abort, disconnect, wrap, light timeout, supply, stall, status and order checks OK");
    return 0;
}
