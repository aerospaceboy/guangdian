# E5 离线验收记录

2026-12-27。设备为 Windows x64、RTX 4060 Laptop GPU，视觉与测试使用本机 yolov8 环境。控制器 C 代码使用 GCC 模拟外设，目标 HEX 使用 ARM GCC 编译。所有数字结果均未接入实机相机、串口、电机、激光或烧录器。

## E4 与 E5 的同机比较

使用封存的 E4 源码和相同的三件 NPZ 记录，分别运行 E4 CPU、E5 CPU、E4 CUDA 和 E5 CUDA。四轮轮换顺序，每种配置均在新进程中实测。每件 720 个工位，双路观测。计入读取、文件完整性、反旋、融合、质量检查、三法体积和内存预览。图像获取、机械运动、CUDA 首次初始化和文件导出不在该计时内。[逐轮数据及阶段耗时](timings.json)

| 三件合计中位耗时 | E4 | E5 | 降幅 |
|---|---:|---:|---:|
| 仅 CPU | 5.515 s | 2.806 s | 49.1% |
| CUDA 与 CPU | 2.846 s | 2.052 s | 27.9% |

- CPU 使用有界空间索引查找跨通道近邻、8 个最近点和表面高度。筛选后仍按三维或二维实际距离判断。过密、坐标越界、等距高度歧义或搜索范围不足时使用原查询路径。网格法在独立采样间距上逐面累加有向四面体，保留通孔内壁和斜角接触处的分离顶点。
- [CPU 与 CUDA 对照](parity.json) 包含三件整圈样例和三组人工去掉双侧观测的测试。六组的完整有序点云、整张高度图、缺测掩码、三法体积和复核数据相同。
- [与 E4 留档的逐组比较](vs_e4.json) 中，点云、格点、缺测掩码、复核统计、主值和分层积分一致。网格法因求和顺序改变，体积差的绝对值最大为 5.55 × 10⁻⁸ mm³ 以内。[禁用全部加速的 SciPy 复验](scipy_reference.json) 也覆盖三件旧样例。

## 可信度和失败案例

[模拟图像整圈验证](matrix.json) 运行 17 轮，覆盖 39,960 帧与 244,800 个指令脉冲。使用生产控制器状态机与模拟时钟、ADC、串口、GPIO，光学参数按 V3.5 生成。覆盖正反转、0.25° / 0.5° / 1°、BMP、PNG、CSV、NPZ、遮挡、错位、饱和、噪声和 X02 / X03。逐轮比对首次计算与复算。预期报警的场景必须报警才通过。

| 0.5° 模拟工件 | 高度场绝对误差 | 分层绝对误差 | 网格绝对误差 |
|---|---:|---:|---:|
| 圆柱 | 0.0139% | 0.0189% | 0.0178% |
| 方体 | 0.0347% | 0.0818% | 0.0671% |
| 圆锥 | 0.0117% | 0.0111% | 0.0113% |
| 偏心盲孔与方槽 | 0.0381% | 0.0566% | 0.0328% |
| 偏心通孔 | 0.0099% | 0.0049% | 0.0166% |
| 连续起伏曲面 | 0.0736% | 0.0555% | 0.0640% |

- 另用[独立成像模型](independent.json)测试 5 类工件、3 个角度和不同随机背景，15 组中的三法最大绝对误差为 0.3335%。[几何测试](geometry.json)与[标定高度传递](depth.json)分别记录。后者的模拟 Z 均方根误差为 0.00911 mm。
- [局部缺测实验](secondary.json)删除两侧观测，缺失比例仅 0.039%，三法极差约 0.026%。新版仍定位到约 9.96 mm² 的缺测区，中心为 (12.00, 6.03) mm，保留未知值并提示复核。只去掉一侧观测时该处有另一侧支持，没有产生误报。[定位图](interior_gap.png)中的青框指向缺测区。
- [图像级重复光条](image_echo.json)分别注入高、低两种单侧伪影，移除 13,719 和 12,838 个有充分独立证据的重复点，三法最大误差低于 0.03%。前后半圈都出现附加光条时，保留 29,204 个疑点并提示复核，主值偏差仍约 0.74%。
- 双侧大范围共同遮挡时，主值可偏低 3.13%。X03 存在局部倒扣，主值偏低约 0.88%。不能用三法一致代替遮挡判断、独立真值或真实转角测量。未通过复核的结果不应作为有效测量值。

## 硬件边界与交付检查

- [历史影像复测](saved_frames.json)使用 21 张真实标定图和 5 组真实单光条照片。重投影 RMS 为 0.103114 px，内参矩阵与现用文件一致。2,000 µs 有 1,003 个点，单路和双路提取最大坐标差为 0 px。实拍照片尚不包含完整双光实物扫描。
- [控制器测试](firmware_coverage.json)覆盖 10,000 次分片回环、100,000 组随机字节流及 120 圈共 100,800 次模拟步进。注入 PB14 低电平、USB 断线、超时、堵转与电压异常。controller.h 和 sequence.h 在主机替身环境下的行覆盖率、分支两向覆盖率均为 100%。未覆盖目标 MCU 外设时序。[E5 HEX](firmware_image.json) 长 18,776 字节，USB 序列号索引为 0，独立源码重编译结果一致。
- [离线回归](regression.json)包含本地 412 项及解压源码的 390 项，两套均为零失败、零跳过。前者包含旧控制软件及 CAD、PCB 静态文件检查，源码包不含这些工程。两套均明确排除真实相机 SDK 探测及 SolidWorks COM。
- [打包复验](portable.json)将 Windows 压缩包解压到独立中文路径，只保留系统 PATH。自动加速、强制 CPU、快速验收、虚拟标定及单件、三件完整流程均通过。[三件演练](contest.json)内计时 112.30 s，包含虚拟设备采集与处理，不代表实机用时。虚拟桌面使用兼容 E2 模拟器，E5 控制器 C 代码另在上述 17 组图像测试中验证。
- 当前真实蓝板仍按 E2 无序列号固件记录。F 板、E5 固件、PB14、电压采样、转台、出光和消光时间都待上机验证。不得以模拟标定替代实机校准。

## 复验命令

在原工程运行。比较脚本使用封存的 E4 源码和回放，首次写入的输出目录须为空或不存在。设备离线时可独立运行软件测试。

```powershell
$py = 'D:\anaconda\anaco\envs\yolov8\python.exe'
& $py -B scripts/build_optics.py
& $py -B scripts/build_cuda.py
& $py -B firmware/bluepill/check_host.py --coverage
& $py -B firmware/bluepill/build.py
& $py -B scripts/verify_offline.py --legacy --evidence build/check_e5/test
& $py -B scripts/verify_e3_matrix.py --include-bmp --out build/check_e5/matrix
& $py -B scripts/verify_e4_backends.py --out build/check_e5/parity.json
& $py -B scripts/verify_e5_quality.py --images --out build/check_e5/quality
& $py -B scripts/benchmark_e5.py --cycles 4 --out build/check_e5/timing
& $py -B scripts/verify_portable.py --full --require-cuda --output build/check_e5/app
& $py -B scripts/verify_e4_source.py --version E5 --out build/check_e5/source
```
