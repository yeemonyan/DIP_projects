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
  $$(".tabpane").forEach((p) => (p.hidden = p.id !== "tab-" + name));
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
      setStatus(`已载入 ${f.name}`);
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
      setStatus(`已选择 ${seq} #${idx}`);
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
  p.max_width = 480;   // 实时模式统一降分辨率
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
  try {
    const stream = await navigator.mediaDevices.getUserMedia({
      video: { width: { ideal: 640 }, height: { ideal: 480 } }, audio: false,
    });
    video.srcObject = stream;
    await video.play();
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
  if (!video.videoWidth) { requestAnimationFrame(loopCamera); return; }
  state.camBusy = true;
  const t0 = performance.now();
  try {
    const w = 480, h = Math.round((video.videoHeight / video.videoWidth) * w);
    camCanvas.width = w; camCanvas.height = h;
    camCanvas.getContext("2d").drawImage(video, 0, 0, w, h);
    const frame = camCanvas.toDataURL("image/jpeg", 0.72);
    const d = await postJSON("/api/camera", { frame, ref: state.ref, params: camParams() });
    $("#camOut").src = d.image;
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
    setStatus("已载入示例图像对");

    // 调试入口: ?autorun 自动跑一次, ?tab=cam 直接打开摄像头页
    const q = new URLSearchParams(location.search);
    if (q.get("tab") === "cam") switchTab("cam");
    if (q.has("autorun")) runPair();
  } catch (e) {
    setStatus("初始化失败: " + e.message, "err");
  }
})();
