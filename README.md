# 数字图像处理大作业 · 选题三：特征点检测与匹配

TUM RGB-D 图像对上的**特征点检测 → 匹配 → RANSAC 剔误 → 单应估计 → 图像配准**，
全流程纯 CPU、无深度模型依赖；几何估计部分（DLT + RANSAC）为手写实现。

## 环境

```
Python 3.12 + opencv-python 4.14 + numpy + Pillow
pip install -r req.txt
```

## 快速开始

```powershell
# 1. 正确性自测(合成图 + 已知真值单应, 不需要数据集)
python -m dip.selftest

# 2. 单对图像配准(输出 5 张图 + stats.json)
python -m dip.run --seq data/tum/fr1_desk --gap 30

# 3. 帧间隔扫描
python -m dip.run --seq data/tum/fr1_desk --sweep 1,5,10,20,30,40,60

# 4. 实验矩阵(检测器 × 间隔 × 起始帧) + 报告插图
python -m dip.evaluate --seq data/tum/fr1_desk --starts 0,40,80,120

# 5. 比值阈值消融
python -m dip.evaluate --seq data/tum/fr1_desk --ratios 0.6,0.65,0.7,0.75,0.8,0.85 --gaps 5,10,20,30
```

## 数据

TUM RGB-D（官方站限速严重，改从 HuggingFace 镜像按帧取）：

```powershell
python scripts/fetch_tum_hf.py --seq rgbd_dataset_freiburg1_desk --start 0 --count 200
python scripts/fetch_tum_hf.py --seq rgbd_dataset_freiburg1_room --start 0 --count 150
```

当前已备好的序列（RGB / 深度）：

| 序列 | 场景 | 帧数 |
|---|---|---|
| fr1_desk | 办公桌 | 200 / 61 |
| fr1_desk2 | 办公桌（第二种布置） | 110 / 89 |
| fr1_room | 房间 | 150 / 130 |
| fr2_xyz | 平移扫描（fr2 相机） | 110 / 110 |
| fr3_office | 长办公室（含人物） | 110 / 105 |

深度图用 `scripts/fetch_tum_depth.py --seq fr1_room --count 130` 按时间戳配对下载。
注意 fr1/fr2/fr3 是不同相机，内参不同，`dip/rgbd.py` 里按序列名前缀自动取。

## Web 演示

```powershell
python -m app.server --port 8010
# 浏览器打开 http://127.0.0.1:8010
```

纯标准库 HTTP 服务（无 FastAPI/Flask 依赖），前端是原生 HTML + CSS + JS，无构建步骤。

- **图片配准**：上传 / 拖拽 / 从数据集选帧；切换检测器、几何模型；比值阈值与 RANSAC 阈值滑杆即时重算；输出关键点、初始匹配、RANSAC 剔误、配准叠加、剔误前后对比五联图；可一键导出报告图。
- **实时摄像头**：选定参考图后，摄像头逐帧与参考图做特征匹配、解出透视变换，再把参考图按该变换叠回实时画面（AR 对齐），并在下方给出逐点对应关系。勾选"用数据集模拟摄像头"可以不用硬件演示。
- **三维重建**：用 RGB-D 帧做位姿链 + 点云融合，浏览器里拖拽旋转查看；附"原始帧 vs 点云同视角渲染"的校验图。
- 调试参数：`?autorun=1` 打开即跑一次配准，`?tab=cam` 进摄像头页，`?camsim=1` 用数据集模拟摄像头，`?tab=recon&autorecon=1&seq=fr1_room` 直接重建指定序列。

实测（640×480，纯 CPU）：单次配准端到端 ~200 ms，其中检测 ~60 ms、匹配+RANSAC ~10 ms；
摄像头模式（480 宽）每帧 50–90 ms，约 11–20 fps。

## 代码结构

| 模块 | 内容 |
|---|---|
| `dip/tum.py` | 序列读取、按帧间隔构对 |
| `dip/features.py` | Harris(自实现:响应图 + NMS) / SIFT / ORB / AKAZE |
| `dip/match.py` | KNN + Lowe 比值检验 + 双向交叉验证 |
| `dip/homography.py` | Hartley 归一化 + DLT + RANSAC + 退化检测 |
| `dip/register.py` | 透视变换、棋盘格/半透明叠加、重叠区 NCC |
| `dip/viz.py` | 关键点、连线、剔误前后对比、中文标注 |
| `dip/chart.py` | 报告插图(纯 PIL, 不依赖 matplotlib) |
| `dip/run.py` | 单对配准 CLI |
| `dip/evaluate.py` | 实验矩阵、比值消融、与 OpenCV 一致性校验 |
| `dip/selftest.py` | 无数据自测 |
| `app/server.py` | Web 服务(标准库 http.server) |
| `app/static/` | 前端页面(index.html / app.js / style.css) |

## 当前结果（fr1_desk，640×480）

| gap | 1 | 5 | 10 | 20 | 30 | 40 | 60 |
|---|---|---|---|---|---|---|---|
| SIFT 内点率 | 95.3% | 72.9% | 69.5% | 66.9% | 59.5% | 54.9% | 28.1% |
| SIFT 配准 NCC | 0.993 | 0.958 | 0.929 | 0.844 | 0.808 | 0.744 | 0.494 |

- 自实现单应与 `cv2.findHomography` 的网格点相对位移中位数 **0.35%–0.51%**（图像对角），说明实现正确。
- 经典 Harris 在 gap ≥ 20 崩溃（无尺度/旋转不变性），可作为"为什么需要尺度空间"的实证。
- 比值阈值放宽到 0.80 时内点数与成功率反而更高（RANSAC 兜底），0.75 在本数据上偏保守。
