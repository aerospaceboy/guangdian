# E2 · STM32F103 最小系统板

与已制 E 版控制板配套，兼容旧电脑端的 OP3D-D 身份检查。上电默认两路光关闭，不发运动、使能、回零指令。引脚沿用 PA2 发、PA3 收、PA4 电压、PB12 与 PB13 差分选光、PA11 与 PA12 USB。外部晶振 8 MHz，按 64 KiB Flash、20 KiB RAM 构建。代码不操作任何烧录器。接线和防护条件见 [上机指南](../../docs/E2_QUICKSTART.md)。

## 本机蓝板的 USB 兼容固件

这块蓝板已烧录 [Opto3D_E2_USB_NoSerial.hex](Opto3D_E2_USB_NoSerial.hex)。2026-12-27 实测，原程序读到的芯片 UID 全零，USB 设备描述符引用了内容为空的序列号。兼容版仅将 `iSerialNumber` 从 3 改为 0，取消这个可选字符串。保留 USB CDC、引脚分配和 E2 协议。不要给这块板刷回旧安装包中的 `Opto3D_E2.hex`。

Windows 已自动加载 `usbser`，首次识别为 `Opto3D E2 Scan`（COM4）。换插口后端口号可能变化。打开 E3，在“联调”刷新串口并点“裸板通信”。实板已通过身份和回环检查，电机、激光和供电采样仍需独立验证。详见 [E3 上机指南](../../docs/E3_QUICKSTART.md)。

要重现兼容固件，在本目录执行 `python -B build.py --usb-no-serial`。脚本会与本目录标准版比较，只有 USB 描述符这一个字节发生变化才输出单独的兼容文件。用 `python -B verify_image.py Opto3D_E2_USB_NoSerial.hex` 离线核验。两个命令均不烧录。

## 主机协议

ASCII 命令以换行结束。每条命令等待一次应答，不能流水发送。异常、超时或断线时停止当前任务，不重发相对位移。

| 命令 | 响应与行为 |
|---|---|
| BOARD? | 待机时返回 OP3D-E2，不采 PA4，不向驱动发命令 |
| ECHO 0123ABCD | 仅接受 8 位大写十六进制随机字，回传原字，禁止运动和开光 |
| JOG ±1 / ±2 / ±4 / ±20 / ±60 | 仅待机可用，符号必填，单位 0.25°。对应 10、20、40、200、600 个脉冲。检查驱动就绪后单次相对移动，异常不自动重发 |
| ID? | 供电采样在软件阈值内返回 OP3D-D，否则返回 VOLT |
| STAT? | 为旧版上位机保留 E1 加空格和五位电机端毫伏估值。通过 BOARD? 识别 E2，旧 D 固件对 STAT? 返回 ORDER |
| MOTOR? | 空闲时只向 X42S 查询 0x3A 状态，返回 READY、DISABLED、BUSY、FAULT 或 NO_REPLY |
| POSE | 仅拍摄一组，不允许步进。按 A、OFF、B、OFF 执行后自动回待机 |
| START 1 / 2 / 4 | 分别对应 0.25°、0.5°、1°，查询驱动使能和到位后返回 OK |
| A / OFF / B / OFF | 在同一角度按顺序切换，每次返回 OK。取暗场必须在 A 之前 |
| STEP | 关光移动，确认到位后返回 OK。仅一整圈的最后一步返回 DONE |
| ! | 中断，不返回应答。立即请求关光，若处于运动会话还将尝试发送停机帧 |

软件连续开光上限 180 ms，会话命令空闲上限 3 s，标称 3.30 V 参考下电压接受区间 10.8–13.0 V。以上是程序设置，须通过假负载与仪器验证。没有独立的门开关输入或实际转台角度回读。

## 编译与测试

使用本机 STM32Cube_FW_F1_V1.8.7 与 arm-none-eabi-gcc，其他机器可通过 STM32CUBE_F1 指定 SDK 根目录。在该目录下运行 Python 3.10 或以上版本的 build.py，脚本只读厂商库，在临时目录构建并检查中断向量和镜像容量，通过 verify_image.py 从 Intel HEX 反向验证校验和、地址、向量、USB 和命令标记，并与 ELF 导出的二进制逐字节校核，最后替换 Opto3D_E2.hex。原版 Opto3D_E1.hex 单独保留。保留 notices 目录中的厂商许可。

上位机与控制板使用 USB CDC，控制板通过 USART2 和张大头通信。默认每电机转 3200 脉冲，减速比 72∶16，每转台度 40 脉冲。相对移动设定 60 rpm 和加速度参数 120。发出指令后确认接收应答，按速度上限等待理论最短时间，再要求两次连续到位并留 15 ms 稳定时间。等待循环为 850 ms，单帧 UART 等待另有限制。驱动状态、供电异常或超时均中止。常规采集没有实际台面角度回传。独立测角需在上位机“联调”中用相机和标靶完成。

在本目录运行以下命令，全程无设备访问。

```powershell
$py='D:\anaconda\anaco\envs\yolov8\python.exe'
& $py -B check_host.py --coverage
& $py -B build.py
& $py -B verify_image.py
```

check_host.py 使用本机 GCC 和可选 gcov。test_sequence.c 检查纯状态转换，test_runtime.c 检查实际命令分派、时钟、异常和随机输入，test_protocol.c 通过标准输入输出与电脑端做联测。三者和 mock_io.h 禁止链接进目标固件。生产代码中的 controller.h 和 sequence.h 在主机使用替身外设执行。兼容版已在本机蓝板上验证 USB CDC，ADC 和电机串口未做带载实测。程序没有自动烧录、连接调试器、自动回零、连续转动或单独长亮激光的入口。
