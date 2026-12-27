# E6 软件与控制器离线验收

2026-12-27，在 Windows x64、Python 3.10.19（yolov8）和 NVIDIA GeForce RTX 4060 Laptop GPU 上完成。基线为本地提交 `5a5e1ee`。未连接或控制相机、串口、下载器、电机或激光。实物记录仅限此前保存的标定图和单光条图。以下体积来自合成图像或合成截面，不能作为整机精度承诺。

## 复算速度与数值一致性

用封存的 E5 源码和 E5 的同三份 720 工位 NPZ，轮换顺序运行八轮。每个版本及计算方式都在新进程中运行。计时从打开清单到生成内存预览，包含文件校验、坐标变换、回波与离群点处理、三法积分。未计入相机取帧、运动、CUDA 首次初始化和文件导出。[原始计时及阶段汇总](timings.json)

| 三件合计中位耗时 | E5 | E6 | 耗时降幅 |
|---|---:|---:|---:|
| 仅 CPU | 2.910 s | 1.880 s | 35.4% |
| CUDA 与 CPU | 2.179 s | 1.524 s | 30.0% |

- 规则网格和环形分层只传递坐标轴或采样参数，由本地库或 GPU 生成查询点。分层和封闭网格按最高有效搜索半径保守裁去无法贡献正体积的外圈。主高度图仍检查全域的零高度和未知格。CPU 侧并行判断跨通道配对，八近邻按距离下界裁去无关行。只有能证明最小半径已覆盖筛选门限时才跳过中位数计算。
- 三件八轮的三法读数相对 E5 最大差为 0 mm³。[六组有序点云与全图对照](parity.json)还包括 0.25°、0.5°、1° 人工缺测测试。CPU 与 CUDA 的有序双精度 XYZ、高度图、缺测掩码、三法体积和复核数据逐组一致，[与 E5 留档也一致](vs_e5.json)。禁用本地库及 CUDA 后的 [SciPy 与显式网格结果](scipy_reference.json)中，前两法仍相同，网格法最大差 5.55 × 10⁻⁸ mm³ 以内。
- [21 张历史实拍标定图](saved_frames.json)全部有效，焦距 4.196 mm，重投影 RMS 0.103114 px，内参矩阵相同。五组曝光分别提取 142、1,003、1,024、998、1,514 点。2,000 μs 照片单路与双路坐标最大差 0 px，E6 CPU 各轮取样合计中位耗时 2.993 ms。各轮预热两次，再测 11 次。GPU 改进集中在三维处理。

## 从图像到体积

[17 组完整流程](matrix.json)共 39,960 帧、244,800 个模拟指令脉冲。使用生产控制器 C 代码，时钟、采样、驱动和 GPIO 用软件替身。每项都检查顺序、完成记录和复算一致性，覆盖正反转、三种步距、四种格式、强光、噪声、错位、遮挡和两个实物同尺寸校验件。告警样例的通过条件是成功发现相应异常。

| 0.5° 模拟工件 | 高度场绝对误差 | 分层绝对误差 | 网格绝对误差 |
|---|---:|---:|---:|
| 圆柱 | 0.0139% | 0.0189% | 0.0178% |
| 方体 | 0.0347% | 0.0818% | 0.0671% |
| 圆锥 | 0.0117% | 0.0111% | 0.0113% |
| 偏心盲孔与方槽 | 0.0381% | 0.0566% | 0.0328% |
| 偏心通孔 | 0.0099% | 0.0049% | 0.0166% |
| 连续起伏曲面 | 0.0736% | 0.0555% | 0.0640% |

另以[独立成像模型](independent.json)逐次生成双线性投影、不同背景和光学模糊。五种新工件测试四个方位的 0.5° 及同一方位的 0.25° 扫描，共 25 组。高度场最大绝对误差 0.3237% 以内，三法最大为 0.4281%（0.25° 椭圆自由曲面的分层法）。对应 0.5° 同一模型的分层误差为 0.3058%。采样加密没有保证误差下降。另见[六件几何测试](geometry.json)和[高度传递模拟](depth.json)。

## 回波、缺测与截面

- [图像级重复光条](image_echo.json)在提取前人为增加第二光条。前半圈单侧的高、低两种重复层分别筛去 13,719 和 12,838 个有充分证据的点。若两半圈都出现，则保留 29,204 个待确认点并报警。主值 329.147 cm³，较模拟真值偏高 0.7411%。假设排除这些点，三法重新计算，高度场对照为 326.814 cm³，差 −2.333 cm³，改变 3,245 个共同可见格，覆盖 129.8 mm²。对照值偏高 0.0269%，仅代表本例。程序不会据此替换主值或启用补偿。[对照截图](echo_comparison.png)
- [三维截面扰动](secondary.json)另测单路缺失、双路缺失和半圈漂移。在平坦表面内部移除两路观测时，约 9.96 mm² 的连续缺测会被定位，原格点留空。大范围共同遮挡时三法可同时低估约 3.13%，X03 倒扣件主值偏低约 0.88%。三法一致不足以确认可见性和标定。
- [浏览器复验](browser.json)在离线 Chrome 中完成四页、三种窗口宽度、选点、放大、基准高差、对照切换和 CSV 导出。无页面错误和外部请求。单元测试逐格还原二进制高度与观测状态。模拟方槽和盲孔的周边至底部中位差分别约为 4.9993、4.9989 mm。曲面、开口、遮挡或局部起伏过大时可能无法自动估深。原始体积计算独立于定位结果。

[查看截面工具截图](sections.png) · [查看联调截图](diagnostics.png) · [桌面按钮检查](desktop.json)

## X02 摆位实验

[同尺寸校验件的步距复核](supplement.json)中，居中 0.5° 与 0.25° 分别缺测 181、168 格。两次都有三处凹区缺少完整的周边或底部观测，仅一处可以估深。补充记录还包括迁移到子目录后的 CSV 复算。

[摆位模拟](placements.json)保持光学布局、转轴和图像处理不变，仅移动合成的试块。先对 317 个平移位置按连续转动下的孔口通视情况筛选，选取居中及四个偏移位置，在同一正转方向各做 720 个工位的成像、C 控制器及复算测试。粗筛估计用 0.2 mm 间隔，候选复核用 0.1 mm 间隔，孔口通视面积不能直接等同于带采样半径的图像缺测面积。

- 首次居中，主值偏高 0.0711%。平移 (12, −14) mm 时，首次缺测的 181 格都观察到了 115 ± 0.2 mm 范围内的槽底附近高度，但另有 80 格在第二次缺测，单次体积偏差为 +0.1727%。此处高度范围仅用于事后核实模拟结果。
- 使用已知的整数格点平移逐格比对，边界不环绕，不做插值，不合并体积。图中坐标只属于模拟工件。实物摆位还受装夹、负载、轴线及姿态配准误差影响，不能据此认定偏心转动安全或直接套用偏移量。

![X02 两次观察的互补范围](X02_摆位复核.png)

## 程序与固件

[本机离线回归及源码包复验](regression.json)分别通过 523 项和 501 项，均无失败、无跳过。实机 SDK 探测和 SolidWorks COM 两项明确排除。源码压缩包不包含旧版控制工程、完整 CAD 或 PCB 制造资料，因而少 22 项检查。独立中文目录重建的 CPU 库、PTX 和 E6 HEX 与发布文件一致。

[控制器检查](firmware_coverage.json)在 GCC 替身环境完成 10,000 次分片回环、100,000 组随机字节流和 120 圈共 100,800 次步进。controller.h 和 sequence.h 的行覆盖率与分支双向覆盖率均为 100%。模拟故障包含串口关闭通知、USB 断开、迟到的堵转、丢应答、计时器回绕、电压异常和 PB14 锁存。结果不覆盖实际外设、驱动响应、激光功率、消光或机械位置。[E6 镜像检查](firmware_image.json)确认镜像 19,728 字节，USB 序列号索引为 0。实板仍按此前的 E2 无序列号镜像记录。

[Windows 包复验](portable.json)在独立中文路径、仅保留系统 PATH 的环境中逐个运行自动加速、强制 CPU、离线、虚拟整机和三件流程。[三件演练](contest.json)内计时 67.95 s，首次计算和复算一致。含虚拟标定、测量和复算的进程耗时 109.79 s。虚拟桌面中的控制器时长是模拟值，不含真实运动或人工换件，不代表实机用时。三件实物的体积误差、相机时序、控制板和带载转台须另行验证。

## 复验入口

在原工程运行。命令使用新的输出路径。独立源码包可运行软件回归，跨版比较需要本地保留的 E5 源码、样例和历史照片。NVRTC、GCC、ARM GCC、CubeF1 及 PyInstaller 是相应构建步骤的依赖。

```powershell
$py = 'D:\anaconda\anaco\envs\yolov8\python.exe'
& $py -B scripts/build_optics.py
& $py -B scripts/build_cuda.py
& $py -B firmware/bluepill/check_host.py --coverage
& $py -B firmware/bluepill/build.py
& $py -B scripts/verify_offline.py --legacy --evidence build/recheck_e6/tests
& $py -B scripts/verify_saved_frames.py --output build/recheck_e6/camera.json
& $py -B scripts/benchmark_e6.py --cycles 8 --out build/recheck_e6/times
& $py -B scripts/verify_e4_backends.py --samples dist/E5/三件回放 --out build/recheck_e6/parity.json
& $py -B scripts/verify_e3_matrix.py --include-bmp --out build/recheck_e6/matrix
& $py -B scripts/verify_e5_quality.py --images --samples dist/E5/三件回放 --out build/recheck_e6/quality
& $py -B scripts/verify_x02_placement.py --out build/recheck_e6/placement
& $py -B scripts/verify_generalization.py --phase 93.375 --seed 271828 --workers 3 --step 0.25 --out build/recheck_e6/independent
& $py -B scripts/verify_portable.py --full --require-cuda --output build/recheck_e6/portable
& $py -B scripts/verify_e4_source.py --version E6 --out build/recheck_e6/source
```

其他成像组的角度、随机种子和步距见 independent.json。浏览器自动检查需要 Node.js、Playwright 和 Chromium，普通打开截面页无需这些开发工具。运行 `node scripts/verify_sections.cjs dist/E6/截面演示 build/recheck_e6/browser "浏览器可执行文件路径"` 可检查导出页面。
