# 交给 N 卡机器的指令（手机物体 · 第二次）

> 承接 `docs/交给N卡机器的工作指令.md`。上一轮跑的是 TUM 房间序列，这一轮跑**手机拍的物体**。
> 建议开一个**全新目录**，避免和上一轮的工作区混在一起（上次踩过脏目录的坑）。

---

## 一、背景

手机拍了同一物体的两段视频（平视环绕 + 俯视环绕），开发机已经：

- 抽帧 100 张（1280×720）
- 稀疏重建完成：**100/100 全部注册**，15,171 个 3D 点，重投影 0.76 px
- 打包成 `handoff_model2.zip`（16.1 MB）

本机只需要跑 GPU 稠密这一步。

---

## 二、准备（全新目录）

```powershell
$W = "C:\Users\yeemon\D\colmap_obj"
New-Item -ItemType Directory -Force -Path "$W\sparse\0" | Out-Null
cd $W
```

把压缩包里的内容拷过去（或解压到临时目录后复制）：

```
handoff_model2\images\*      ->  C:\Users\yeemon\D\colmap_obj\images\
handoff_model2\sparse\0\*    ->  C:\Users\yeemon\D\colmap_obj\sparse\0\
```

**验证**：

```powershell
"images: " + (Get-ChildItem images -File).Count        # 必须是 100
"sparse: " + (Get-ChildItem sparse\0 -File).Count      # 应是 5
```

---

## 三、执行

### 步骤 1：去畸变

```powershell
colmap image_undistorter --image_path images --input_path sparse\0 --output_path dense --output_type COLMAP
$n = (Get-ChildItem dense\images -File).Count
"dense\images: $n"
if ($n -ne 100) { Write-Host "!! 不是 100，停下报告" -ForegroundColor Red; return }
```

出现 `Cannot read image at path` 且数量不对，就是模型里的文件名和 images 目录不一致——改用文末「兜底」自己重建稀疏。

### 步骤 2：稠密重建（跑两次）

```powershell
colmap patch_match_stereo --workspace_path dense --workspace_format COLMAP --PatchMatchStereo.geom_consistency false
"depth_maps: " + (Get-ChildItem dense\stereo\depth_maps -File).Count    # 应为 200（100 张 × 深度+法线）

colmap patch_match_stereo --workspace_path dense --workspace_format COLMAP --PatchMatchStereo.geom_consistency true
"consistency: " + (Get-ChildItem dense\stereo\consistency_graphs -File).Count
```

100 张 1280×720，预计 **5–10 分钟**。如果显存不足，加 `--PatchMatchStereo.max_image_size 1280`。

### 步骤 3：融合 + 网格

```powershell
colmap stereo_fusion --workspace_path dense --workspace_format COLMAP --input_type geometric --output_path dense\fused.ply
"fused.ply: " + [math]::Round((Get-Item dense\fused.ply).Length/1MB,1) + " MB"

colmap poisson_mesher --input_path dense\fused.ply --output_path dense\meshed.ply
"meshed.ply: " + [math]::Round((Get-Item dense\meshed.ply).Length/1MB,1) + " MB"
```

---

## 四、成功标准

| 文件 | 期望 |
|---|---|
| `dense\images` | 100 |
| `dense\stereo\depth_maps` | 200 |
| `dense\fused.ply` | **几十 MB**（物体特写 + 背景，点数会比房间序列少，但更密） |
| `dense\meshed.ply` | **几 MB** |

---

## 五、失败处理

| 现象 | 处理 |
|---|---|
| `dense\images` ≠ 100 | 模型与图片名不匹配 → 用文末兜底自己重建 |
| `depth_maps` 是 0 | CUDA 问题，贴出 `patch_match_stereo` 前 30 行 |
| 显存不足 | 加 `--PatchMatchStereo.max_image_size 1280` |
| `fused.ply` 是 0 但 depth_maps 有文件 | 把 `--input_type geometric` 换成 `photometric` 再试 |
| 泊松报 `Solver depth should not exceed maximum depth` | 说明 fused.ply 是空的，回到融合那步 |

---

## 六、兜底：自己重建稀疏

如果模型读不了，用这批图本机重建（开发机已验证 100/100 能注册）：

```powershell
cd C:\Users\yeemon\D\colmap_obj
Remove-Item dense,sparse,db.db,model_txt -Recurse -Force -ErrorAction SilentlyContinue

colmap feature_extractor --database_path db.db --image_path images --ImageReader.camera_model SIMPLE_RADIAL --ImageReader.single_camera 1
colmap exhaustive_matcher --database_path db.db
colmap mapper --database_path db.db --image_path images --output_path sparse

colmap model_converter --input_path sparse\0 --output_path model_txt --output_type TXT
Select-String -Path model_txt\images.txt -Pattern "jpg" | Select-Object -First 2
```

看到 `m2a_000.jpg` 这类名字即可继续。

---

## 七、交付

把这两个拷回开发机 `D:\DIP_projects\data\meshes\`（**建议改名以免覆盖房间序列的结果**）：

```
dense\fused.ply   ->  data\meshes\obj_fused.ply
dense\meshed.ply  ->  data\meshes\obj_meshed.ply
```

并报告：文件大小、patch_match 耗时、任何警告。
