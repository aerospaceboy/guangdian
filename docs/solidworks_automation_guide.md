# SolidWorks COM API 本地自动化建模使用说明

本模块基于 **Python + pywin32 + SolidWorks 官方 COM API** 实现全参数化三维建模、无弹窗 `SLDPRT`/`STL` 导出与重开几何校验，专用于 2027 全国大学生光电设计竞赛赛题二的全 3D 打印结构设计。全程**不模拟鼠标键盘**，且**绝不修改或关闭用户当前已打开的 SolidWorks 工程**。

---

## 一、已验证的本机运行环境

| 项目 | 实测信息 |
| :--- | :--- |
| SolidWorks 版本 | `SOLIDWORKS Premium 2024 SP5.0`（COM Revision `32.5.0`） |
| 安装路径 | `D:\SW2024\sw\SOLIDWORKS\SLDWORKS.exe` |
| COM ProgID | `SldWorks.Application` / `SldWorks.Application.32` |
| 默认零件模板 | `C:\ProgramData\SolidWorks\SOLIDWORKS 2024\templates\gb_part.prtdot`（自动兼容中文 `前视/上视/右视基准面` 与英文模板） |
| 推荐 Python 环境 | `D:\anaconda\anaconda3\python.exe`（Anaconda `base`，Python `3.13.5`，已预装 `pywin32 / numpy / pytest`，完全离线可用） |

---

## 二、核心设计规范与避坑要点

1. **严格的单位换算（SI 米制 ↔ 毫米）**
   * SolidWorks COM API 内部统一使用 **米（m）**、**弧度（rad）**、**立方米（m³）**。
   * 本库所有对外参数统一使用工程习惯的 **毫米（mm）** 与 **角度（deg）**，内部通过 `src/opto3d/cad/sw_constants.py` 中的 `mm_to_m()`、`m_to_mm()`、`m3_to_mm3()`、`deg_to_rad()` 强制换算。
2. **不依赖三维视角的 B-Rep 精确选边**
   * `add_fillet()` 与 `add_chamfer()` 不使用易受视图遮挡干扰的 `SelectByID2("", "EDGE", ...)`，而是遍历实体拓扑 `GetBodies2` → `GetEdges` → `GetClosestPointOn(x, y, z)` → `Select4`，在任何缩放/旋转视角下都能达到亚微米级准确选边。
3. **3D 打印友好的 STL 导出设置**
   * 导出 `.STL` 前自动设置 `swExportStlUnits = swMM`、`swSTLBinaryFormat = True`、`swSTLQuality = Fine`、`swSTLShowInfoOnSave = False`，导出的二进制 STL 单位为毫米，可直接拖入 Bambu Studio / Cura / PrusaSlicer 切片打印。
4. **安全隔离已有工程**
   * `SolidWorksSession.close_document(doc)` 严格按新建零件的精确标题关闭文档，绝不调用 `CloseAllDocuments`，并在结束后恢复用户原打开工程的窗口焦点。

---

## 三、可复用参数化建模原语（`ParametricPartBuilder`）

所有几何特征均支持在任意高度 `z_start_mm` / `z_top_mm` 上自动创建偏移基准面（`XY` 平面沿 `+Z` 堆叠）：

| 方法 | 结构类型 | 关键参数（单位：mm / deg） |
| :--- | :--- | :--- |
| `add_box(...)` | 长方体 | `width_x_mm`, `length_y_mm`, `height_z_mm`, `center_xy_mm`, `z_start_mm` |
| `add_cylinder(...)` | 圆柱体 | `diameter_mm`, `height_z_mm`, `center_xy_mm`, `z_start_mm` |
| `add_ring(...)` | 圆环 | `outer_diameter_mm`, `inner_diameter_mm`, `height_z_mm`, `center_xy_mm`, `z_start_mm` |
| `add_through_hole(...)` / `add_through_holes(...)` | 通孔 / 通孔阵列 | `diameter_mm`, `centers_xy_mm`, `z_top_mm` |
| `add_blind_hole(...)` | 盲孔 | `diameter_mm`, `depth_mm`, `center_xy_mm`, `z_top_mm` |
| `add_groove(...)` | 矩形凹槽 | `width_x_mm`, `length_y_mm`, `depth_mm`, `center_xy_mm`, `z_top_mm` |
| `add_fillet(...)` | 恒定半径圆角 | `radius_mm`, `edge_points_mm`（目标边上的三维坐标列表） |
| `add_chamfer(...)` | 距离-角度倒角 | `distance_mm`, `edge_points_mm`, `angle_deg=45.0` |
| `verify_part_document(doc)` | 模型验证 | 返回实体数、三维包围盒（mm）、体积（mm³）、表面积（mm²）、质心（mm） |

### 最小调用示例

```python
from opto3d.cad import ParametricPartBuilder, SolidWorksSession

with SolidWorksSession() as sw:
    doc = sw.new_part()
    try:
        b = ParametricPartBuilder(sw, doc)
        b.add_box(60, 40, 10)
        b.add_cylinder(24, 15, z_start_mm=10)
        b.add_blind_hole(8, 10, center_xy_mm=(0, 0), z_top_mm=25)
        b.add_fillet(3.0, [(-30, -20, 5), (30, -20, 5), (30, 20, 5), (-30, 20, 5)])
        b.rebuild()
        sw.save_document(doc, "cad/generated/demo.SLDPRT")
        sw.save_document(doc, "cad/generated/demo.STL")
    finally:
        sw.close_document(doc)
```

---

## 四、常用命令

```powershell
# 1. 检测本机 SolidWorks COM 环境与默认模板
D:\anaconda\anaconda3\python.exe scripts\check_solidworks_env.py

# 2. 生成比赛 3D 打印测试结构件 (SLDPRT + STL)，并关闭后重开验证尺寸、实体数与体积
D:\anaconda\anaconda3\python.exe scripts\run_sw_stage_test_mount.py

#    若希望重开后的模型保留在 SolidWorks 窗口中方便肉眼查看：
D:\anaconda\anaconda3\python.exe scripts\run_sw_stage_test_mount.py --keep-open

# 3. 运行 SolidWorks 自动化建模单元测试
D:\anaconda\anaconda3\python.exe -m pytest -v tests\test_solidworks_parametric.py
```

---

## 五、基础验收实测结果（`Opto3D_Laser_Stage_Test_Mount`）

使用比赛 3D 打印载物台与激光支架测试底座（同时包含长方体、圆柱体、圆环、4×M5 通孔、中央盲孔、2×激光防转凹槽、4×R4 圆角、顶部圆环 1.5 mm×45° 倒角）完成实测：

* **保存与导出**：[Opto3D_Laser_Stage_Test_Mount.SLDPRT](file:///f:/光电设计大赛/cad/generated/Opto3D_Laser_Stage_Test_Mount.SLDPRT) + [Opto3D_Laser_Stage_Test_Mount.STL](file:///f:/光电设计大赛/cad/generated/Opto3D_Laser_Stage_Test_Mount.STL)（二进制 STL，728 三角面，包围盒 `[100.0, 80.0, 36.0] mm`）
* **重开后 API 验证**：
  * 实体数量：`1`（期望 `1`）
  * 包围盒尺寸：`(100.000, 80.000, 36.000) mm`（最大尺寸误差 **`0.0000 mm`**）
  * 体积：`128803.33 mm³` vs 解析理论值 `128803.33 mm³`（误差 **`0.00 mm³ / 0.0000%`**）
  * 质心：`(0.000, 0.000, 10.760) mm`（严格对称）
