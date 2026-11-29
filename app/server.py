"""Web 演示服务: 特征点检测 / 匹配 / RANSAC / 单应配准。

只依赖标准库 + OpenCV, 不引入 FastAPI, 好处是零额外安装、拷到哪台机器都能跑。

路由:
    GET  /                     前端页面
    GET  /static/<file>        静态资源
    GET  /api/sequences        可用数据集序列
    GET  /api/frame            取某一帧(缩略图/原图)
    POST /api/process          两张图配准
    POST /api/camera           实时帧配准(与参考图)

启动: python -m app.server --port 8000
"""
from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import cv2
import numpy as np

from dip import features, homography, match, register, viz
from dip import recon as recon_mod
from dip import rgbd
from dip.run import pipeline
from dip.tum import TUMSequence

ROOT = Path(__file__).resolve().parents[1]
STATIC = Path(__file__).resolve().parent / "static"
DATA = ROOT / "data" / "tum"

_SEQ_CACHE: dict[str, TUMSequence] = {}
_REF_CACHE: dict[str, dict] = {}
_RECON_CACHE: dict[tuple, dict] = {}
_LOCK = threading.Lock()


# --------------------------------------------------------------------------- #
# 编解码
# --------------------------------------------------------------------------- #
def decode_dataurl(s: str) -> np.ndarray | None:
    if not s:
        return None
    if "," in s:
        s = s.split(",", 1)[1]
    try:
        buf = np.frombuffer(base64.b64decode(s), np.uint8)
    except Exception:
        return None
    return cv2.imdecode(buf, cv2.IMREAD_COLOR)


def encode_jpg(img: np.ndarray, quality: int = 85) -> str:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        return ""
    return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode()


def get_seq(name: str) -> TUMSequence:
    with _LOCK:
        if name not in _SEQ_CACHE:
            _SEQ_CACHE[name] = TUMSequence(DATA / name)
        return _SEQ_CACHE[name]


def resize_max(img: np.ndarray, max_w: int) -> np.ndarray:
    if max_w and img.shape[1] > max_w:
        s = max_w / img.shape[1]
        img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    return img


# --------------------------------------------------------------------------- #
# 处理
# --------------------------------------------------------------------------- #
def stats_from(est, ms, t) -> dict:
    return {
        "matches": len(ms),
        "inliers": int(est.n_inliers),
        "inlier_ratio": round(float(est.inlier_ratio), 4),
        "rms": None if not np.isfinite(est.rms) else round(float(est.rms), 3),
        "iters": int(est.n_iters),
        "ok": bool(est.ok),
        "reason": est.reason,
        "time": {k: round(v, 1) for k, v in t.items()},
    }


def render_result(a: np.ndarray, b: np.ndarray, r: dict, p: dict) -> dict:
    ra, rb, ms, est = r["res_a"], r["res_b"], r["matches"], r["est"]
    H = est.model if est.ok else None
    H3 = None
    if H is not None:
        H3 = np.vstack([H, [0.0, 0.0, 1.0]]) if np.asarray(H).shape == (2, 3) else np.asarray(H)

    kp_a = viz.draw_keypoints(viz.to_gray3(a), ra.points, ra.response)
    kp_b = viz.draw_keypoints(viz.to_gray3(b), rb.points, rb.response)
    raw = viz.match_canvas(a, b, ms.src_pts, ms.dst_pts, None, max_lines=int(p.get("max_lines", 60)))
    masked = viz.match_canvas(a, b, ms.src_pts, ms.dst_pts, est.mask, max_lines=int(p.get("max_lines", 60)))

    out = {
        "kp_a": encode_jpg(kp_a, 82),
        "kp_b": encode_jpg(kp_b, 82),
        "matches": encode_jpg(raw, 82),
        "matches_ransac": encode_jpg(masked, 82),
        "registered": "",
        "before_after": "",
        "panel": "",
        "stats": stats_from(est, ms, r["time"]),
    }
    out["stats"]["kp_a"] = len(ra)
    out["stats"]["kp_b"] = len(rb)

    rows = []
    if H3 is not None:
        warped = register.warp_b_to_a(b, H3, a.shape[:2])
        ov, cov = register.overlap(a, warped)
        ncc_v = register.ncc(features.to_gray(a), features.to_gray(warped), ov)
        chk = register.checker_overlay(a, warped, 32)
        alpha = register.alpha_overlay(a, warped, 0.5)
        corners = register.warp_corners(H3, b.shape[:2])
        t1 = viz._banner(viz.draw_quad(chk, corners), "棋盘格叠加")
        t2 = viz._banner(viz.draw_quad(alpha, corners), "半透明叠加 + B 边界")
        reg = viz.stack_h([t1, t2])
        out["registered"] = encode_jpg(reg, 82)
        out["stats"].update({"coverage": round(float(cov), 4),
                             "ncc": None if not np.isfinite(ncc_v) else round(float(ncc_v), 4)})
        kp_row = viz.stack_h([viz._banner(kp_a, f"A 关键点 {len(ra)}"),
                              viz._banner(kp_b, f"B 关键点 {len(rb)}")])
        rows += [kp_row,
                 viz._banner(raw, f"初始匹配 {len(ms)} 对"),
                 viz._banner(masked, f"RANSAC 内点 {est.n_inliers} / {len(ms)}"),
                 reg]

        if r["H_all"] is not None:
            Ha = r["H_all"]
            Ha3 = np.vstack([Ha, [0.0, 0.0, 1.0]]) if np.asarray(Ha).shape == (2, 3) else Ha
            wb_ = register.warp_b_to_a(b, Ha3, a.shape[:2])
            ovb, _ = register.overlap(a, wb_)
            ncc_b = register.ncc(features.to_gray(a), features.to_gray(wb_), ovb)
            b1 = viz._banner(viz.draw_quad(wb_, corners, color=(0, 0, 255)),
                             f"剔除前(全部点最小二乘) NCC={ncc_b:.3f}")
            b2 = viz._banner(viz.draw_quad(warped, corners),
                             f"剔除后(RANSAC 重估) NCC={ncc_v:.3f}")
            ba = viz.stack_h([b1, b2])
            out["before_after"] = encode_jpg(ba, 82)
            out["stats"]["ncc_before"] = None if not np.isfinite(ncc_b) else round(float(ncc_b), 4)
            rows += [ba]
    else:
        fail = viz._banner(viz.to_gray3(b), f"配准失败: {est.reason or '未得到有效变换'}")
        out["registered"] = encode_jpg(fail, 82)
        rows += [viz._banner(kp_a, "A 关键点"), viz._banner(kp_b, "B 关键点"),
                 viz._banner(raw, f"初始匹配 {len(ms)} 对"), fail]

    if rows and p.get("want_panel"):
        w = min(max(x.shape[1] for x in rows), 1200)
        panel = viz.stack_v([viz.fit_width(x, w) for x in rows])
        out["panel"] = encode_jpg(panel, 78)
    return out


def do_process(a: np.ndarray, b: np.ndarray, p: dict) -> dict:
    mw = int(p.get("max_width", 640))
    a, b = resize_max(a, mw), resize_max(b, mw)
    t0 = time.perf_counter()
    r = pipeline(a, b, p.get("detector", "sift"), p.get("model", "homography"),
                 float(p.get("ratio", 0.75)), float(p.get("thresh", 3.0)), int(p.get("seed", 0)))
    total = (time.perf_counter() - t0) * 1e3
    out = render_result(a, b, r, p)
    out["stats"]["total_ms"] = round(total, 1)
    out["stats"]["size"] = [int(a.shape[1]), int(a.shape[0])]
    return out


def do_camera(frame: np.ndarray, ref: dict, p: dict) -> dict:
    """实时: 与参考图匹配, 把参考图按单应贴到当前视角(AR 叠加)。"""
    t0 = time.perf_counter()
    a = ref["image"]          # 参考图 A
    b = resize_max(frame, int(p.get("max_width", 480)))

    t1 = time.perf_counter()
    rb = features.detect(p.get("detector", "sift"), features.to_gray(b))
    t_det = (time.perf_counter() - t1) * 1e3

    t1 = time.perf_counter()
    ms = match.match_pair(ref["res"], rb, ratio=float(p.get("ratio", 0.75)), mutual=True)
    est = homography.ransac(ms.src_pts, ms.dst_pts, p.get("model", "homography"),
                            thresh=float(p.get("thresh", 3.0)), seed=0)
    t_geo = (time.perf_counter() - t1) * 1e3

    vis = b.copy()
    if est.ok:
        H = np.asarray(est.model)
        H3 = np.vstack([H, [0.0, 0.0, 1.0]]) if H.shape == (2, 3) else H
        Hinv = np.linalg.inv(H3)                      # 参考图坐标 -> 当前帧坐标
        ar = register.warp_b_to_a(a, Hinv, b.shape[:2])
        vis = register.alpha_overlay(vis, ar, 0.55)
        vis = viz.draw_quad(vis, register.warp_corners(H3, a.shape[:2]), color=(0, 255, 255))

    vis = viz.draw_keypoints(vis, rb.points, rb.response, radius=2, max_pts=300)
    # 状态与指标由界面上的指标条展示, 画面里不再重复写文字
    # 对应关系可视化: 左参考图 / 右实时帧, 绿=内点 红=外点。
    # 这张图比主画面贵得多, 由前端控制刷新频率(隔几帧一次)。
    matches_img = ""
    if p.get("want_matches", True):
        pair_vis = viz.match_canvas(a, b, ms.src_pts, ms.dst_pts, est.mask,
                                    max_lines=60, width_each=460)
        matches_img = encode_jpg(pair_vis, 76)
    return {
        "image": encode_jpg(vis, 82),
        "matches": matches_img,
        "stats": stats_from(est, ms, {"detect_ms": t_det, "match_ms": t_geo, "ransac_ms": 0.0,
                                      "total_ms": (time.perf_counter() - t0) * 1e3}),
    }


def build_ref(payload: dict, p: dict) -> dict:
    """构造/复用参考图的特征(缓存, 避免每帧重算)。

    前端传来的 ref 有两种形态: 数据集帧是 {type:'dataset', seq, idx}, 上传的图是 dataURL 字符串。
    这里统一成字典, 否则会在 .get() 上抛 AttributeError。
    """
    src = payload.get("ref")
    if isinstance(src, str):
        src = {"type": "image", "data": src}
    elif not isinstance(src, dict):
        src = {}
    if src.get("type") == "dataset":
        key = f"ds:{src.get('seq')}:{src.get('idx')}"
    else:
        key = f"img:{hash(src.get('data', ''))}"
    with _LOCK:
        hit = _REF_CACHE.get(key)
    if hit and hit.get("detector") == p.get("detector", "sift") and hit.get("max_width") == int(p.get("max_width", 480)):
        return hit

    if src.get("type") == "dataset":
        seq = get_seq(src["seq"])
        img = seq.load(int(src.get("idx", 0)))
    else:
        img = decode_dataurl(src.get("data", ""))
    if img is None:
        raise ValueError("参考图无效")
    img = resize_max(img, int(p.get("max_width", 480)))
    ref = {
        "image": img,
        "res": features.detect(p.get("detector", "sift"), features.to_gray(img)),
        "detector": p.get("detector", "sift"),
        "max_width": int(p.get("max_width", 480)),
    }
    with _LOCK:
        _REF_CACHE[key] = ref
        if len(_REF_CACHE) > 8:
            for k in list(_REF_CACHE)[:4]:
                _REF_CACHE.pop(k, None)
    return ref


def do_recon(payload: dict) -> dict:
    """执行 RGB-D 重建, 返回给浏览器的点云(居中且归一化)与统计。结果按参数缓存。"""
    name = str(payload.get("seq", "fr1_desk"))
    count = int(payload.get("count", 40))
    stride = int(payload.get("stride", 2))
    voxel = float(payload.get("voxel", 0.006))
    max_depth = float(payload.get("max_depth", 2.2))
    key = (name, count, stride, voxel, max_depth)

    with _LOCK:
        hit = _RECON_CACHE.get(key)
    if hit is not None:
        return hit

    seq = get_seq(name)
    t0 = time.perf_counter()
    res = recon_mod.reconstruct(seq, count=count, stride=stride, voxel=voxel, max_depth=max_depth)
    pts, cols = recon_mod.subsample(res.points, res.colors, max_n=180000)

    c = pts.mean(axis=0)
    r = float(np.percentile(np.linalg.norm(pts - c, axis=1), 90)) or 1.0
    # 用固定尺度(1.2 m)归一化, 而不是按当前点云半径 —— 否则帧数一多, 覆盖面变大,
    # 画面被自动缩小, 看起来就"越重建越糊"。场景特别大时才退回自适应。
    scale = 1.2 if r < 2.0 else r
    norm = ((pts - c) / scale).astype(np.float32)

    # 同视角对照图: 重建点云从第 0 帧的视角渲染, 与原图并排
    K = res.K if res.K is not None else rgbd.intrinsics_for(seq.name)
    base = rgbd.render_points(res.points, res.colors, K, np.eye(3), np.zeros(3), size=(640, 480), radius=1)
    comp = viz.stack_h([viz._banner(res.frames[0]["img"], "原始帧", size=18),
                        viz._banner(base, "重建点云(同视角渲染)", size=18)], gap=6)
    comp = resize_max(comp, 1100)

    out = {
        "xyz": base64.b64encode(norm.tobytes()).decode(),
        "rgb": base64.b64encode(np.ascontiguousarray(cols).tobytes()).decode(),
        "n": int(len(norm)),
        "radius_m": round(r, 3),
        "scale_m": round(scale, 3),
        "center": [round(float(v), 3) for v in c],
        "identity": encode_jpg(comp, 82),
        "stats": {**res.stats,
                  "seq": name,
                  "elapsed_s": round(time.perf_counter() - t0, 1)},
    }
    with _LOCK:
        _RECON_CACHE[key] = out
        if len(_RECON_CACHE) > 4:
            for k in list(_RECON_CACHE)[:2]:
                _RECON_CACHE.pop(k, None)
    return out


MESH_DIR = ROOT / "data" / "meshes"
_MESH_CACHE: dict[tuple, dict] = {}


def list_meshes() -> list[dict]:
    """列出 data/meshes 下的 PLY 文件。"""
    out = []
    if MESH_DIR.exists():
        for p in sorted(MESH_DIR.glob("*.ply")):
            st = p.stat()
            out.append({"name": p.name, "size_mb": round(st.st_size / 1e6, 1),
                        "mtime": int(st.st_mtime)})
    return out


def mesh_payload(name: str) -> dict:
    """读取 PLY 并打包给浏览器（居中 + 归一化）。"""
    from dip import plyio

    path = (MESH_DIR / name).resolve()
    if not path.is_file() or MESH_DIR.resolve() not in path.parents:
        raise ValueError("文件不存在")
    key = (name, int(path.stat().st_mtime), path.stat().st_size)
    with _LOCK:
        hit = _MESH_CACHE.get(key)
    if hit is not None:
        return hit

    d = plyio.read_ply(path)
    V = d["vertices"]
    C = d["colors"]
    N = d["normals"]
    F = d["faces"]

    # 点云（无面片）常有少量离群点，会把包围盒撑大、导致显示极小。
    # 用中位数做中心、90 分位距离做尺度，并剔掉 2.5 倍以外的点。
    keep = np.ones(len(V), bool)
    if F is None and len(V) > 100:
        c0 = np.median(V, axis=0)
        d0 = np.linalg.norm(V - c0, axis=1)
        r0 = float(np.percentile(d0, 90)) or 1.0
        keep = d0 <= 2.5 * r0
        V, C, N = V[keep], (C[keep] if C is not None else None), (N[keep] if N is not None else None)

    c = V.mean(axis=0)
    r = float(np.percentile(np.linalg.norm(V - c, axis=1), 90)) or 1.0
    Vn = ((V - c) / r).astype(np.float32)

    out = {
        "name": name,
        "n_vertices": int(len(Vn)),
        "n_faces": int(len(F)) if F is not None else 0,
        "positions": base64.b64encode(Vn.tobytes()).decode(),
        "colors": base64.b64encode(C.tobytes()).decode() if C is not None else "",
        "normals": base64.b64encode(N.tobytes()).decode() if N is not None else "",
        "indices": base64.b64encode(F.astype(np.uint32).tobytes()).decode() if F is not None else "",
        "radius_m": round(r, 3),
        "trimmed": int((~keep).sum()),
        "size_mb": round(path.stat().st_size / 1e6, 1),
    }
    with _LOCK:
        _MESH_CACHE[key] = out
        if len(_MESH_CACHE) > 4:
            for k in list(_MESH_CACHE)[:2]:
                _MESH_CACHE.pop(k, None)
    return out


def recon_sequences() -> list[dict]:
    """列出有深度数据的序列(只有这些能重建)。"""
    out = []
    if DATA.exists():
        for d in sorted(DATA.iterdir()):
            if not (d / "rgb").is_dir():
                continue
            dep = d / "depth.txt"
            if not dep.exists():
                continue
            n_rgb = len(list((d / "rgb").glob("*.png")))
            n_dep = len(list((d / "depth").glob("*.png"))) if (d / "depth").is_dir() else 0
            out.append({"name": d.name, "frames": min(n_rgb, n_dep), "depth": n_dep})
    return out


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #
class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "DIPDemo/1.0"

    def log_message(self, fmt, *args):
        if "/api/" in str(args[0]) if args else False:
            return
        print(f"[web] {self.address_string()} {fmt % args}")

    # ---------- 工具 ----------
    def _send(self, code: int, body: bytes, ctype: str = "application/json; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code: int = 200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(n) if n else b"{}"
        return json.loads(raw.decode("utf-8") or "{}")

    # ---------- 路由 ----------
    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            if u.path in ("/", "/index.html"):
                return self._file(STATIC / "index.html")
            if u.path.startswith("/static/"):
                return self._file(STATIC / u.path[len("/static/"):])
            if u.path == "/api/sequences":
                return self._json({"sequences": self._sequences()})
            if u.path == "/api/recon/sequences":
                return self._json({"sequences": recon_sequences()})
            if u.path == "/api/meshes":
                return self._json({"meshes": list_meshes()})
            if u.path == "/api/mesh":
                name = q.get("name", [""])[0]
                if not name:
                    return self._json({"error": "缺少 name"}, 400)
                try:
                    return self._json(mesh_payload(name))
                except Exception as e:
                    return self._json({"error": f"{type(e).__name__}: {e}"}, 400)
            if u.path == "/api/frame":
                seq = get_seq(q.get("seq", ["fr1_desk"])[0])
                idx = max(0, min(int(q.get("idx", ["0"])[0]), len(seq) - 1))
                img = seq.load(idx)
                w = int(q.get("w", ["640"])[0])
                if w:
                    img = resize_max(img, w)
                ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])
                return self._send(200, buf.tobytes(), "image/jpeg")
            return self._send(404, b"not found", "text/plain; charset=utf-8")
        except Exception as e:
            traceback.print_exc()
            return self._json({"error": f"{type(e).__name__}: {e}"}, 500)

    def do_POST(self):
        u = urlparse(self.path)
        try:
            payload = self._body()
            if u.path == "/api/process":
                a = decode_dataurl(payload.get("a", ""))
                b = decode_dataurl(payload.get("b", ""))
                if a is None or b is None:
                    return self._json({"error": "请先提供两张图像"}, 400)
                return self._json(do_process(a, b, payload.get("params", {})))
            if u.path == "/api/camera":
                frame = decode_dataurl(payload.get("frame", ""))
                if frame is None:
                    return self._json({"error": "帧为空"}, 400)
                p = payload.get("params", {})
                ref = build_ref(payload, p)
                return self._json(do_camera(frame, ref, p))
            if u.path == "/api/recon":
                return self._json(do_recon(payload))
            return self._send(404, b"not found", "text/plain; charset=utf-8")
        except Exception as e:
            traceback.print_exc()
            return self._json({"error": f"{type(e).__name__}: {e}"}, 500)

    def _file(self, path: Path):
        if not path.exists() or not path.is_file():
            return self._send(404, b"not found", "text/plain; charset=utf-8")
        ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        return self._send(200, path.read_bytes(), ctype)

    def _sequences(self) -> list[dict]:
        out = []
        if DATA.exists():
            for d in sorted(DATA.iterdir()):
                if (d / "rgb").is_dir():
                    n = len(list((d / "rgb").glob("*.png")))
                    if n:
                        out.append({"name": d.name, "frames": n})
        return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args(argv)

    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"[web] http://{args.host}:{args.port}  (Ctrl+C 退出)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n[web] bye")
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
