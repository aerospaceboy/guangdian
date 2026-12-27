/* Native test of the same state machine compiled into main.c. No serial I/O. */
#include <assert.h>
#include <stdio.h>
#include "sequence.h"

static void run(unsigned quarter_steps, const char *cmd) {
    Cycle s={0};
    const unsigned supply=12000;
    assert(advance(&s,"ID?",supply)==IDENT && s.phase==IDLE);
    assert(advance(&s,cmd,supply)==BEGIN && s.phase==WAIT_A);
    unsigned n=1440/quarter_steps;
    unsigned total=0;
    for (unsigned i=0;i<n;i++){
        assert(s.remaining==n-i && s.pulses==10*quarter_steps);
        assert(advance(&s,"A",supply)==A_ON);
        assert(advance(&s,"OFF",supply)==DARK);
        assert(advance(&s,"B",supply)==B_ON);
        assert(advance(&s,"OFF",supply)==DARK);
        assert(advance(&s,"STEP",supply)==(i==n-1?LAST:STEP));
        total+=s.pulses;
    }
    assert(s.phase==IDLE && s.remaining==0 && total==14400);
    printf("%u angles, %u pulses, no duplicate endpoint\n",n,total);
}
int main(void) {
    run(4,"START 4");run(2,"START 2");run(1,"START 1");
    Cycle s={0};
    for (int i=IDLE;i<=WAIT_MOVE;i++){
        s.phase=(Phase)i;
        assert(advance(&s,"!",0)==STOP && s.phase==IDLE);
        s.phase=(Phase)i;
        assert(advance(&s,"A",10799)==REJECT && s.phase==IDLE);
        s.phase=(Phase)i;
        assert(advance(&s,"STEP",13001)==REJECT && s.phase==IDLE);
        s.phase=(Phase)i;
        if(i!=IDLE)assert(advance(&s,"JOG +60",12000)==REJECT && s.phase==IDLE);
    }
    assert(advance(&s,"BOARD?",0)==LINK_ID && s.phase==IDLE);
    assert(advance(&s,"ECHO 0AF41B67",18000)==ECHO && s.phase==IDLE);
    const char *invalid[]={"ECHO ","ECHO 1234567G","ECHO 000000000","ECHO 1234567",
       "JOG","JOG 1","JOG +0","JOG +-4","JOG +61","JOG +04","JOG -1 ","JOG +1440","JOG +4294967296"};
    for(unsigned i=0;i<sizeof(invalid)/sizeof(invalid[0]);i++){
        assert(advance(&s,invalid[i],12000)==REJECT && s.phase==IDLE);
    }
    const char *jogs[]={"JOG +1","JOG +2","JOG +4","JOG +20","JOG +60"};
    const unsigned steps[]={10,20,40,200,600};
    for(int i=0;i<5;i++){
        char cmd[12];strcpy(cmd,jogs[i]);
        for(int sign=1;sign>=0;sign--){
            if(!sign)cmd[4]='-';
            assert(advance(&s,cmd,0)==REJECT);
            assert(advance(&s,cmd,10799)==REJECT);
            assert(advance(&s,cmd,13001)==REJECT);
            assert(advance(&s,cmd,12000)==JOG && s.phase==IDLE);
            assert(s.direction==sign && s.pulses==steps[i] && !s.remaining);
            uint8_t frame[13];motion_frame(frame,s.pulses,s.direction);
            assert(frame[2]==sign && frame[6]==0 && frame[7]==0);
            assert(256u*frame[8]+frame[9]==steps[i] && frame[12]==0x6b);
            assert(advance(&s,"STEP",12000)==REJECT);
        }
    }
    assert(advance(&s,"JOG -60",12000)==JOG);
    assert(advance(&s,"START 4",12000)==BEGIN && s.direction==1);
    assert(advance(&s,"BOARD?",12000)==REJECT);
    puts("Passive USB, 10 signed jog frames, voltage and scan exclusion passed.");
    char info[9];
    assert(advance(&s,"STAT?",12000)==STATUS && s.phase==IDLE);
    assert(advance(&s,"MOTOR?",12000)==PROBE_DRIVE && s.phase==IDLE);
    assert(advance(&s,"MOTOR?",10000)==REJECT);
    assert(advance(&s,"POSE",12000)==POSE_START);
    assert(advance(&s,"MOTOR?",12000)==REJECT && s.phase==IDLE);
    status_text(info,12108);
    assert(strcmp(info,"E1 12108")==0);
    assert(advance(&s,"POSE",10000)==REJECT);
    for(int rep=0;rep<2;++rep){
        assert(advance(&s,"POSE",12000)==POSE_START && !s.pulses && !s.remaining);
        assert(advance(&s,"A",12000)==A_ON);
        assert(advance(&s,"OFF",12000)==DARK);
        assert(advance(&s,"B",12000)==B_ON);
        assert(advance(&s,"OFF",12000)==POSE_END && s.phase==IDLE);
        assert(advance(&s,"STEP",12000)==REJECT);
    }
    assert(advance(&s,"POSE",12000)==POSE_START);
    assert(advance(&s,"STEP",12000)==REJECT && s.phase==IDLE);
    assert(advance(&s,"START 4",12000)==BEGIN);
    assert(advance(&s,"POSE",12000)==REJECT);
    assert(advance(&s,"POSE",12000)==POSE_START);
    assert(advance(&s,"A",12000)==A_ON);
    assert(advance(&s,"STAT?",12000)==REJECT);
    puts("Stationary pair, invalid movement and status tests passed.");
    assert(advance(&s,"STEP",12000)==REJECT);
    assert(advance(&s,"START 0",12000)==REJECT);
    assert(advance(&s,"START 4",10800)==BEGIN);
    assert(advance(&s,"OFF",12000)==REJECT && s.phase==IDLE);
    assert(advance(&s,"START 1",13000)==BEGIN);
    assert(advance(&s,"A",12000)==A_ON);
    assert(advance(&s,"B",12000)==REJECT && s.phase==IDLE);
    uint8_t frame[13];
    const uint8_t ref[]={1,0xfd,1,0,60,120,0,0,0,40,0,0,0x6b};
    position_frame(frame,40); assert(!memcmp(frame,ref,sizeof frame));
    uint8_t status[]={1,0x3a,3,0x6b};
    assert(ready(reply_value(0x3a,status)));
    assert(!ready(1)&&!ready(7)&&!ready(11)&&!ready(-1));
    assert(reply_value(0xfd,status)<0);
    status[3]=0;assert(reply_value(0x3a,status)<0);
    assert(vm_mv(0)==0 && vm_mv(4095)==18300 && vm_mv(2685)==11999);
    assert(elapsed(0,0u-LIGHT_MS,LIGHT_MS)&&!elapsed(0,1u-LIGHT_MS,LIGHT_MS));
    assert(elapsed(7000,4000,IDLE_MS)&&!elapsed(7000,4001,IDLE_MS));
    puts("Order, stop, voltage, frames, status and timer checks passed.");
    return 0;
}
