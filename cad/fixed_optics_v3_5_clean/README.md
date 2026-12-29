# 固定光路 V3.5 · X42S / 42ZDT48A

**P03 光学叉座定角选件**　[实物复用与打印盘](18_P03定角/README.md) · [三维对照](18_P03定角/P03_定角对比.html) · [安装图](18_P03定角/P03_装配与选件.pdf)。一体版将弧槽改为一个圆孔。已打印 01 盘时可用六片定角盖复用旧叉，先试 01T，再补 01R。选件独立保存在 18 目录，原 01 盘及原版装配体保持不变。

四块底板、四块隔板，三根 2020×466 铝型材，端面攻 M6。继续使用原相机横装位置 (0,−200,315)、俯角 51.892° 和双激光位置 (±82.0244,−82.0244,326)、俯角 66.438°。

**已打印 22 件时先看[补打包使用说明](补打包使用说明.md)。** [下载已筛选的 14 盘和手册](16_完整工程ZIP/V35_已有22件_补打包.zip)。 只需 02、03、04B、05–13、14A、14B。04B 现有 10 件，整套 04 与 04B 不可重复打。使用 14A 时跳过带试块的 14。实购铝型材不需要 15。

## 现场资料

- 先量带插头的驱动板，用[试配表](10_关键尺寸参数表/V35_X42S_现场试配.html)核对轴向余量。48 mm 为电机机身长。尾板和后、右两侧插头按占位模型检查，须用实物核定。
- [A1 试切表](08_打印排版3MF/V35_A1_试切配置与估算.csv) 对应 14 个补打文件。04B、06、09、11、14A 应替换旧同名文件。04B 内 T06、T21 配套，按 4×M5×35 紧固。法兰锁紧、工具抽出后再落隔板。
- [总 BOM](09_完整BOM采购清单/V35_BOM.csv) 包含已打复用数、需打印数和待核对项。[逐处核算](09_完整BOM采购清单/V35_紧固件逐处核算.csv) 对照头下长度、夹厚、螺母余量和盲孔深度。
- [13 步装配说明](11_装配说明/V35_装配与调试说明.md) · [可旋转的完整网格工作台](14_整机交互三维预览HTML/V35_Assembly_Animation.html) · [可打印手册](12_光学仿真与机械设计验证报告PDF/V35_光学仿真与机械设计验证报告.pdf)
- [五板开孔图和坐标表](10_关键尺寸参数表/外罩开孔) 按外视毫米制导入。先确认开关和触发舌，四个条件孔不在默认 DXF。
- [可选 T06 上端试片](15_极限孔槽与自由曲面实物测试件/V35_可选试配_T06轴承孔.3mf) · [实物复核表](17_未确认参数与风险清单/V35_未确认参数与风险清单.md)

## 数字验证

SolidWorks 2024 SP5 重开外廓 343×387×494 mm。含侧板头部、前后紧固件和增高脚，预算 6.319 kg。整机 478 个顶层组件、496 个实际零件实例，转子作为一个子装配体。45 组装配工位共用 176 个量规或工具实例。电子器件和螺纹以安装包络核对。防护、预紧、回差及机械寿命须由实物验证。

[原生回读](evidence/native_audit.json) · [被检查的操作及量杆](evidence/service_checks.json) · [连续扫掠](evidence/sweep_clearance.json) · [打印网格](evidence/print_audit.json) · [放行汇总](evidence/release_audit.json)

## 复验方式

在项目根目录运行。单独检查已有文件无需启动 SolidWorks。

```powershell
$cad = 'cad/fixed_optics_v3_5_clean'
$sw = 'D:/anaconda/anaconda3/python.exe'
& $sw -B "$cad/scripts/audit_print.py"
& $sw -B "$cad/scripts/release_audit.py" --check-only
```

完整再生成仅在备份后、空 SolidWorks 会话运行，使用上述 CAD Python 和本地 SolidWorks 2024。重新生成工具会写入对应 CAD、证据和报告目录。原生件使用 pywin32、NumPy 和 Pillow，扫掠及截样另需 manifold3d 4.0，手册另需 Python-Markdown 和 Chrome 或 Edge。模型中的 mm 由 COM 封装换算为米。增量工程已保留 22 件的原生件和原 STL。

1. 在 scripts 下按顺序运行 generate.py、assembly.py ROTOR_R internal full check_R、motion.py、service_checks.py、native_audit.py。每项正常结束后再执行下一项。不要关闭现有用户文档。
2. 再运行 verify_sightlines_and_mass.py、audit_print.py、fit_sample.py、fasteners.py、sheet_drilling.py、sweep_clearance.py、a1_slice.py、release_audit.py。a1_slice.py 调用本机 Bambu Studio 和 A1、PLA Basic 配置，仅读取系统预设，临时目录隔离。可用 BAMBU_EXE 指定程序路径。
3. 运行 build_interactive_htmls.py、build_assembly_animation.py、build_docs_pdf_zip.py。大部分 STEP、stl_all 和完整 ZIP 沿用本地缓存规则，不纳入 Git。工作台使用本地嵌入的实体网格，需要 WebGL 2 和支持 DecompressionStream 的浏览器。
4. 光学研究脚本在独立视觉环境执行。光学坐标保持原样，本轮未重新标定。不要用几何覆盖率代替实测回波和体积精度。
