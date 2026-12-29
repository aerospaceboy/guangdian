# Opto3D V3.5 控制板 · Rev B

使用嘉立创 EDA 专业版 4.1.128 绘制。使用插接式 Blue Pill（STM32F103C8T6 或 STM32F103CBT6），12 V 单路输入。此版用于样板试制与审查，尚未制板、上电、验证实物线束或烧录固件。

## 打开工程

- 打开 [Opto3D_BluePill_B.eprj3](Opto3D_BluePill_B/Opto3D_BluePill_B.eprj3) 时要保留旁边的 `sch`、`pcb` 文件夹。也可在专业版导入[原生单文件工程](out/Opto3D_BluePill_B.epro2)。
- [点选插座定位](out/Wiring.html) 与 PCB_Top.svg 放在同一目录，或直接看 [4 页接线与试装图](out/Wiring.pdf)。视图为元件面，USB-C 朝下。
- [五页原理图](out/Schematic.pdf)依次为供电、联锁和激光、Blue Pill 与串口桥、采集接口、X42S。[原生装配图](out/Assembly_original.pdf) 的第 2 页为空底面位号图，因为元件全在顶层。第 6–8 页为上下层图和钻孔。
- [BOM](out/BOM_RevB.csv)、[贴片和插件坐标](out/PickAndPlace.csv)、[焊盘网络](out/Pinout.csv)、[线束备料](out/Harness.csv)。坐标表为 EDA 原始坐标系，向下为负 Y。Pinout 表为板左上角起算，向下为正。
- [Gerber 与钻孔](out/Gerber_RevB_CHECK_FIRST.zip)为 EDA 输出，仅供打样前 CAM 审查。尚未发送生产。PCB_Top.svg 和 PCB_Bottom.svg 用制造层绘制以便定位，槽孔、油墨等细节以 Gerber 和原生文件为准。

## Blue Pill 插接

底板单独采购清单为 [BOM](out/BOM_RevB.csv)，111 件、44 种器件，包括 H1 和 H2 两条 C50984 排母。另备 1 块最小系统板和 2 条向下的 20P 公排针。小板不应送到底板 SMT 贴装。Rev A 是上轮独立工程，二者不要混单。

1. 以底板元件面朝上、J7 在下为准。小板 USB 向左，SWD 向右。H1、H2 的 1 脚均在左侧。每排相邻焊孔 2.54 mm，首末跨距 48.26 mm，两排中心距 15.24 mm。排母没有防反插，先用[引脚表](out/BluePill_40pins.csv)与手册第 4 页的 1∶1 图检查。两排任一端错一针都不得通电。
2. H1 左端为 G、G、3V3、R，H2 左端为 B12、B13，H2 右端为 5V、G、3V3。H1.4 复位、H2.8 / H2.9 原生 USB 脚未接底板。小板的 4 针 SWD 直接用整壳线接调试器。移除旧版 J6 五芯 SWD，避免误认为 PA13/PA14 从 40P 侧排引出。
3. 小板电源为 V5 → F6 → D9 → R18 → H2.18。上电量取二极管后的输入和小板稳压输出，确认额定负载下 3.3 V 稳定。底板没有并联另一个 3.3 V 稳压器。R19 把 VBAT 接至小板的 3.3 V，不能再接外部电池。D9 只能阻断小板向底板 5 V 总线反灌。小板 USB 口与小板 5V 脚可能直接相连，装机后小板 USB 留空，调试器不输出供电。
4. 底板 J7 的 VBUS 供 CH340N 和 TXU0202 的 USB 侧，V33 来自小板。二者共地，电平转换没有隔离地。PA9 / PA10 走 USART1 连 PC，PA2 / PA3 走 USART2 连张大头。PC 即便检测到 CH340N 也不代表主控已经启动。BOOT0 正常为 0，优先通过小板 SWD 编程。完整自动采集还需匹配的 MCU 固件。
5. 机械复核按小板 54 × 23 mm、含插座总高 25 mm 占位。模块正投影内只有 H1/H2。底板上表面至调试插头底面按 6 mm、插头 30 × 12 × 10 mm 计算。调试插头与其他元件的平面间距约 0.95 mm，确认真实外壳、两排针长度和出线弯曲半径。所有移动、拔插和调试先断电。

器件参考资料包括 [Blue Pill 排针与板图](https://stm32-base.org/boards/STM32F103C8T6-Blue-Pill.html)、[原理图](https://stm32-base.org/assets/pdf/boards/original-schematic-STM32F103C8T6-Blue_Pill.pdf)、[20P 排母](https://datasheet.lcsc.com/datasheet/pdf/e18227e1810c9c20e2bc27f0fb71afaf.pdf)、[CH340N](https://datasheet.lcsc.com/datasheet/pdf/a3b2ca2c7638da2635df3f5b1d90bcc0.pdf) 和 [TXU0202](https://www.ti.com/lit/ds/symlink/txu0202.pdf)。以实物版本的引脚标注为准。

## 接口和保护

**J2 使用 XH 8P，不用 PH 8P。** 用户指定张大头 TTL 串口版。按从 V+ 到 TX 的顺序布线。J2.1 是受控电机供电，J2.2 是地。板端 7 为主控发送至电机 RX，8 为接收电机 TX。使用 50 cm 同向线，不在排线上再交叉 TX/RX。SW1 两位在断电状态拨到 ON。上方的四芯相线仍在电机与驱动板之间。其他通信模块插入时，先保持两位 OFF 并断电重新评估电平。

- 插座最终为首韩 SH-XH2.54-8PZZ，C42376907。其[厂家图纸](https://datasheet.lcsc.com/datasheet/pdf/237d690ef38843273f2d8e9cc0e000fe.pdf)给出 8P 焊脚跨距 17.50 mm，实际排距 2.50 mm。库封装和钻孔坐标与该图一致。商品名称和配线清单中的“2.54”不能作为焊脚间距的唯一依据。下单前以原线试插该座，通断档从驱动板 V+ 逐一核至 PCB 1–8 脚。不要用针距不符的插座硬压装配。
- J1 为 VH 3.96 两芯，J3–J5、J8、J9 为 PH 2.0。端子和压接线另购。线束均按壳体整体插拔，激光、霍尔和相机 I/O 的设备端需依据实物配线。相机 USB3 视频直连 PC，J7 接 PC 串口桥。
- F1 3 A、F2 1.5 A、F3/F4/F5/F6 各 0.5 A 均为 PTC 标称保持电流。5 V 总额定 1 A，需扣除 MCU、缓冲和指示灯消耗。温度会降低保持电流，不能把 PTC 当作恒流源。42ZDT48A 相电流 2 A 无法直接决定 F2 是否合适，实测 12 V 输入持续电流、起动峰值与端子温升后再放行。
- 本版电机使用 USART2 默认映射。上位机原 Emm_V5 驱动需要与 MCU 端的转发或控制协议配合。建议先确认 X42S 当前为 Emm V5 协议和串口模式，再检查设备地址、波特率与应答。驱动选择、相机软硬触发、曝光有效电平、回零方向和超时处理待联调。
- J9.1 输出受保护的 5 V，J9.2 是 Q7 开漏下拉，适合经核实能接受此电平的相机光耦输入。J9.3 是信号地，J9.4 可选曝光返回，禁止高于 5 V。若相机要求更高电压或无相应端子，请用匹配的触发适配器或软件触发。不得从 USB-C 或 J9 给相机本体供电。

## 安全与实物边界

J3 接无源触点，1–2 急停常闭，3–4 关门时导通，5–6 瞬时常开复位。K1 为 [Omron G5V-2 DC12](https://omronfs.omron.com/en_US/ecb/products/pdf/en-g5v_2.pdf)，核对第 4 页底视图。4–8 为自保持，13–9 切断激光供电。线圈回路控制 Q3/Q2 和输出使能。PB1 经 U11 只能读线圈驱动状态。U3 以硬件译码使 00 和 11 为双关，实际切换仍需关断死区和测试。

单通道自保持回路无法覆盖触点焊死、复位按钮卡住、线路短接、MOS 击穿等故障。复位按钮持续按下时，关门可能重新吸合。MCU 复位、程序卡死或 USB 拔下均不能作为断能手段。必须有独立的安全断能、防护遮光、联锁和防意外重启措施。断开真实激光和电机，以假负载验收后再进入受控的实物联调。激光端只适合自带驱动的 5 V 模组。

PCB 100 × 72 × 1.6 mm，四孔 Ø3.5、中心距 86 × 58，按 V3.5 P10 托盘定位。U1 标称高 17.5 mm，带板总高 19.1 mm，超过原 18 mm 占位 1.1 mm。静态网格计算上方余 63.4 mm。USB-C 中心距左边 60 mm，按直头 18 × 30 × 10.2 mm 复核，距后连接块 4 mm。插头尺寸与弯折空间需实测。未改动 V3.5 光学坐标或已有打印件。

## 可重复核验

- [数字复核](reports/acceptance.json)、[机械间隙](reports/fit.json)、[编辑器重开结果](reports/native_check.json)、[格式检查](reports/source_format.json)。5 个图页、1 份原理图配置和 1 份 PCB 文档均通过文件校验。单个文档的跨文件引用由项目重开和网表比对补验。
- 交付以原生工程为准。`src` 保留本版的器件、放置、几何布线、原始数据和验证代码。使用已安装 Shapely 2 的 Python 在本目录执行 `python -B src/audit.py` 和 `python -B src/verify.py`。前者检查设计几何和未铺铜的接地引出，后者核对实际编辑器网表、PCB、坐标、钻孔、测试数据及导出包。Gerber 必须复核后方可投产。
- 离线重建仅生成初稿。改动任何电路后都要在嘉立创 EDA 对应项目同步原理图变更、重建两面铺铜、保存并重新打开，重跑 ERC/DRC、导出网表和生产数据。本次过程未改动其他 EDA 工程。
