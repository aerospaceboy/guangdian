# 光测实验室 1.2 · 源码与构建

本工具与 Opto3D E6 工作站独立运行。支持 Windows x64 的测量报告归档、独立复测统计、同一物体的刚性对齐、P1 与 P2 精度复算、光条诊断和 E6 历史记录解读。双光扫描实验台及三维复核报告在浏览器本地运行。请从项目根目录执行命令。

- 日常操作见 [中文使用指南](../docs/OptoLab_使用指南.md)。验收口径、软件局限和模拟误差见 [1.2 体积验证](../docs/validation/lab1_2/README.md)、[1.1 测试记录](../docs/validation/lab1_1/README.md) 和 [1.0 历史记录](../docs/validation/lab1/README.md)。
- Windows 独立版解压后双击 OptoLab.exe，开发环境仅供构建与复验。三维显示优先用 WebGL 2，不支持时保留二维对照。导出的网页内含所选测量数据。
- 已有 E6 的报告和扫描可直接读取，无需改硬件、重新烧录或替换采集程序。所有分析在本地运行。模拟标定和模拟真值不能作为实测输入。

## 运行桌面程序

建议单独使用 Python 3.10 或更高版本的环境。本项目固定环境为 D:\anaconda\anaco\envs\yolov8\python.exe。正式程序已附带需要的运行库。

```powershell
$py = 'D:\anaconda\anaco\envs\yolov8\python.exe'
& $py -m pip install -r requirements-desktop.txt
& $py -B -m optolab
& $py -B -m optolab --folder "已有的测量数据目录"
```

每次打开程序只选择其中一个启动命令。读取已有文件不要求模拟数据。开发时建议先执行下列准备步骤，完成后重新打开。未构建三维页面模板时仍可查看数值和导出 HTML 摘要、CSV 与 NPZ。

## 准备加速、模拟记录与三维页面

本地库使用 GCC，CUDA PTX 编译需要 NVRTC。没有相应工具链可省略相应加速步骤，使用 NumPy、OpenCV 和 SciPy。新建示例集会投影多个工件并重新计算，不会覆盖已有示例或接入设备。Python 解释器会导入相同工程中的 src/opto3d。

```powershell
& $py -B scripts/build_optics.py
& $py -B scripts/build_cuda.py
& $py -B -m optolab.build_examples --out build/lab1/examples
npm.cmd install --no-save --ignore-scripts --prefix build/lab1/web three@0.170.0 esbuild@0.24.2
& $py -B -m optolab.build_optics_page --output dist/Lab1.2/双光扫描实验台.html
& $py -B -m optolab.build_optics_page --output build/lab1/surface-template.html --surface
```

已有 npm 缓存可以加 --offline。Three.js 及其许可打包在本地 HTML 中，不通过 CDN 加载。模型只取 V3.5 归档中用于光学和传动示意的部件。上述构建需要 Node.js，打开成品不需要 Node.js。所有输出目录和页面路径使用新名字以保留历史结果。

## 复验与独立打包

```powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
$env:QT_QPA_PLATFORM='offscreen'
& $py -B -m pytest optolab/tests -q
& $py -B -m optolab.benchmark_replay --out build/lab1/复算耗时.json --repeats 5
& $py -B -m optolab --self-test build/lab1/桌面验证12 --full
& $py -B -m optolab.validation --group all --out build/lab1/精度验证
& $py -B -m optolab.verify_io --out build/lab1/存档验证
& $py -B -m optolab.verify_surfaces --root build/lab1/示例复核 --examples build/lab1/examples
& $py -m pip install "pyinstaller>=6,<7"
& $py -B -m optolab.build_app
& $py -B -m optolab.release app
& $py -B -m optolab.release verify --check build/lab1/便携验证12
```

仅 CPU 的便携包使用 build_app --cpu。执行上面的离屏检查后，请在重新启动交互窗口前移除该 PowerShell 会话中的 QT_QPA_PLATFORM 设置或换一个终端。verify_io 会在临时目录写出 2,160 张合成 PNG，测试后自动清理。要附加验证 E6 历史截面，可用 --samples 指向独立的三件回放包。完整源码包不包含用户照片、交付程序、旧版控制板或采集会话。

浏览器自动检查依赖 Playwright，普通查看无需安装。给下列命令提供实际浏览器程序路径，输出目录不要与之前重复。

```powershell
$browser = 'C:\Program Files\Google\Chrome\Application\chrome.exe'
node optolab/optics/check.cjs dist/Lab1.2/双光扫描实验台.html build/lab1/光路验证 $browser
& $py -B -m optolab.verify_projection build/lab1/光路验证
node optolab/optics/check_surface.cjs build/lab1/示例复核 build/lab1/页面验证 $browser
& $py -B -m optolab.verify_surfaces --root build/lab1/示例复核 --browser build/lab1/页面验证
```

## 主要模块

| 模块 | 作用 |
|---|---|
| contour.py、validate_features.py | 台阶边界修正、平边轮廓复核、独立成像和遮挡压力测试 |
| catalog.py | 只读索引、来源与重复检查、组内统计和方案恢复 |
| alignment.py | 位姿候选、歧义拒判、原高度最近邻对照 |
| endpoints.py、polar.py、precision.py | P1 像素端点判断、径向面积权重、选择与拒判 |
| signals.py | 原始三帧和历史单光照片分析 |
| window.py、pages.py、experiments.py、widgets.py | 桌面交互、后台计算、合作式中止 |
| reports.py、surface.py、optics/ | 独立报告、三维表面、几何光路与浏览器核验 |
| validation.py、verify_io.py、smoke.py | 合成基准、真实文件格式验证和界面自检 |
