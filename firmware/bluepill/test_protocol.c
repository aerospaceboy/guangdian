/* Desktop-only CDC transport over stdio, with the production parser and handler.
   PULSES and IO_STATE are test queries only; not part of any target firmware. */
#include "mock_io.h"
int main(void){
    reset_mock();
    char line[92];
    while(fgets(line,sizeof(line),stdin)){
        if(!strcmp(line,"PULSES\n"))printf("%lld\n",hw.signed_pulses);
        else if(!strcmp(line,"IO_STATE\n"))printf("%d %d %d %d\n",hw.light,hw.starts,hw.steps,hw.stops);
        else {
            const char *reply=push_bytes(line);
            if(reply)puts(reply);
        }
        fflush(stdout);
    }
    return 0;
}
