"""Compile and exercise the exact telemetry formatter without a device or battery."""

import subprocess, tempfile, shutil
from pathlib import Path

D = Path(__file__).resolve().parent


def main():
    with tempfile.TemporaryDirectory(prefix="op3c_host_") as tmp:
        p = Path(tmp)
        shutil.copy(D / "measure.h", p)
        (p / "test.c").write_text(
            r"""
    #include "measure.h"
    #include <assert.h>
    #include <stdio.h>
    int main(void){
        char expected[80];
        uint8_t actual[80];
        for(unsigned n=0;n<4096;n++){
            unsigned mv=(unsigned)(n*3300.0/4095*122/22+0.5);
            assert(mv==vm_mv(n));
            for(unsigned state=0;state<8;state++){
                int a=state&1,h=(state>>1)&1,e=state>>2;
                unsigned want=snprintf(expected,sizeof expected,"OP3C ARM=%d HALL=%d EXP=%d ADC=%04u VM_mV=%05u\r\n",a,h,e,n,mv);
                assert(snapshot(actual,n,a,h,e)==want);
                assert(!strcmp(expected,(char *)actual));
            }
        }
        puts("32768 read-only status tests passed");
    }
    """,
            encoding="ascii",
        )
        subprocess.run(
            ["gcc", "-std=c11", "-Wall", "-Werror", "test.c", "-o", "telemetry.exe"], cwd=p, check=True
        )
        subprocess.run([str(p / "telemetry.exe")], check=True)


if __name__ == "__main__":
    main()
