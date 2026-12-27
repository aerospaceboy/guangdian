/* Desktop-only transport. Diagnostics and fault injection are not linked to the MCU. */
#include "mock_io.h"
int main(void){
    reset_mock();
    char line[92];
    while(fgets(line,sizeof(line),stdin)){
        if(!strcmp(line,"PULSES\n"))printf("%lld\n",hw.signed_pulses);
        else if(!strcmp(line,"IO_STATE\n"))printf("%d %d %d %d\n",hw.light,hw.starts,hw.steps,hw.stops);
        else if(!strcmp(line,"MOCK_TRIP\n")){
            hw.laser_low=1;HAL_Delay(1);process_fault();hw.laser_low=0;
            puts("INJECTED");
        }
        else {
            const char *reply=push_bytes(line);
            if(reply)puts(reply);
        }
        fflush(stdout);
    }
    return 0;
}
