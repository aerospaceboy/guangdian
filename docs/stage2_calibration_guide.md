# 阶段二：高精度光学标定板实拍操作指南（相机内参 + 光平面 + 单截面 3D 验证）

本指南对应已就绪的阶段二离线代码模块，等你过几天拿出高精度光学标定板时，严格按以下步骤操作即可获得高置信度的标定参数。

---

## 一、标定前准备（先改 3 个数字）

打开 [calib_stage2.yaml](file:///f:/光电设计大赛/config/calib_stage2.yaml)，按你手里标定板的出厂铭牌修改 `target` 段落：

* `pattern`：棋盘格填 `"chessboard"`；对称圆点填 `"circles_symmetric"`；非对称圆点填 `"circles_asymmetric"`
* `cols` / `rows`：**内角点数量**（例如 `12×9` 黑白格对应 `cols: 11, rows: 8`）
* `square_size_mm`：标定板出厂高精度标称格距（单位 `mm`）

> **铁律**：标定前务必先把相机镜头的**对焦环和光圈环调到最终工作距离并锁死固定螺钉**（或贴一圈电工胶带防误碰）；标定后只要动了对焦环，就必须重新标定！

---

## 二、第一步：相机内参标定（约 5 分钟）

1. 关闭海康 MVS 客户端，启动实时交互采集（窗口会自动实时检测角点，并用黄色点显示你已经覆盖到的画面区域）：
   ```powershell
   D:\anaconda\anaco\envs\yolov8\python.exe scripts\capture_calib_pairs.py --mode camera
   ```
2. **拍摄要领（拍 20–25 张）**：
   * 调节曝光（按 `+`/`-`），让标定板白色格子灰度在 `180–220` 左右（清晰不反光过曝）；
   * 标定板在画面中占据约 `1/3 ~ 2/3` 面积，分别覆盖：**中央正对、左上/右上/左下/右下四角、左右倾斜 25°–40°、上下俯仰 25°–40°、近景与远景**；
   * 每次看到绿色 `TARGET LOCKED` 且手稳停 1 秒后按 **`空格键 (Space)`** 保存无损 PNG 至 `data/calibration/camera/`。
3. 运行内参求解（会自动按 IMX273 `3.45 µm` 像元反算出你的**真实镜头焦距 mm、水平/垂直视场角 FOV、以及拍全 200 mm 大物体的最小工作距离**）：
   ```powershell
   D:\anaconda\anaco\envs\yolov8\python.exe scripts\run_camera_calib.py --save-overlays
   ```
4. **合格验收标准**：
   * 整体 `RMS Reproj Error < 0.20 px`（高精度光学板正常可压到 `0.05 – 0.12 px`）；
   * 若日志提示个别图片重投影误差偏大（`> 0.25 px`，通常是手抖模糊），删除那几张后重跑一次即可。

---

## 三、第二步：单/双激光光平面独立标定（约 5 分钟）

> **铁律**：整个光平面标定过程中，**相机与激光器的相对位置绝对不能有任何松动**！

1. 启动成对采集程序（标定第二支激光时把 `laser_a` 改为 `laser_b`）：
   ```powershell
   D:\anaconda\anaco\envs\yolov8\python.exe scripts\capture_calib_pairs.py --mode laser_plane --laser-id laser_a
   ```
2. **拍摄要领（拍 8–10 个不同深度/倾角位姿）**：
   * 曝光建议设在 `3000–6000 us`（既能看清标定板角点，又保证红色激光线不过曝成大面积纯白平顶；如果关灯时标定板太暗检测不到角点，可适当调高室内均匀漫射光，不要直照玻璃板引起镜面高光）；
   * 将标定板固定在标定架上，放在工作空间内不同深度（例如从 `200 mm` 到 `400 mm` 分散分布）和不同倾角（**切忌所有位姿都在同一个平面上，必须覆盖三维深度空间！**）；
   * 每个位姿：**先关激光按 `0`**（确认绿色 `TARGET LOCKED`）→ **保持标定板绝对不动，打开激光按 `1`**（程序自动做差分并检查板内激光点数，自动保存 `pose_001_off.png` & `pose_001_on.png`）。
3. 运行光平面 RANSAC + SVD 拟合：
   ```powershell
   D:\anaconda\anaco\envs\yolov8\python.exe scripts\run_laser_plane_calib.py --laser-id laser_a
   ```
4. **合格验收标准**：
   * `Orthogonal RMSE < 0.10 mm`（理想 `< 0.05 mm`），`Inlier Ratio > 90%`。

---

## 四、第三步：单截面三维重建与标准件误差验证

1. 用标定好的相机和激光器，拍摄一个已知精确尺寸的标准物（如游标卡尺测过的阶梯块/魔方/标定块）的开关图像对，运行：
   ```powershell
   D:\anaconda\anaco\envs\yolov8\python.exe scripts\run_single_profile_3d.py --on data\raw\obj_on.png --off data\raw\obj_off.png
   ```
2. 输出的 `.ply` 点云与 `.csv` 坐标保存在 `data/results/stage2/`，直接核对实测高度差/宽度与游标卡尺真值的毫米级误差，验收通过后即可无缝进入**阶段三（双激光融合）与阶段四/五（360° 旋转轴标定 + TSDF 实体体积计算）**！
