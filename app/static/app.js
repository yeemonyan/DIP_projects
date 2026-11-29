/* 前端逻辑: 图片配准 + 实时摄像头 */

const $ = (s) => document.querySelector(s);
const $$ = (s) => Array.from(document.querySelectorAll(s));

const state = {
  a: null,          // 参考图 dataURL
  b: null,          // 待配准图 dataURL
  ref: null,        // 摄像头参考图 {type:'dataset', seq, idx} 或 dataURL
  panel: null,      // 最近一次报告图
  busy: false,
  camRunning: false,
  camBusy: false,
  simMode: false,
  simIdx: 0,
  frameNo: 0,
  fps: [],
};

/* ---------------- 基础工具 ---------------- */
function setStatus(text, kind = "") {
  const el = $("#status");
  el.textContent = text;
  el.className = "status " + kind;
}

function params() {
  return {
    detector: $("#detector").value,
    model: $("#model").value,
    ratio: parseFloat($("#ratio").value),
    thresh: parseFloat($("#thresh").value),
    max_width: parseInt($("#maxwidth").value, 10),
  };
}

function chips(items) {
  return items.map(([k, v, kind]) =>
    `<div class="chip ${kind || ""}"><span>${k}</span><b>${v}</b></div>`).join("");
}

async function postJSON(url, body) {
  const r = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await r.json().catch(() => ({ error: "响应解析失败" }));
  if (!r.ok) throw new Error(data.error || ("HTTP " + r.status));
  return data;
}

/* 把 URL 转成 dataURL(统一走 canvas, 顺带缩放) */
function toDataURL(url, maxW = 1280) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = () => {
      const s = Math.min(1, maxW / img.naturalWidth);
      const c = document.createElement("canvas");
      c.width = Math.round(img.naturalWidth * s);
      c.height = Math.round(img.naturalHeight * s);
      c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
      resolve({ data: c.toDataURL("image/jpeg", 0.92), w: c.width, h: c.height });
    };
    img.onerror = () => reject(new Error("图片加载失败"));
    img.src = url;
  });
}

function fileToDataURL(file, maxW = 1280) {
  return new Promise((resolve, reject) => {
    const fr = new FileReader();
    fr.onload = () => toDataURL(fr.result, maxW).then(resolve, reject);
    fr.onerror = () => reject(new Error("读取文件失败"));
    fr.readAsDataURL(file);
  });
}

/* ---------------- 槽位(图片 A/B/参考图) ---------------- */
const SLOTS = {
  a: { prev: "#prevA", info: "#infoA", key: "a", label: "A" },
  b: { prev: "#prevB", info: "#infoB", key: "b", label: "B" },
  ref: { prev: "#prevRef", info: "#camInfo", key: "ref", label: "参考图" },
};

function showSlot(slot, dataURL, meta) {
  const cfg = SLOTS[slot];
  const box = $(cfg.prev);
  box.innerHTML = "";
  const img = document.createElement("img");
  img.src = dataURL;
  box.appendChild(img);
  if (slot === "ref") {
    state.ref = dataURL;
  } else {
    state[cfg.key] = dataURL;
    $(cfg.info).textContent = meta || "";
  }
}

function clearSlot(slot) {
  const cfg = SLOTS[slot];
  $(cfg.prev).innerHTML = '<span class="hint">拖入图片 / 点击选择</span>';
  if (slot === "ref") state.ref = null; else state[cfg.key] = null;
}

/* ---------------- 标签页 ---------------- */
function switchTab(name) {
  $$(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  $$(".pane").forEach((p) => (p.hidden = p.id !== "tab-" + name));
  if (name === "mesh") initMeshViewer();
}

$$(".tab").forEach((btn) => { btn.onclick = () => switchTab(btn.dataset.tab); });

/* ---------------- 上传 ---------------- */
let pendingSlot = "a";
const fileInput = $("#fileInput");

$$("[data-upload]").forEach((btn) => {
  btn.onclick = () => { pendingSlot = btn.dataset.upload; fileInput.click(); };
});

fileInput.onchange = async () => {
  const f = fileInput.files && fileInput.files[0];
  if (!f) return;
  try {
    const { data, w, h } = await fileToDataURL(f);
    showSlot(pendingSlot, data, `${w}×${h}`);
    setStatus(`已载入 ${f.name}`);
  } catch (e) { setStatus(e.message, "err"); }
  fileInput.value = "";
};

/* 点击预览区也能选图; 支持拖拽 */
Object.entries(SLOTS).forEach(([slot, cfg]) => {
  const box = $(cfg.prev);
  box.onclick = () => { pendingSlot = slot; fileInput.click(); };
  box.addEventListener("dragover", (e) => { e.preventDefault(); box.classList.add("drag"); });
  box.addEventListener("dragleave", () => box.classList.remove("drag"));
  box.addEventListener("drop", async (e) => {
    e.preventDefault();
    box.classList.remove("drag");
    const f = e.dataTransfer.files && e.dataTransfer.files[0];
    if (!f) return;
    try {
      const { data, w, h } = await fileToDataURL(f);
      showSlot(slot, data, `${w}×${h}`);
      setStatus("");
    } catch (err) { setStatus(err.message, "err"); }
  });
});

/* ---------------- 数据集选择器 ---------------- */
let browseTarget = "a";
let seqList = [];

async function openModal(target) {
  browseTarget = target;
  $("#modal").hidden = false;
  if (!seqList.length) {
    const r = await fetch("/api/sequences");
    const d = await r.json();
    seqList = d.sequences || [];
    const sel = $("#dsSeq");
    sel.innerHTML = seqList.map((s) => `<option value="${s.name}">${s.name} (${s.frames} 帧)</option>`).join("");
  }
  loadThumbs();
}

$$("[data-browse]").forEach((btn) => { btn.onclick = () => openModal(btn.dataset.browse); });
$("#modalClose").onclick = () => ($("#modal").hidden = true);
$("#modal").addEventListener("click", (e) => { if (e.target.id === "modal") $("#modal").hidden = true; });

async function loadThumbs() {
  const seq = $("#dsSeq").value;
  const meta = seqList.find((s) => s.name === seq);
  $("#dsInfo").textContent = meta ? `共 ${meta.frames} 帧, 点击任意缩略图选用` : "";
  const n = meta ? Math.min(meta.frames, 12) : 0;
  const idxs = [];
  for (let i = 0; i < n; i++) idxs.push(Math.round((i * (meta.frames - 1)) / Math.max(n - 1, 1)));
  const wrap = $("#dsThumbs");
  wrap.innerHTML = idxs.map((i) =>
    `<button data-idx="${i}"><img loading="lazy" src="/api/frame?seq=${seq}&idx=${i}&w=220"><span>#${i}</span></button>`
  ).join("");
  wrap.querySelectorAll("button").forEach((b) => {
    b.onclick = async () => {
      const idx = parseInt(b.dataset.idx, 10);
      if (browseTarget === "ref") {
        state.ref = { type: "dataset", seq, idx };
        $("#prevRef").innerHTML = `<img src="/api/frame?seq=${seq}&idx=${idx}&w=640">`;
        $("#camInfo").textContent = `${seq} #${idx}`;
      } else {
        const { data, w, h } = await toDataURL(`/api/frame?seq=${seq}&idx=${idx}&w=1280`);
        showSlot(browseTarget, data, `${seq} #${idx} · ${w}×${h}`);
      }
      $("#modal").hidden = true;
      setStatus("");
    };
  });
}
$("#dsSeq").onchange = loadThumbs;

/* ---------------- 执行配准 ---------------- */
async function runPair() {
  if (state.busy) return;
  if (!state.a || !state.b) { setStatus("请先选择 A、B 两张图", "err"); return; }
  state.busy = true;
  setStatus("处理中…", "busy");
  const t0 = performance.now();
  try {
    const d = await postJSON("/api/process", { a: state.a, b: state.b, params: params() });
    applyResult(d);
    setStatus(`完成 · ${(performance.now() - t0).toFixed(0)} ms`);
  } catch (e) {
    setStatus(e.message, "err");
  } finally {
    state.busy = false;
  }
}

function setImg(sel, src) {
  const el = $(sel);
  if (src) el.src = src; else el.removeAttribute("src");
}

function applyResult(d) {
  const s = d.stats;
  setImg("#outKpA", d.kp_a);
  setImg("#outKpB", d.kp_b);
  setImg("#outMatch", d.matches);
  setImg("#outRansac", d.matches_ransac);
  setImg("#outReg", d.registered);
  setImg("#outBA", d.before_after);
  $("#capKp").textContent = `${s.kp_a ?? "—"} / ${s.kp_b ?? "—"}`;
  $("#capMatch").textContent = `${s.matches} 对`;
  $("#capRansac").textContent = `内点 ${s.inliers} · ${(s.inlier_ratio * 100).toFixed(1)}%`;
  $("#capReg").textContent = s.ncc != null ? `NCC ${s.ncc.toFixed(3)}` : "";
  $("#capBA").textContent = (s.ncc_before != null && s.ncc != null)
    ? `NCC ${s.ncc_before.toFixed(3)} → ${s.ncc.toFixed(3)}` : "";
  state.panel = d.panel || null;

  const items = [
    ["匹配", s.matches],
    ["内点", s.inliers, s.ok ? "ok" : "bad"],
    ["内点率", (s.inlier_ratio * 100).toFixed(1) + "%"],
    ["RMS", s.rms != null ? s.rms.toFixed(2) + "px" : "—"],
    ["NCC", s.ncc != null ? s.ncc.toFixed(3) : "—"],
    ["覆盖", s.coverage != null ? (s.coverage * 100).toFixed(0) + "%" : "—"],
    ["检测", (s.time.detect_ms || 0).toFixed(0) + "ms"],
    ["匹配+RANSAC", ((s.time.match_ms || 0) + (s.time.ransac_ms || 0)).toFixed(0) + "ms"],
  ];
  $("#statsPair").innerHTML = chips(items) +
    (s.ok ? "" : `<div class="chip bad"><span>失败</span><b>${s.reason || "未得到有效变换"}</b></div>`);
}

$("#runPair").onclick = runPair;

/* 滑杆即时显示, 松手才重算 */
["ratio", "thresh"].forEach((id) => {
  const el = $("#" + id);
  el.oninput = () => ($("#" + id + "Out").textContent = parseFloat(el.value).toFixed(2));
  el.onchange = () => { if (state.a && state.b) runPair(); };
});
$("#detector").onchange = () => { if (state.a && state.b) runPair(); };
$("#model").onchange = () => { if (state.a && state.b) runPair(); };

/* 导出报告图(单独请求, 因为拼图较慢) */
$("#exportPanel").onclick = async () => {
  if (!state.a || !state.b) { setStatus("先准备 A、B 两张图", "err"); return; }
  setStatus("正在生成报告图…", "busy");
  try {
    const p = params();
    p.want_panel = true;
    const d = await postJSON("/api/process", { a: state.a, b: state.b, params: p });
    if (!d.panel) throw new Error("未生成报告图");
    const a = document.createElement("a");
    a.href = d.panel;
    a.download = `配准报告_${Date.now()}.jpg`;
    a.click();
    setStatus("报告图已下载");
  } catch (e) {
    setStatus(e.message, "err");
  }
};

/* ---------------- 摄像头 ---------------- */
const video = $("#video");
const camCanvas = document.createElement("canvas");

function camParams() {
  const p = params();
  p.max_width = 640;   // 实时模式分辨率
  return p;
}

$("#camToggle").onclick = async () => {
  if (state.camRunning) { stopCam(); return; }
  if (!state.ref) {
    // 没选参考图时, 自动挑一张数据集首帧, 保证开箱可用
    if (seqList.length || true) {
      try {
        const r = await fetch("/api/sequences");
        const d = await r.json();
        const s = (d.sequences || [])[0];
        if (s) {
          state.ref = { type: "dataset", seq: s.name, idx: 0 };
          $("#prevRef").innerHTML = `<img src="/api/frame?seq=${s.name}&idx=0&w=640">`;
          $("#camInfo").textContent = `${s.name} #0`;
        }
      } catch (e) { /* 忽略 */ }
    }
  }
  state.simMode = $("#camSim").checked;
  try {
    if (!state.simMode) {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { width: { ideal: 640 }, height: { ideal: 480 } }, audio: false,
      });
      video.srcObject = stream;
      await video.play();
    }
    state.camRunning = true;
    $("#camToggle").textContent = "停止";
    $("#camSnap").disabled = false;
    $("#camInfo").textContent = "运行中";
    loopCamera();
  } catch (e) {
    setStatus("无法打开摄像头: " + e.message, "err");
  }
};

function stopCam() {
  state.camRunning = false;
  const s = video.srcObject;
  if (s) s.getTracks().forEach((t) => t.stop());
  video.srcObject = null;
  $("#camToggle").textContent = "启动摄像头";
  $("#camSnap").disabled = true;
  $("#camInfo").textContent = "已停止";
}

async function loopCamera() {
  if (!state.camRunning || state.camBusy) return;
  state.camBusy = true;
  const t0 = performance.now();
  try {
    let frame;
    if (state.simMode) {
      const idx = 10 + (state.simIdx++ % 40);   // 从第 10 帧起, 与参考图 #0 拉开距离
      const r = await fetch(`/api/frame?seq=fr1_desk&idx=${idx}&w=800`);
      const bmp = await createImageBitmap(await r.blob());
      const w = 640, h = Math.round((bmp.height / bmp.width) * w);
      camCanvas.width = w; camCanvas.height = h;
      camCanvas.getContext("2d").drawImage(bmp, 0, 0, w, h);
      frame = camCanvas.toDataURL("image/jpeg", 0.72);
    } else {
      if (!video.videoWidth) { state.camBusy = false; requestAnimationFrame(loopCamera); return; }
      const w = 640, h = Math.round((video.videoHeight / video.videoWidth) * w);
      camCanvas.width = w; camCanvas.height = h;
      camCanvas.getContext("2d").drawImage(video, 0, 0, w, h);
      frame = camCanvas.toDataURL("image/jpeg", 0.72);
    }
    const wantM = (state.frameNo++ % 4 === 0);
    const cp = camParams();
    cp.want_matches = wantM;
    const d = await postJSON("/api/camera", { frame, ref: state.ref, params: cp });
    $("#camOut").src = d.image;
    if (d.matches) $("#camMatch").src = d.matches;   // 每 4 帧刷新一次对应关系图
    $("#capCamMatch").textContent = `${d.stats.matches} 对 · 内点 ${d.stats.inliers}`;
    const s = d.stats;
    const dt = performance.now() - t0;
    state.fps.push(dt);
    if (state.fps.length > 12) state.fps.shift();
    const avg = state.fps.reduce((x, y) => x + y, 0) / state.fps.length;
    $("#statsCam").innerHTML = chips([
      ["状态", s.ok ? "已锁定" : "未识别", s.ok ? "ok" : "bad"],
      ["内点", s.inliers],
      ["内点率", (s.inlier_ratio * 100).toFixed(0) + "%"],
      ["耗时", dt.toFixed(0) + "ms"],
      ["帧率", (1000 / avg).toFixed(1) + " fps"],
    ]);
  } catch (e) {
    setStatus("实时处理失败: " + e.message, "err");
  } finally {
    state.camBusy = false;
    setTimeout(loopCamera, 20);
  }
}

$("#camSnap").onclick = async () => {
  if (!state.camRunning) return;
  const snap = $("#camOut").src;
  if (!snap) return;
  const a = document.createElement("a");
  a.href = snap;
  a.download = `实时抓拍_${Date.now()}.jpg`;
  a.click();
};

/* ---------------- 三维重建 ---------------- */
const canvas = $("#cloudCanvas");
const cctx = canvas.getContext("2d");
const view = { yaw: 0.55, pitch: 0.16, zoom: 1.05, dragging: false, spin: true, cloud: null, last: null, pointSize: 2, shade: true, R: null };

/* ---- 3x3 旋转矩阵工具（行主序）: 用累积旋转代替 yaw/pitch，避免极点和角度上限 ---- */
function rotX(t) { const c = Math.cos(t), s = Math.sin(t); return [1, 0, 0, 0, c, -s, 0, s, c]; }
function rotY(t) { const c = Math.cos(t), s = Math.sin(t); return [c, 0, s, 0, 1, 0, -s, 0, c]; }
function matMul3(a, b) {
  const o = new Array(9);
  for (let i = 0; i < 3; i++) {
    for (let j = 0; j < 3; j++) {
      o[i * 3 + j] = a[i * 3] * b[j] + a[i * 3 + 1] * b[3 + j] + a[i * 3 + 2] * b[6 + j];
    }
  }
  return o;
}
view.R = matMul3(rotX(view.pitch), rotY(view.yaw));

/* 点云"面片"刷: radius 决定每个点铺开多大, 相邻面片重叠就能把缝隙填上 */
const _splatCache = {};
function splatOffsets(r) {
  if (_splatCache[r]) return _splatCache[r];
  const out = [];
  const lim = r * r + r * 0.9;
  for (let dy = -r; dy <= r; dy++) {
    for (let dx = -r; dx <= r; dx++) {
      if (dx * dx + dy * dy <= lim) out.push(dx, dy);
    }
  }
  return (_splatCache[r] = out);
}
let imgData = null, zbuf = null, dirty = false;

(function initBuffers() {
  const W = canvas.width, H = canvas.height;
  imgData = cctx.createImageData(W, H);
  zbuf = new Float32Array(W * H);
})();

function b64ToBytes(b64) {
  const bin = atob(b64);
  const u8 = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
  return u8;
}

function drawCloud() {
  const cl = view.cloud;
  if (!cl) return;
  const W = canvas.width, H = canvas.height;
  const d = imgData.data;
  for (let i = 0; i < d.length; i += 4) { d[i] = 243; d[i + 1] = 244; d[i + 2] = 247; d[i + 3] = 255; }
  zbuf.fill(1e9);

  const R = view.R;
  const r0 = R[0], r1 = R[1], r2 = R[2], r3 = R[3], r4 = R[4], r5 = R[5], r6 = R[6], r7 = R[7], r8 = R[8];
  const f = 1.15 * Math.min(W, H) * view.zoom;
  const cx = W / 2, cyy = H / 2, n = cl.n, X = cl.xyz, C = cl.rgb;
  const offs = splatOffsets(view.pointSize);

  for (let i = 0; i < n; i++) {
    const x0 = X[3 * i], y0 = X[3 * i + 1], z0 = X[3 * i + 2];
    const x1 = r0 * x0 + r1 * y0 + r2 * z0;
    const y1 = r3 * x0 + r4 * y0 + r5 * z0;
    const z2 = r6 * x0 + r7 * y0 + r8 * z0;
    const zc = z2 + 2.6;
    if (zc <= 0.05) continue;
    const u = (cx + f * x1 / zc) | 0;
    const v = (cyy - f * y1 / zc) | 0;
    if (u < -8 || u >= W + 8 || v < -8 || v >= H + 8) continue;
    const cr = C[3 * i], cg = C[3 * i + 1], cb = C[3 * i + 2];
    // 圆形面片刷: 每个点按给定半径铺开, 相邻面片重叠即可消除"缝隙"
    for (let k = 0; k < offs.length; k += 2) {
      const uu = u + offs[k], vv = v + offs[k + 1];
      if (uu < 0 || uu >= W || vv < 0 || vv >= H) continue;
      const idx = vv * W + uu;
      if (zc < zbuf[idx]) {
        zbuf[idx] = zc;
        const o = idx * 4;
        d[o] = cr; d[o + 1] = cg; d[o + 2] = cb;
      }
    }
  }

  // 基于深度梯度的简易光照: 由 z-buffer 求局部法线, 与固定光源做漫反射,
  // 让拼接的面片读起来像一个有起伏的实体, 而不是一堆色块。
  if (view.shade) {
    const lx = -0.42, ly = -0.52, lz = 0.74;
    const K = 90 / Math.max(1, view.zoom);
    for (let y = 1; y < H - 1; y++) {
      const row = y * W;
      for (let x = 1; x < W - 1; x++) {
        const i = row + x;
        const z = zbuf[i];
        if (z >= 1e8) continue;
        const zx = zbuf[i + 1], zy = zbuf[i + W];
        if (zx >= 1e8 || zy >= 1e8) continue;
        let nx = (zx - z) * K, ny = (zy - z) * K;
        const inv = 1 / Math.sqrt(nx * nx + ny * ny + 1);
        const diff = Math.max(0, (nx * lx + ny * ly + lz) * inv);
        const k = 0.55 + 0.65 * diff;
        const o = i * 4;
        d[o] = Math.min(255, d[o] * k);
        d[o + 1] = Math.min(255, d[o + 1] * k);
        d[o + 2] = Math.min(255, d[o + 2] * k);
      }
    }
  }
  cctx.putImageData(imgData, 0, 0);
}

function loopCloud() {
  if (document.hidden || $('#tab-recon').hidden) { requestAnimationFrame(loopCloud); return; }
  if (view.spin && !view.dragging && view.cloud) { view.R = matMul3(rotY(0.003), view.R); dirty = true; }
  if (dirty && view.cloud) { drawCloud(); dirty = false; }
  requestAnimationFrame(loopCloud);
}
requestAnimationFrame(loopCloud);

canvas.addEventListener("pointerdown", (e) => {
  if (e.button !== 0) return;
  view.dragging = true;
  view.last = { x: e.clientX, y: e.clientY };
  e.preventDefault();
});
/* 监听放在 window 上: 鼠标移出画布后仍能收到事件,
   否则拖到画布边缘旋转就停了(表现为"转到一半卡住")。 */
window.addEventListener("pointermove", (e) => {
  if (!view.dragging) return;
  if (e.buttons === 0) { view.dragging = false; view.last = null; return; }  // 已在别处松开
  if (!view.last) { view.last = { x: e.clientX, y: e.clientY }; return; }
  const dx = e.clientX - view.last.x, dy = e.clientY - view.last.y;
  view.last = { x: e.clientX, y: e.clientY };
  // 累积旋转（trackball）：先绕屏幕 Y 轴转 dx，再绕屏幕 X 轴转 dy。没有极点、没有上限。
  view.R = matMul3(matMul3(rotX(dy * 0.006), rotY(dx * 0.008)), view.R);
  dirty = true;
});
["pointerup", "pointercancel"].forEach((ev) =>
  window.addEventListener(ev, () => { view.dragging = false; view.last = null; }));
canvas.addEventListener("wheel", (e) => {
  e.preventDefault();
  view.zoom = Math.max(0.35, Math.min(5, view.zoom * (e.deltaY > 0 ? 0.92 : 1.08)));
  dirty = true;
}, { passive: false });

$("#reconSpin").onchange = (e) => { view.spin = e.target.checked; };
$("#reconCount").oninput = (e) => ($("#reconCountOut").textContent = e.target.value);
$("#reconDepth").oninput = (e) => ($("#reconDepthOut").textContent = parseFloat(e.target.value).toFixed(1));
$("#pointSize").oninput = (e) => {
  view.pointSize = parseInt(e.target.value, 10);
  $("#pointSizeOut").textContent = e.target.value;
  dirty = true;
};

$("#reconRun").onclick = async () => {
  const seq = $("#reconSeq").value;
  if (!seq) { setStatus("没有可重建的序列（需要深度图）", "err"); return; }
  const btn = $("#reconRun");
  btn.disabled = true;
  setStatus("重建中…", "busy");
  $("#reconInfo").textContent = "计算中，请稍候";
  const t0 = performance.now();
  try {
    const d = await postJSON("/api/recon", {
      seq,
      count: parseInt($("#reconCount").value, 10),
      max_depth: parseFloat($("#reconDepth").value),
    });
    const raw = b64ToBytes(d.xyz);
    view.cloud = {
      xyz: new Float32Array(raw.buffer, raw.byteOffset, d.n * 3),
      rgb: b64ToBytes(d.rgb),
      n: d.n,
    };
    dirty = true;
    const s = d.stats;
    $("#reconInfo").textContent = `${s.seq} · ${s.frames} 帧 · ${d.n.toLocaleString()} 点`;
    $("#reconIdentity").src = d.identity;
    $("#reconIdentity").style.display = "block";
    $("#capIdentity").textContent = `场景半径 ${d.radius_m} m · 画面基准 ${d.scale_m} m`;
    $("#reconStats").innerHTML = chips([
      ["位姿", `${s.pose_ok}/${s.pose_total}`, s.pose_ok === s.pose_total ? "ok" : ""],
      ["内点中位", s.inlier_median.toFixed(0)],
      ["RMS", s.rms_median.toFixed(2) + "px"],
      ["点云", d.n.toLocaleString()],
      ["原始点", s.points_raw.toLocaleString()],
      ["相邻帧位移", s.step_cm_median + "cm"],
      ["耗时", s.elapsed_s < 0.3 ? "缓存" : s.elapsed_s + "s"],
    ]);
    setStatus(s.elapsed_s < 0.3 ? "重建完成" : `重建完成 · ${s.elapsed_s}s`);
  } catch (e) {
    setStatus("重建失败: " + e.message, "err");
    $("#reconInfo").textContent = "拖拽旋转 · 滚轮缩放";
  } finally {
    btn.disabled = false;
  }
};

async function loadReconSeqs() {
  try {
    const d = await (await fetch("/api/recon/sequences")).json();
    const list = d.sequences || [];
    $("#reconSeq").innerHTML = list.length
      ? list.map((s) => `<option value="${s.name}">${s.name}（可用 ${s.frames} 帧）</option>`).join("")
      : '<option value="">无（缺少深度图）</option>';
    const want = new URLSearchParams(location.search).get("seq");
    if (want && list.some((s) => s.name === want)) $("#reconSeq").value = want;
  } catch (e) { /* 忽略 */ }
}

/* ---------------- 模型（three.js 渲染 PLY） ---------------- */
const mv = { renderer: null, scene: null, camera: null, obj: null, quat: null,
             radius: 2.8, dirty: true, dragging: false, spin: true, last: null };
const _YAXIS = { x: 0, y: 1, z: 0 };

function b64ToTyped(b64, Ctor) {
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return new Ctor(bytes.buffer, 0, bytes.length / Ctor.BYTES_PER_ELEMENT);
}

function initMeshViewer() {
  const host = $("#meshView");
  if (!host || mv.renderer || !window.THREE) return;
  const W = Math.max(host.clientWidth || 720, 320);
  const H = Math.round(W * 0.68);
  const renderer = new THREE.WebGLRenderer({ antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(W, H);
  renderer.setClearColor(0xf3f4f7, 1);
  host.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(45, W / H, 0.01, 400);
  scene.add(new THREE.HemisphereLight(0xffffff, 0x59616e, 2.1));
  const d1 = new THREE.DirectionalLight(0xffffff, 2.2); d1.position.set(1.2, 2.0, 1.1); scene.add(d1);
  const d2 = new THREE.DirectionalLight(0xffffff, 0.7); d2.position.set(-1.2, -0.8, -1.0); scene.add(d2);

  mv.renderer = renderer; mv.scene = scene; mv.camera = camera;
  mv.quat = new THREE.Quaternion().setFromEuler(new THREE.Euler(0.35, 0.6, 0, "XYZ"));

  const el = renderer.domElement;
  el.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    mv.dragging = true; mv.last = { x: e.clientX, y: e.clientY };
    e.preventDefault();
  });
  /* 同样监听在 window 上, 鼠标移出画布也能继续转 */
  window.addEventListener("pointermove", (e) => {
    if (!mv.dragging) return;
    if (e.buttons === 0) { mv.dragging = false; mv.last = null; return; }
    if (!mv.last) { mv.last = { x: e.clientX, y: e.clientY }; return; }
    const dx = e.clientX - mv.last.x, dy = e.clientY - mv.last.y;
    mv.last = { x: e.clientX, y: e.clientY };
    // trackball：把旋转累积到物体自己的四元数上，相机固定不动 —— 没有极点、没有角度上限
    const q = new THREE.Quaternion().setFromEuler(new THREE.Euler(dy * 0.006, dx * 0.008, 0, "XYZ"));
    mv.quat.premultiply(q);
    mv.dirty = true;
  });
  ["pointerup", "pointercancel"].forEach((ev) =>
    window.addEventListener(ev, () => { mv.dragging = false; mv.last = null; }));
  el.addEventListener("wheel", (e) => {
    e.preventDefault();
    mv.radius = Math.max(0.6, Math.min(12, mv.radius * (e.deltaY > 0 ? 1.08 : 0.93)));
    mv.dirty = true;
  }, { passive: false });

  window.addEventListener("resize", () => {
    const w = Math.max(host.clientWidth || 720, 320);
    renderer.setSize(w, Math.round(w * 0.68));
    camera.aspect = w / Math.round(w * 0.68);
    camera.updateProjectionMatrix();
    mv.dirty = true;
  });

  loopMesh();
}

function loopMesh() {
  if (mv.renderer) {
    if (mv.spin && !mv.dragging && mv.quat) {
      mv.quat.premultiply(new THREE.Quaternion().setFromAxisAngle(_YAXIS, 0.0035));
      mv.dirty = true;
    }
    if (mv.dirty && mv.obj) {
      const { camera } = mv;
      camera.position.set(0, 0, mv.radius);   // 相机固定在 +Z，旋转的是物体
      camera.lookAt(0, 0, 0);
      mv.obj.quaternion.copy(mv.quat);
      mv.renderer.render(mv.scene, camera);
      mv.dirty = false;
    }
  }
  requestAnimationFrame(loopMesh);
}

function setMeshObject(d) {
  if (mv.obj) { mv.scene.remove(mv.obj); mv.obj.geometry.dispose(); mv.obj.material.dispose(); }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(b64ToTyped(d.positions, Float32Array), 3));
  if (d.colors) g.setAttribute("color", new THREE.BufferAttribute(b64ToTyped(d.colors, Uint8Array), 3, true));
  const hasNormals = !!d.normals;
  if (hasNormals) g.setAttribute("normal", new THREE.BufferAttribute(b64ToTyped(d.normals, Float32Array), 3));

  let obj;
  if (d.indices) {
    const idx = b64ToTyped(d.indices, Uint32Array);
    g.setIndex(new THREE.BufferAttribute(idx, 1));
    if (!hasNormals) g.computeVertexNormals();
    obj = new THREE.Mesh(g, new THREE.MeshStandardMaterial({
      vertexColors: !!d.colors, roughness: 0.92, metalness: 0.02, side: THREE.DoubleSide,
    }));
  } else {
    obj = new THREE.Points(g, new THREE.PointsMaterial({
      size: 0.009, vertexColors: !!d.colors, sizeAttenuation: true,
    }));
  }
  mv.scene.add(obj);
  mv.obj = obj;
  if (mv.quat) obj.quaternion.copy(mv.quat);

  // 视角自适应
  const box = new THREE.Box3().setFromObject(obj);
  const size = box.getSize(new THREE.Vector3()).length() || 2;
  mv.radius = size * 1.05;
  mv.dirty = true;
  return { box, size };
}

async function loadMeshList() {
  try {
    const d = await (await fetch("/api/meshes")).json();
    const list = d.meshes || [];
    $("#meshSelect").innerHTML = list.length
      ? list.map((m) => `<option value="${m.name}">${m.name}（${m.empty ? "空文件 · 重建失败" : m.size_mb + " MB"}）</option>`).join("")
      : '<option value="">data/meshes 下没有 PLY</option>';
    const want = new URLSearchParams(location.search).get("mesh");
    if (want && list.some((m) => m.name === want)) $("#meshSelect").value = want;
    return list;
  } catch (e) { return []; }
}

async function loadMesh() {
  const name = $("#meshSelect").value;
  if (!name) { setStatus("没有可加载的模型", "err"); return; }
  setStatus("加载中…", "busy");
  initMeshViewer();
  try {
    const t0 = performance.now();
    const d = await (await fetch(`/api/mesh?name=${encodeURIComponent(name)}`)).json();
    if (d.error) throw new Error(d.error);
    const { size } = setMeshObject(d);
    $("#meshInfo").textContent = `${d.name} · ${d.n_faces ? "网格" : "点云"}`;
    $("#meshStats").innerHTML = chips([
      ["顶点", d.n_vertices.toLocaleString()],
      ["面片", d.n_faces ? d.n_faces.toLocaleString() : "—"],
      ["文件", d.size_mb + " MB"],
      ["半径", d.radius_m],
      ["加载", ((performance.now() - t0) / 1000).toFixed(1) + "s"],
    ]);
    setStatus("已加载");
  } catch (e) {
    setStatus("加载失败: " + e.message, "err");
  }
}

$("#meshLoad").onclick = loadMesh;
$("#meshRefresh").onclick = loadMeshList;
$("#meshSpin").onchange = (e) => { mv.spin = e.target.checked; };

/* 启动时尝试载入一对默认图, 让页面打开就能跑 */
(async function boot() {
  try {
    const r = await fetch("/api/sequences");
    const d = await r.json();
    const s = (d.sequences || [])[0];
    if (!s) { setStatus("未找到数据集, 请先下载 TUM 帧", "err"); return; }
    const [A, B] = await Promise.all([
      toDataURL(`/api/frame?seq=${s.name}&idx=0&w=1280`),
      toDataURL(`/api/frame?seq=${s.name}&idx=${Math.min(10, s.frames - 1)}&w=1280`),
    ]);
    showSlot("a", A.data, `${s.name} #0`);
    showSlot("b", B.data, `${s.name} #10`);
    setStatus("");

    // 调试入口: ?autorun 自动跑一次, ?tab=cam 直接打开摄像头页
    const q = new URLSearchParams(location.search);
    if (q.get("tab") === "cam") switchTab("cam");
    if (q.get("tab") === "recon") switchTab("recon");
    await loadReconSeqs();
    await loadMeshList();
    if (q.get("mesh")) { switchTab("mesh"); loadMesh(); }
    if (q.get("autorecon")) { switchTab("recon"); $("#reconRun").click(); }
    if (q.get("ps")) {
      view.pointSize = parseInt(q.get("ps"), 10) || 2;
      $("#pointSize").value = view.pointSize;
      $("#pointSizeOut").textContent = view.pointSize;
      dirty = true;
    }
    if (q.get("camsim")) {
      switchTab("cam");
      $("#camSim").checked = true;
      setTimeout(() => $("#camToggle").click(), 400);
    }
    if (q.has("autorun")) runPair();
  } catch (e) {
    setStatus("初始化失败: " + e.message, "err");
  }
})();
