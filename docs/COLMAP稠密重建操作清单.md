# COLMAP 稠密重建操作清单（在 N 卡机器上执行）

> 目标：把一批图片（TUM 序列或手机视频抽帧）跑成**稠密点云 + 三角网格**。
> 全程只需要在那台机器上装 COLMAP，**不用装 Python、不用拷我们的项目代码**。
> 预计耗时：装 20 分钟 + 跑 10 分钟。

---

## 0. 前置检查

打开 PowerShell，确认显卡和驱动：

```powershell
nvidia-smi
```

- 能看到 `RTX 4070 Ti SUPER`、显存 `16376MiB` → 正常
- 右上角 `Driver Version` 建议 **≥ 550**；低于 525 的话先去 NVIDIA 官网更新驱动

COLMAP 的 CUDA 版还需要 **VC++ 运行库**。如果运行时提示缺少 `MSVCP140.dll`，装这个：
<https://aka.ms/vs/17/release/vc_redist.x64.exe>

---

## 1. 下载 COLMAP

到 releases 页面下载 **CUDA 版**（不要下 nocuda 版，那个没法做稠密）：

<https://github.com/colmap/colmap/releases/latest>

| 文件 | 大小 | 说明 |
|---|---|---|
| `colmap-x64-windows-cuda.zip` | **414 MB** | ✅ 选这个 |
| `colmap-x64-windows-nocuda.zip` | 128 MB | 只能做稀疏重建，**不要** |

解压到 `C:\COLMAP`，确认有 `C:\COLMAP\bin\colmap.exe`。

把 `C:\COLMAP\bin` 加进 PATH（一次性）：

```powershell
[Environment]::SetEnvironmentVariable(
  "Path", [Environment]::GetEnvironmentVariable("Path","User") + ";C:\COLMAP\bin", "User")
```

**重开一个 PowerShell 窗口**，验证：

```powershell
colmap -h
```

---

## 2. 准备图片

从开发机拷 `data\tum\fr1_room\rgb\` 里的**前 50 张 png**，放到那台机器的：

```
D:\colmap_work\images\
```

也可以用手机视频抽帧（后面再说）。**先跑通流程，再用自己的数据。**

---

## 3. 建工作目录

```powershell
$W = "D:\colmap_work"
New-Item -ItemType Directory -Force -Path "$W\sparse","$W\dense" | Out-Null
cd $W
```

目录最终长这样：

```
D:\colmap_work\
├── images\          ← 你拷进来的图片
├── sparse\          ← 稀疏重建结果（相机位姿）
├── dense\           ← 稠密重建结果
└── db.db            ← 特征数据库（自动生成）
```

---

## 4. 七条命令

**① 特征提取**（约 20 秒）

```powershell
colmap feature_extractor --database_path db.db --image_path images `
  --ImageReader.camera_model SIMPLE_RADIAL --ImageReader.single_camera 1
```

- `SIMPLE_RADIAL`：一个焦距 + 一个畸变参数，手机/网络图片够用
- `single_camera 1`：假设所有图是同一台相机（视频抽帧必然成立）

**② 特征匹配**（约 30 秒，50 张图）

```powershell
colmap exhaustive_matcher --database_path db.db
```

> 图片超过 200 张时改用 `sequential_matcher --SequentialMatching.loop_detection 1`，快得多。

**③ 稀疏重建**（约 1–3 分钟）

```powershell
colmap mapper --database_path db.db --image_path images --output_path sparse
```

成功后 `sparse\0\` 下会有 `cameras.bin`、`images.bin`、`points3D.bin`。

**④ 图像去畸变**（约 10 秒）

```powershell
colmap image_undistorter --image_path images --input_path sparse\0 --output_path dense --output_type COLMAP
```

**⑤ 稠密重建 / PatchMatch**（约 2–5 分钟，**这一步必须 CUDA**）

```powershell
colmap patch_match_stereo --workspace_path dense --workspace_format COLMAP `
  --PatchMatchStereo.geom_consistency true
```

**⑥ 点云融合**（约 1 分钟）

```powershell
colmap stereo_fusion --workspace_path dense --workspace_format COLMAP `
  --input_type geometric --output_path dense\fused.ply
```

**⑦ 泊松网格化**（约 30 秒）

```powershell
colmap poisson_mesher --input_path dense\fused.ply --output_path dense\meshed.ply
```

想要"更贴数据、更锐利"的网格，也可以换成：

```powershell
colmap delaunay_mesher --input_path dense --output_path dense\meshed_delaunay.ply
```

---

## 5. 结果

| 文件 | 内容 | 用途 |
|---|---|---|
| `dense\fused.ply` | **稠密点云**（几十万到几百万点，带颜色） | 最稳，一定能出 |
| `dense\meshed.ply` | **三角网格**（泊松，平滑、有面片） | 观感最好 |

把这两个文件拷回开发机的：

```
D:\DIP_projects\data\meshes\
```

然后在网页的「模型」页里选择即可。

---

## 6. 常见问题

| 现象 | 原因 | 处理 |
|---|---|---|
| `patch_match_stereo` 报 `CUDA error` / `no CUDA-capable device` | 下成了 nocuda 版，或驱动太旧 | 换 cuda 版；更新驱动 |
| 显存不足 `out of memory` | 图片分辨率太大 | 加 `--PatchMatchStereo.max_image_size 1600` |
| `mapper` 输出为空 / 只注册几张图 | 图片重叠不足或纹理太弱 | 换连续帧；或加 `--Mapper.init_min_num_inliers 50` |
| 网格像"气球" | 场景不是闭合的 | 正常现象，改用 `fused.ply` 点云 |
| 跑得特别慢 | 图片太多 | 减到 50 张；或用 sequential_matcher |

---

## 7. 预期指标（参考）

在 4070 Ti Super 上跑 50 张 640×480：

| 步骤 | 耗时 |
|---|---|
| 特征提取 | ~20 s |
| 匹配（exhaustive） | ~30 s |
| 稀疏重建 | ~1–3 min |
| PatchMatch | ~2–5 min |
| 融合 + 网格 | ~2 min |
| **合计** | **约 6–11 分钟** |

判别成功的标志：`dense\` 下出现 `fused.ply`（几十 MB），且 `mapper` 日志里注册图像数接近总数。
