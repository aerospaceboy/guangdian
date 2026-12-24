# 2027 全国大学生光电设计竞赛（赛题二）— 线结构光三维体积高精度测量系统

本项目面向第十五届（2027年）全国大学生光电设计竞赛实物赛道赛题二：**基于光电技术的复杂目标物体体积高精度测量**。

## 当前进度：阶段一（工业相机与单激光图像采集）

当前仓库严格按阶段推进，仅包含阶段一所需的模块化基础设施：

- `config/`：相机默认参数与阶段一激光提取配置（YAML）
- `src/opto3d/utils/`：配置加载、中文路径无损 PNG/BMP 读写、统一日志
- `src/opto3d/camera/`：海康 MVS SDK 动态加载、设备枚举、`MV-CS016-10UC` 工业相机封装、实时采集与调参界面
- `src/opto3d/laser/`：激光开关图像差分、红通道增强、自适应阈值、重心法与 Steger 亚像素中心线提取及调试可视化
- `scripts/`：环境体检、阶段一真机采集、阶段一激光差分调试入口脚本
- `tests/`：配置/IO 单元测试、合成信号激光提取单元测试、MVS SDK 探测测试（严格区分模拟测试与真机硬件测试）
- `docs/`：项目可行性分析、技术风险与阶段一真机联调清单

## 快速运行（离线可用）

推荐使用已安装 `cv2 / numpy / scipy / yaml / pytest` 的 Python 环境（本机已验证 `D:\anaconda\anaco\envs\yolov8\python.exe` 与 MVS SDK 4.9.1.2 兼容）：

```powershell
# 1. 环境与海康 MVS SDK 体检
D:\anaconda\anaco\envs\yolov8\python.exe scripts\check_environment.py

# 2. 运行阶段一单元测试（不伪造硬件数据）
D:\anaconda\anaco\envs\yolov8\python.exe -m pytest -v

# 3. 启动阶段一工业相机实时采集程序（连接 MV-CS016-10UC 且关闭 MVS 客户端后运行）
D:\anaconda\anaco\envs\yolov8\python.exe scripts\run_camera_stage1.py

# 4. 对真实拍摄的“激光开 / 激光关”图像对运行差分与激光线提取调试
D:\anaconda\anaco\envs\yolov8\python.exe scripts\run_laser_diff_debug.py --on data\raw\laser_on.png --off data\raw\laser_off.png
```
