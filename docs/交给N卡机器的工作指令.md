# 交给 N 卡机器（4070 Ti Super）的工作指令

> 这份文档是给"另一台机器上的 AI 助手"的任务说明，由主开发机根据项目现状撰写。
> 直接把它当作本次任务的完整上下文即可，不需要再问历史。

---

## 一、背景（30 秒版）

我们在做一个数字图像处理课程大作业：**特征点检测与匹配 + 单应配准 + RGB-D 三维重建**。

现在要做的是**创新点的最后一环**：用 COLMAP 在 GPU 上把一批图片重建成**稠密点云 + 三角网格**。
开发机（笔记本，无 NVIDIA 显卡）负责算法、界面和稀疏重建；**这台机器只负责 COLMAP 的稠密计算**。

开发机已经在 CPU 上验证过：这批 50 张图片可以 **50/50 全部注册**，重投影 0.857 px。
所以这台机器上唯一的未知数，就是 GPU 那几步能不能跑通。

---

## 二、现状与本机情况

| 项 | 值 |
|---|---|
| 本机 GPU | RTX 4070 Ti Super（16 GB），驱动可用 |
| COLMAP | 4.2.1，CUDA 版，已在 PATH 里（`colmap -h` 可用） |
| 工作目录 | `C:\Users\yeemon\D\colmap_work` |
| 输入图片 | `C:\Users\yeemon\D\colmap_work\images\`，50 张 `img_000.png` ~ `img_049.png`，640×480 |

**之前已经失败过三次**，原因分别是：

1. 用"连续 50 帧"导致只有 5 张注册 —— 已解决（现在是等间隔抽帧）
2. **稀疏模型里记录的图像名和实际文件名对不上**（模型写 `frame_00000.jpg`，目录里是 `img_000.png`），导致 `image_undistorter` 一张都读不到，`dense\images` 为空 → 深度图为空 → 融合 0 点
3. `dense\` 目录里混了多次运行的残留，旧结果污染新结果

**所以本次的策略是：不依赖任何外部拷贝的模型，全部在本机从图片重新生成。**

---

## 三、执行步骤（严格按顺序，每步都要验证）

### 步骤 0：清空工作区（保留 images）

```powershell
cd C:\Users\yeemon\D\colmap_work
Remove-Item dense,sparse,db.db,model_txt -Recurse -Force -ErrorAction SilentlyContinue
"图片数: " + (Get-ChildItem images -File).Count
```

**期望**：`图片数: 50`。不是 50 就停下报告。

---

### 步骤 1：特征提取 + 匹配 + 稀疏重建

```powershell
colmap feature_extractor --database_path db.db --image_path images --ImageReader.camera_model SIMPLE_RADIAL --ImageReader.single_camera 1
colmap exhaustive_matcher --database_path db.db
colmap mapper --database_path db.db --image_path images --output_path sparse
```

**验证（关键）**：模型里记录的图像名必须是 `img_*.png`：

```powershell
colmap model_converter --input_path sparse\0 --output_path model_txt --output_type TXT
Select-String -Path model_txt\images.txt -Pattern "img_" | Select-Object -First 2
```

- 看到 `img_000.png` → ✅ 继续
- 看到 `frame_...` 或没有输出 → ❌ 停下报告（说明 images 目录内容不对）

---

### 步骤 2：去畸变

```powershell
colmap image_undistorter --image_path images --input_path sparse\0 --output_path dense --output_type COLMAP
$n = (Get-ChildItem dense\images -File).Count
"dense\images: $n"
if ($n -ne 50) { Write-Host "!! 数量不对，停下" -ForegroundColor Red; return }
```

**期望**：`dense\images: 50`。
出现 `Cannot read image at path` 就是名字又不匹配，停下报告。

---

### 步骤 3：稠密重建（必须跑两次）

```powershell
colmap patch_match_stereo --workspace_path dense --workspace_format COLMAP --PatchMatchStereo.geom_consistency false
"depth_maps: " + (Get-ChildItem dense\stereo\depth_maps -File).Count
```

**期望**：`depth_maps: 100`（50 张 × 深度 + 法线各一个文件）。
如果是 0，说明 CUDA 那步失败了，把 `patch_match_stereo` 的**前 30 行输出**贴出来。

```powershell
colmap patch_match_stereo --workspace_path dense --workspace_format COLMAP --PatchMatchStereo.geom_consistency true
"consistency: " + (Get-ChildItem dense\stereo\consistency_graphs -File).Count
```

第二次是必须的——COLMAP 的融合要求"最后一次 patch match 必须开启几何一致性过滤"。

---

### 步骤 4：融合 + 网格

```powershell
colmap stereo_fusion --workspace_path dense --workspace_format COLMAP --input_type geometric --output_path dense\fused.ply
"fused.ply: " + [math]::Round((Get-Item dense\fused.ply).Length/1MB,1) + " MB"

colmap poisson_mesher --input_path dense\fused.ply --output_path dense\meshed.ply
"meshed.ply: " + [math]::Round((Get-Item dense\meshed.ply).Length/1MB,1) + " MB"
```

**成功标准**：

| 文件 | 期望大小 |
|---|---|
| `dense\fused.ply` | **几十 MB**（不是 0，也不是几 KB） |
| `dense\meshed.ply` | **几 MB** |

如果 `fused.ply` 还是 0 MB，说明步骤 3 的深度图是空的，停下报告——**不要再往下跑泊松**，那只会在空文件上报 `Solver depth should not exceed maximum depth`。

---

## 四、失败时的排查顺序

1. **`dense\images` 不是 50** → 模型与图片名字不匹配，回到步骤 1 的验证
2. **`depth_maps` 是 0** → CUDA 问题。检查 `colmap -h` 是否列出 CUDA 相关参数；贴出 `patch_match_stereo` 的输出开头
3. **显存不足（out of memory）** → 加参数 `--PatchMatchStereo.max_image_size 1600` 重跑步骤 3
4. **`fused.ply` 为 0 但 depth_maps 有文件** → 关掉 `--input_type geometric`，改用 `--input_type photometric` 试一次

---

## 五、交付物

跑成功后，把这两个文件拷回开发机的 `D:\DIP_projects\data\meshes\`：

```
dense\fused.ply     稠密点云（必定产出）
dense\meshed.ply    三角网格（泊松）
```

然后报告：

- `fused.ply` 和 `meshed.ply` 的实际大小
- 各步骤的耗时
- 有没有出现警告

---

## 六、约束

- **不要修改** `images\` 里的文件、不要重命名、不要重新抽帧
- **不要**执行 `dense\run-colmap-geometric.sh`（那是 Linux 脚本）
- 所有命令在 `C:\Users\yeemon\D\colmap_work` 下执行
- 每步验证不通过就停下报告，不要"猜着往下跑"——之前三次失败都是因为带病继续
