"""PLY 读写（ASCII / binary_little_endian）。

只覆盖我们实际会遇到的子集：
    - 顶点属性：x/y/z、可选的 nx/ny/nz、red/green/blue（uchar 或 float）
    - 面：property list <count_type> <index_type> vertex_indices（通常是 uchar + int）

COLMAP 的 fused.ply 只有顶点（点云），poisson_mesher 的 meshed.ply 带面。
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

_TYPES = {
    "char": "i1", "int8": "i1", "uchar": "u1", "uint8": "u1",
    "short": "i2", "int16": "i2", "ushort": "u2", "uint16": "u2",
    "int": "i4", "int32": "i4", "uint": "u4", "uint32": "u4",
    "float": "f4", "float32": "f4", "double": "f8", "float64": "f8",
}


def read_ply(path: str | Path) -> dict:
    """返回 {vertices, colors, normals, faces}，缺失的字段为 None。"""
    path = Path(path)
    if path.stat().st_size == 0:
        raise ValueError("PLY 文件为空（0 字节）")
    with open(path, "rb") as f:
        if f.readline().strip() != b"ply":
            raise ValueError("不是 PLY 文件")
        fmt = None
        elements: list[dict] = []
        cur = None
        while True:
            line = f.readline()
            if not line:
                raise ValueError("PLY 头部不完整")
            parts = line.strip().split()
            if not parts:
                continue
            key = parts[0].decode("ascii", "ignore")
            if key == "format":
                fmt = parts[1].decode()
            elif key == "element":
                cur = {"name": parts[1].decode(), "count": int(parts[2]), "props": []}
                elements.append(cur)
            elif key == "property" and cur is not None:
                if parts[1] == b"list":
                    cur["props"].append(("list", parts[2].decode(), parts[3].decode(), parts[4].decode()))
                else:
                    cur["props"].append(("scalar", parts[1].decode(), parts[2].decode()))
            elif key == "end_header":
                break

        body = f.read()

    v_el = next((e for e in elements if e["name"] == "vertex"), None)
    f_el = next((e for e in elements if e["name"] == "face"), None)
    if v_el is None or v_el["count"] == 0:
        raise ValueError("PLY 里没有顶点（可能重建失败，文件是空的）")

    if fmt == "ascii":
        return _read_ascii(body, v_el, f_el)
    if fmt in ("binary_little_endian", "binary_big_endian"):
        return _read_binary(body, v_el, f_el, "<" if fmt == "binary_little_endian" else ">")
    raise ValueError(f"不支持的 PLY 格式: {fmt}")


def _read_ascii(body: bytes, v_el, f_el) -> dict:
    text = body.decode("ascii", "ignore").strip().splitlines()
    names = [p[2] for p in v_el["props"] if p[0] == "scalar"]
    vrows = np.array([ln.split() for ln in text[: v_el["count"]]], dtype=np.float64)
    vmap = {n: i for i, n in enumerate(names)}

    def col(name):
        return vrows[:, vmap[name]] if name in vmap else None

    faces = None
    if f_el is not None:
        frows = text[v_el["count"]: v_el["count"] + f_el["count"]]
        tris = []
        for ln in frows:
            vals = ln.split()
            n = int(float(vals[0]))
            idx = [int(float(v)) for v in vals[1:1 + n]]
            for k in range(1, len(idx) - 1):          # 多边形拆成三角形
                tris.append([idx[0], idx[k], idx[k + 1]])
        faces = np.array(tris, dtype=np.uint32) if tris else None

    return _pack(col("x"), col("y"), col("z"), col("nx"), col("ny"), col("nz"),
                 col("red"), col("green"), col("blue"), faces)


def _read_binary(body: bytes, v_el, f_el, endian: str) -> dict:
    vprops = v_el["props"]
    dtype = []
    for p in vprops:
        if p[0] != "scalar":
            continue
        dtype.append((p[2], endian + _TYPES[p[1]]))
    arr = np.frombuffer(body, dtype=np.dtype(dtype), count=v_el["count"])

    def col(name):
        return arr[name] if name in arr.dtype.names else None

    faces = None
    if f_el is not None:
        offset = arr.nbytes
        fprops = f_el["props"]
        list_prop = next((p for p in fprops if p[0] == "list"), None)
        if list_prop is not None:
            _, ctype, itype, _ = list_prop
            cb = np.dtype(endian + _TYPES[ctype]).itemsize
            ib = np.dtype(endian + _TYPES[itype]).itemsize
            # 三角形网格是最常见的情况：count 恒为 3，可以整块解析
            face_dtype = np.dtype([("n", endian + _TYPES[ctype]), ("v", endian + _TYPES[itype], (3,))])
            need = face_dtype.itemsize * f_el["count"]
            if (cb + 3 * ib) * f_el["count"] == need:
                farr = np.frombuffer(body, dtype=face_dtype, count=f_el["count"], offset=offset)
                if np.all(farr["n"] == 3):
                    faces = farr["v"].astype(np.uint32)
            if faces is None:   # 兜底：逐个面解析
                pos, tris = offset, []
                for _ in range(f_el["count"]):
                    n = int(np.frombuffer(body, dtype=endian + _TYPES[ctype], count=1, offset=pos)[0])
                    pos += cb
                    idx = np.frombuffer(body, dtype=endian + _TYPES[itype], count=n, offset=pos)
                    pos += n * ib
                    for k in range(1, n - 1):
                        tris.append([idx[0], idx[k], idx[k + 1]])
                faces = np.array(tris, dtype=np.uint32) if tris else None

    return _pack(col("x"), col("y"), col("z"), col("nx"), col("ny"), col("nz"),
                 col("red"), col("green"), col("blue"), faces)


def _pack(x, y, z, nx, ny, nz, r, g, b, faces) -> dict:
    if x is None or y is None or z is None:
        raise ValueError("PLY 顶点缺少坐标")
    verts = np.stack([x, y, z], axis=1).astype(np.float32)
    normals = np.stack([nx, ny, nz], axis=1).astype(np.float32) if (nx is not None and ny is not None and nz is not None) else None
    if r is not None and g is not None and b is not None:
        rgb = np.stack([r, g, b], axis=1)
        if rgb.dtype != np.uint8:                 # float 0-1 或 0-255
            rgb = rgb * 255.0 if rgb.max() <= 1.0 else rgb
        colors = np.clip(rgb, 0, 255).astype(np.uint8)
    else:
        colors = None
    return {"vertices": verts, "colors": colors, "normals": normals, "faces": faces}


def write_ply(path: str | Path, vertices: np.ndarray, colors: np.ndarray | None = None,
              faces: np.ndarray | None = None, normals: np.ndarray | None = None) -> None:
    """写二进制 PLY（便于把我们的重建结果导出给 COLMAP / MeshLab / 查看器）。"""
    V = np.asarray(vertices, np.float32)
    n = len(V)
    has_c = colors is not None
    has_n = normals is not None
    has_f = faces is not None and len(faces) > 0

    header = ["ply", "format binary_little_endian 1.0", f"element vertex {n}",
              "property float x", "property float y", "property float z"]
    if has_n:
        header += ["property float nx", "property float ny", "property float nz"]
    if has_c:
        header += ["property uchar red", "property uchar green", "property uchar blue"]
    if has_f:
        header += [f"element face {len(faces)}", "property list uchar int vertex_indices"]
    header.append("end_header")

    with open(path, "wb") as f:
        f.write(("\n".join(header) + "\n").encode("ascii"))
        dtype = [("x", "<f4"), ("y", "<f4"), ("z", "<f4")]
        if has_n:
            dtype += [("nx", "<f4"), ("ny", "<f4"), ("nz", "<f4")]
        if has_c:
            dtype += [("r", "u1"), ("g", "u1"), ("b", "u1")]
        arr = np.zeros(n, dtype=dtype)
        arr["x"], arr["y"], arr["z"] = V[:, 0], V[:, 1], V[:, 2]
        if has_n:
            arr["nx"], arr["ny"], arr["nz"] = normals[:, 0], normals[:, 1], normals[:, 2]
        if has_c:
            arr["r"], arr["g"], arr["b"] = colors[:, 0], colors[:, 1], colors[:, 2]
        f.write(arr.tobytes())
        if has_f:
            fa = np.zeros(len(faces), dtype=[("n", "u1"), ("v", "<i4", (3,))])
            fa["n"] = 3
            fa["v"] = np.asarray(faces, np.int32)
            f.write(fa.tobytes())
