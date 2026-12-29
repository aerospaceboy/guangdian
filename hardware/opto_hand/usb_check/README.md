# Rev C 只读 USB 验板程序

只供采用 8 MHz 外部晶振、STM32F103C8T6 或 CBT6 的 Blue Pill 样机使用，按 64 KiB Flash、20 KiB SRAM 链接。从 0x08000000 开始，无引导程序偏移。若原板有 bootloader 或旧程序，烧录会覆盖相应区域，先备份。未在机器上烧录，未实测 USB 枚举、ADC 和激光安全。

## 使用

1. 断开电池、电机、激光和相机。按手册第 4 页检查 H1/H2，BOOT0 置 0。仅在明确要覆盖目标板时，通过 SWD 烧录 [Opto3D_C_USB_check.hex](Opto3D_C_USB_check.hex)。不从调试器向已供电的小板送电。
2. 用可传数据的线接小板 USB。等待 CDC 虚拟串口枚举，打开串口并发送单个 ASCII 问号 `?`。可使用 115200、8N1，USB 虚拟端口不依赖串口速率。每次收到响应后再发下一次，固件允许合并连续请求。
3. 以假负载和限流电源检查。典型回复格式为 `OP3C ARM=0 HALL=1 EXP=1 ADC=0000 VM_mV=00000`。这是格式示例，未采集实机数据。ARM=1 仅表示 PB1 为低，HALL 和 EXP 分别是 PA0、PA1 的逻辑电平。ADC 是 PA4 的 16 次平均，VM_mV 为电机电压毫伏估算，默认 VDDA 3300 mV。K2 断开时不代表电池电压。
4. 若不枚举，核查 USB 数据线、8 MHz 晶振和 PA12 上拉。部分 Blue Pill 的 D+ 上拉阻值或上拉电源不合规，应与实际小板电路对照。固件复位时短暂拉低 D+，随后释放。USB VID/PID 沿用本机 STM32CubeF1 示例配置，仅供个人台架验证。

程序只把 PB12、PB13 和 PA8 驱动至低，PA2 驱动至空闲高电平，不启用 USART2，不转发命令，不产生运动或出光指令。硬件线圈允许仍受 3.3 V 和 J3 开关控制，按下实体复位可能给外设供电。请勿接真实激光与电机做这项试验。正常扫描另需 USB 通信协议、驱动控制、看门狗和采集时序固件。

## 构建与复查

用 Python 3.11+ 执行 `python build.py`，需要 GNU Arm Embedded 工具链和 STM32Cube_FW_F1_V1.8.7。默认使用用户目录下的 STM32Cube/Repository，可通过 STM32CUBE_F1 指定版本目录。构建仅在临时目录适配 ST 示例的 USB 底层和描述符配置。只输出 HEX，不启动下载器。执行 `python test_status.py` 可用主机 GCC 复查 4096 个 ADC 输入与 8 组数字状态组合。

本机编译采用 Arm GNU Toolchain 14.2.Rel1、STM32CubeF1 V1.8.7 的 HAL、CMSIS、USB Device 与 STM3210E_EVAL CDC 示例。相关许可证见 [notices](notices/)，本机 SDK 保持原样。
