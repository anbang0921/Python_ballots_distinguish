/* 介面顯示模組回傳資料，不實作選票生成或辨識規則。 */
"use strict";
const $ = (id) => document.getElementById(id);
const labels = {valid: "有效票", invalid: "無效票", uncertain: "待人工複檢"};
const state = {config: null, records: [], currentId: null, connected: false, busy: false, action: "", reviewingId: null, imageReadyId: null, imageFailed: false, reviewBaseline: "", needsSync: false, zoom: 1};
const current = () => state.records.find((record) => record.id === state.currentId);
const candidateName = (index) => Number.isInteger(index) ? (state.config?.candidates[index] ?? "—") : "—";
const canWrite = () => state.connected && !state.needsSync;

function feedback(message, isError = false) {
  $("feedback").textContent = message;
  $("feedback").hidden = !message;
  $("feedback").classList.toggle("error", isError);
}
async function request(path, options = {}) {
  const {timeout = 90000, responseType = "json", ...init} = options;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  try {
    const response = await fetch(path, {cache: "no-store", ...init, signal: controller.signal});
    let body;
    try { body = await (responseType === "blob" ? response.blob() : response.json()); }
    catch (error) {
      if (error.name === "AbortError") throw error;
      const invalid = new Error("服務回應格式不正確，請確認本機程式是否正常執行。");
      invalid.code = "invalid_response"; throw invalid;
    }
    return {response, body};
  }
  catch (cause) {
    state.needsSync = true;
    if (cause.code === "invalid_response") { renderConnection(); throw cause; }
    if (cause.name !== "AbortError") state.connected = false;
    renderConnection();
    const error = new Error(cause.name === "AbortError" ? "等候逾時，處理可能仍在進行。請稍後重新整理狀態，再確認結果。" : "無法連接本機服務。請確認啟動視窗仍在執行，再按「重新整理狀態」。");
    error.code = cause.name === "AbortError" ? "request_timeout" : "connection_failed";
    throw error;
  } finally { clearTimeout(timer); }
}
async function api(path, options = {}) {
  const {response, body: payload} = await request(path, options);
  if (!response.ok) {
    const error = new Error(payload.error?.message || "操作未完成，請稍後重試。");
    error.code = payload.error?.code;
    if (error.code === "not_found") state.needsSync = true;
    throw error;
  }
  return payload;
}
const post = (path, payload) => api(path, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload)});
function setBusy(busy, action = state.action) {
  state.busy = busy; state.action = busy ? action : "";
  const blocked = busy || !canWrite();
  $("workspace").classList.toggle("busy", busy);
  $("workspace").setAttribute("aria-busy", String(busy));
  $("image-input").disabled = blocked;
  $("generate").disabled = blocked || !state.config?.modules.generator.ready;
  $("analyze").disabled = blocked || !current() || !state.config?.modules.analyzer.ready;
  $("open-review").disabled = blocked || !current() || state.imageReadyId !== state.currentId;
  $("refresh-state").disabled = busy;
  $("retry-image").disabled = busy;
  ["csv", "json", "zip"].forEach((format) => { $("export-" + format).disabled = blocked || !state.records.length; });
  document.querySelectorAll(".table-open,.table-remove").forEach((button) => { button.disabled = blocked; });
  $("generate").textContent = busy && action === "generate" ? "正在產生選票…" : "＋ 一鍵生成模擬票";
  $("analyze").textContent = busy && action === "analyze" ? "正在辨識…" : current()?.analysis ? "重新辨識 →" : "開始辨識 →";
  $("save-review").textContent = busy && action === "review" ? "正在儲存…" : "儲存複檢結果";
  $("save-review").disabled = blocked;
  $("close-review").disabled = busy;
  for (const id of ["review-classification", "review-rule-input", "review-note-input"]) $(id).disabled = busy;
  $("review-candidate").disabled = busy || $("review-classification").value !== "valid";
  $("review-refresh").hidden = !state.needsSync;
  $("review-refresh").disabled = busy;
}
async function perform(action, operation) {
  if (state.busy) return;
  feedback(({upload: "正在上傳並讀取圖片…", export: "正在準備匯出檔案…", refresh: "正在同步紀錄與模組狀態…", analyze: "正在辨識選票…", generate: "正在呼叫生成模組…"})[action] || "");
  setBusy(true, action);
  try { await operation(); }
  catch (error) { feedback(error.message, true); }
  finally { renderConnection(); setBusy(false); }
}
function renderConnection() {
  if (!state.connected) {
    $("engine-message").textContent = state.config ? "連線中斷，畫面保留上次載入的紀錄。" : "尚未連接本機服務。";
    $("engine-label").textContent = "需要連線";
    $("engine-notice").classList.remove("connected");
    return;
  }
  const {generator, analyzer} = state.config.modules;
  $("engine-message").textContent = `生成：${generator.ready ? generator.name : "未就緒"}　·　辨識：${analyzer.ready ? analyzer.name : "未就緒"}`;
  $("engine-label").textContent = state.needsSync ? "需要同步" : generator.ready && analyzer.ready ? "模組已就緒" : "可上傳與複檢";
  $("engine-notice").classList.toggle("connected", generator.ready && analyzer.ready && !state.needsSync);
  $("generator-status").textContent = generator.ready ? generator.name : generator.message;
  $("generator-hint").textContent = generator.ready ? "選票內容由生成模組提供。" : "模組接入後啟用；目前可上傳本機圖片。";
}
function upsert(record) {
  const index = state.records.findIndex((item) => item.id === record.id);
  if (index < 0) state.records.unshift(record); else state.records[index] = record;
  state.currentId = record.id;
  render();
}
function selectSource(kind, focus = false) {
  for (const name of ["generate", "upload"]) {
    const active = name === kind, tab = $("tab-" + name);
    tab.classList.toggle("selected", active); tab.setAttribute("aria-selected", String(active)); tab.tabIndex = active ? 0 : -1;
    $("pane-" + name).hidden = !active;
  }
  if (focus) $("tab-" + kind).focus();
}
function badge(classification) {
  const node = document.createElement("span"); node.className = "badge " + (classification || "neutral");
  node.textContent = labels[classification] || "尚未辨識"; return node;
}
function resultCell(cell, result) {
  cell.append(badge(result?.classification));
  if (Number.isInteger(result?.candidate)) { const candidate = document.createElement("small"); candidate.textContent = candidateName(result.candidate); cell.append(candidate); }
}
function renderHistory() {
  $("total-count").textContent = String(state.records.length).padStart(2, "0");
  $("history-count").textContent = state.records.length;
  const query = $("history-search").value.trim().toLocaleLowerCase(), filter = $("history-filter").value;
  const records = state.records.filter((record) => record.filename.toLocaleLowerCase().includes(query) && (filter === "all" || (record.analysis?.classification || "pending") === filter));
  $("history-empty").hidden = records.length > 0;
  $("history-empty").textContent = state.records.length ? "沒有符合條件的紀錄。" : "尚無操作紀錄";
  $("history-table-wrap").hidden = records.length === 0;
  $("filter-count").textContent = `顯示 ${records.length} / ${state.records.length} 筆`;
  const fragment = document.createDocumentFragment();
  for (const record of records) {
    const row = document.createElement("tr"); row.classList.toggle("current", record.id === state.currentId);
    const cells = Array.from({length: 5}, () => document.createElement("td"));
    const file = document.createElement("div"), thumbnail = document.createElement("img"), name = document.createElement("span"), time = document.createElement("small");
    thumbnail.src = record.image_url; thumbnail.alt = ""; thumbnail.loading = "lazy";
    name.textContent = record.filename; time.textContent = new Date(record.created_at).toLocaleString("zh-TW", {hour12: false});
    name.append(time); file.append(thumbnail, name); cells[0].append(file);
    cells[1].textContent = record.source === "generated" ? "模擬選票" : "上傳圖片";
    resultCell(cells[2], record.analysis);
    if (record.review) resultCell(cells[3], record.review); else cells[3].textContent = "—";
    const actions = document.createElement("div"); actions.className = "row-actions";
    const open = document.createElement("button"); open.className = "table-open"; open.textContent = "檢視"; open.setAttribute("aria-label", "檢視 " + record.filename);
    open.addEventListener("click", () => {
      if (state.busy) return;
      const retry = state.currentId === record.id && state.imageFailed;
      state.currentId = record.id; feedback(""); render();
      if (retry) loadImage(record, true);
      $("preview-title").focus({preventScroll: true});
      $("preview-title").scrollIntoView({block: "center", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth"});
    });
    const remove = document.createElement("button"); remove.className = "table-remove"; remove.textContent = "移除"; remove.setAttribute("aria-label", "移除 " + record.filename);
    remove.addEventListener("click", () => removeRecord(record));
    open.disabled = remove.disabled = state.busy || !canWrite();
    actions.append(open, remove); cells[4].append(actions); row.append(...cells); fragment.append(row);
  }
  $("history-body").replaceChildren(fragment);
}
function loadImage(record, retry = false) {
  state.imageReadyId = null; state.imageFailed = false;
  $("enlarge").hidden = true; $("retry-image").hidden = true;
  $("image-loading").textContent = "正在載入選票影像…"; $("image-loading").hidden = false;
  $("ballot-image").dataset.recordId = record.id;
  $("ballot-image").src = record.image_url + (retry ? "?retry=" + Date.now() : "");
  setBusy(state.busy);
}
function render() {
  const record = current();
  $("empty-preview").hidden = !!record;
  $("enlarge").hidden = !record || state.imageReadyId !== record.id;
  $("download-image").hidden = !record;
  $("expected-box").hidden = !record?.expected;
  $("source-badge").textContent = record ? (record.source === "generated" ? "模擬選票" : "上傳圖片") : "尚未載入";
  $("image-name").textContent = record?.filename || "等待選票";
  $("image-size").textContent = record ? `${record.width} × ${record.height} px` : "—";
  if (record) {
    if ($("ballot-image").dataset.recordId !== record.id) loadImage(record);
    $("ballot-image").alt = `選票：${record.filename}`;
    $("download-image").href = record.image_url; $("download-image").download = record.id + ".png";
    if (record.expected) {
      $("expected-answer").textContent = `${labels[record.expected.classification]}${record.expected.candidate !== null ? " · " + candidateName(record.expected.candidate) : ""}`;
      $("expected-rule").textContent = record.expected.rule_reference ? "依據：" + record.expected.rule_reference : "未提供標註依據";
    }
  } else {
    state.imageReadyId = null; state.imageFailed = false; $("ballot-image").removeAttribute("src"); delete $("ballot-image").dataset.recordId;
    $("image-loading").hidden = true; $("retry-image").hidden = true;
  }
  const result = record?.analysis;
  $("result-status").dataset.kind = result?.classification || "pending";
  $("result-badge").textContent = result ? labels[result.classification] : record ? "尚未辨識" : "等待載入";
  $("result-symbol").textContent = result ? {valid: "✓", invalid: "×", uncertain: "?"}[result.classification] : "—";
  $("result-description").textContent = result ? (result.reason || "模組未提供判定說明。") : (record ? "尚未取得系統判定。" : "請先載入選票圖片。");
  $("result-candidate").textContent = candidateName(result?.candidate);
  $("result-confidence").textContent = result?.confidence != null ? `${(result.confidence * 100).toFixed(1)}%` : "—";
  $("result-rule").textContent = result ? (result.rule_reference || "未提供") : "—";
  $("confidence-note").textContent = result?.confidence != null ? "信心度由辨識模組提供，不等同整體準確率。" : "此筆尚無信心度資料。";
  $("analyze-hint").textContent = !state.config?.modules.analyzer.ready ? (state.config?.modules.analyzer.message || "辨識模組尚未就緒") : record ? "" : "請先載入圖片。";
  $("review-summary").hidden = !record?.review;
  $("open-review").textContent = record?.review ? "編輯人工複檢" : "人工複檢";
  if (record?.review) {
    $("review-result").textContent = `${labels[record.review.classification]}${record.review.candidate !== null ? " · " + candidateName(record.review.candidate) : ""}`;
    $("review-rule").textContent = record.review.rule_reference ? "依據：" + record.review.rule_reference : "未填寫依據";
    $("review-note").textContent = record.review.note || "";
  }
  renderConnection(); renderHistory(); setBusy(state.busy);
}
async function upload(file) {
  if (state.busy || !canWrite() || !file) return;
  const allowed = ["image/png", "image/jpeg", "image/webp"];
  if ((file.type && !allowed.includes(file.type)) || !/\.(png|jpe?g|webp)$/i.test(file.name)) { feedback("請選擇 PNG、JPG 或 WEBP 圖片。", true); return; }
  if (file.size > state.config.limits.max_upload_mb * 1024 * 1024) { feedback(`圖片超過 ${state.config.limits.max_upload_mb} MB，請縮小後再上傳。`, true); return; }
  await perform("upload", async () => {
    const data = new FormData(); data.append("image", file);
    upsert(await api("/api/upload", {method: "POST", body: data}));
    $("expected-box").open = false; feedback("圖片已載入。");
  });
}
async function removeRecord(record) {
  if (state.busy || !canWrite()) return;
  if (!confirm(`移除「${record.filename}」及這張票的操作紀錄？\n需要留存時，請先匯出完整 ZIP。`)) return;
  await perform("remove", async () => {
    await api(`/api/ballots/${record.id}`, {method: "DELETE"});
    state.records = state.records.filter((item) => item.id !== record.id);
    if (state.currentId === record.id) state.currentId = state.records[0]?.id || null;
    render(); feedback("已移除這張選票。");
  });
}
function reviewCandidateVisibility() {
  const valid = $("review-classification").value === "valid";
  $("review-candidate-field").hidden = !valid; $("review-candidate").required = valid; $("review-candidate").disabled = state.busy || !valid;
}
function draft() { return JSON.stringify([$("review-classification").value, $("review-candidate").value, $("review-rule-input").value, $("review-note-input").value]); }
function closeReview() {
  if (state.busy) return;
  if (draft() !== state.reviewBaseline && !confirm("複檢內容尚未儲存，確定放棄修改？")) return;
  $("review-dialog").close(); state.reviewingId = null;
}
function showImage(record) {
  if (!record) return;
  $("large-image").src = record.image_url; $("large-image").alt = record.filename; $("image-dialog-name").textContent = record.filename;
  state.zoom = 1; $("image-dialog").showModal(); updateZoom();
}
function updateZoom() {
  const image = $("large-image"), viewport = $("zoom-viewport");
  if (image.naturalWidth && viewport.clientWidth) {
    const fit = Math.min(viewport.clientWidth, image.naturalWidth, viewport.clientHeight * image.naturalWidth / image.naturalHeight);
    image.style.width = Math.max(1, fit * state.zoom) + "px";
  }
  $("zoom-value").textContent = `${Math.round(state.zoom * 100)}%`;
  $("zoom-out").disabled = state.zoom <= 1; $("zoom-in").disabled = state.zoom >= 4;
}

$("tab-generate").addEventListener("click", () => selectSource("generate"));
$("tab-upload").addEventListener("click", () => selectSource("upload"));
document.querySelector("[role=tablist]").addEventListener("keydown", (event) => {
  if (["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) {
    event.preventDefault(); selectSource(event.key === "Home" ? "generate" : event.key === "End" ? "upload" : $("tab-generate").getAttribute("aria-selected") === "true" ? "upload" : "generate", true);
  }
});
$("generate").addEventListener("click", () => perform("generate", async () => {
  upsert(await post("/api/generate", {})); $("expected-box").open = false; feedback("已載入生成模組提供的選票。");
}));
$("image-input").addEventListener("change", async (event) => { const file = event.target.files[0]; await upload(file); event.target.value = ""; });
["dragenter", "dragover"].forEach((type) => $("dropzone").addEventListener(type, (event) => { event.preventDefault(); if (!state.busy && canWrite()) $("dropzone").classList.add("dragging"); }));
["dragleave", "drop"].forEach((type) => $("dropzone").addEventListener(type, () => $("dropzone").classList.remove("dragging")));
$("dropzone").addEventListener("drop", (event) => {
  event.preventDefault(); if (event.dataTransfer.files.length !== 1) { feedback("請一次上傳一張圖片。", true); return; } upload(event.dataTransfer.files[0]);
});
window.addEventListener("dragover", (event) => event.preventDefault());
window.addEventListener("drop", (event) => event.preventDefault());
$("analyze").addEventListener("click", () => perform("analyze", async () => {
  upsert(await post(`/api/ballots/${state.currentId}/analyze`, {})); feedback("辨識結果已更新。");
}));
$("open-review").addEventListener("click", () => {
  const record = current(); if (!record || state.busy || state.imageReadyId !== record.id) return;
  state.reviewingId = record.id;
  $("review-image").src = record.image_url; $("review-image").alt = record.filename; $("review-image-name").textContent = record.filename;
  $("review-classification").value = record.review?.classification || "";
  $("review-candidate").value = record.review?.candidate == null ? "" : String(record.review.candidate);
  $("review-note-input").value = record.review?.note || ""; $("review-rule-input").value = record.review?.rule_reference || "";
  $("review-error").hidden = true; state.reviewBaseline = draft(); reviewCandidateVisibility(); $("review-dialog").showModal();
});
$("review-classification").addEventListener("change", reviewCandidateVisibility);
$("close-review").addEventListener("click", closeReview);
$("review-dialog").addEventListener("cancel", (event) => { event.preventDefault(); closeReview(); });
window.addEventListener("beforeunload", (event) => {
  if (($("review-dialog").open && draft() !== state.reviewBaseline) || (state.busy && ["review", "upload", "generate", "analyze", "remove"].includes(state.action))) { event.preventDefault(); event.returnValue = ""; }
});
$("review-form").addEventListener("submit", async (event) => {
  event.preventDefault(); if (state.busy || !canWrite() || !$("review-form").reportValidity()) return;
  const classification = $("review-classification").value;
  const payload = {classification, candidate: classification === "valid" ? Number($("review-candidate").value) : null, note: $("review-note-input").value.trim(), rule_reference: $("review-rule-input").value.trim()};
  setBusy(true, "review"); $("review-error").hidden = true;
  try {
    upsert(await post(`/api/ballots/${state.reviewingId}/review`, payload));
    state.reviewBaseline = draft(); $("review-dialog").close(); state.reviewingId = null; feedback("複檢結果已儲存。");
  } catch (error) { $("review-error").textContent = error.message; $("review-error").hidden = false; }
  finally { renderConnection(); setBusy(false); }
});
$("enlarge").addEventListener("click", () => showImage(current()));
$("review-enlarge").addEventListener("click", () => showImage(state.records.find((record) => record.id === state.reviewingId)));
$("close-image").addEventListener("click", () => $("image-dialog").close());
$("zoom-in").addEventListener("click", () => { state.zoom = Math.min(4, state.zoom + .5); updateZoom(); });
$("zoom-out").addEventListener("click", () => { state.zoom = Math.max(1, state.zoom - .5); updateZoom(); });
$("zoom-fit").addEventListener("click", () => { state.zoom = 1; updateZoom(); $("zoom-viewport").scrollTo(0, 0); });
$("large-image").addEventListener("load", updateZoom);
window.addEventListener("resize", () => { if ($("image-dialog").open) updateZoom(); });
$("ballot-image").addEventListener("load", () => {
  if ($("ballot-image").dataset.recordId !== state.currentId) return;
  state.imageReadyId = state.currentId; state.imageFailed = false; $("image-loading").hidden = true; $("retry-image").hidden = true; $("enlarge").hidden = false; setBusy(state.busy);
});
$("ballot-image").addEventListener("error", () => {
  if (!current()) return;
  state.imageReadyId = null; state.imageFailed = true; $("enlarge").hidden = true; $("retry-image").hidden = false;
  $("image-loading").textContent = "圖片載入失敗，可重試或重新整理狀態。"; $("image-loading").hidden = false; setBusy(state.busy);
});
$("retry-image").addEventListener("click", () => { if (current()) loadImage(current(), true); });
for (const format of ["csv", "json", "zip"]) {
  $("export-" + format).addEventListener("click", () => perform("export", async () => {
    const {response, body: blob} = await request(`/api/export?format=${format}`, {timeout: 120000, responseType: "blob"});
    if (!response.ok) throw new Error("匯出失敗，請確認本機服務後重試。");
    const url = URL.createObjectURL(blob), link = document.createElement("a");
    link.href = url; link.download = `選票操作紀錄.${format}`; document.body.append(link); link.click(); link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000); feedback(format === "zip" ? "已開始下載完整紀錄與圖片。" : "已開始下載操作紀錄。");
  }));
}
async function refreshState() {
  const first = !state.config;
  // 兩項資料都成功後才替換畫面，避免舊紀錄漏載時允許寫入。
  state.needsSync = true;
  const results = await Promise.allSettled([api("/api/config", {timeout: 30000}), api("/api/ballots", {timeout: 30000})]);
  const failed = results.find((result) => result.status === "rejected");
  if (failed) throw failed.reason;
  const [config, history] = results.map((result) => result.value);
  state.config = config; state.records = history.ballots; state.connected = true; state.needsSync = (history.pending_operations || 0) > 0;
  if (!current()) state.currentId = state.records[0]?.id || null;
  if (first) selectSource(config.modules.generator.ready ? "generate" : "upload");
  const draftCandidate = $("review-candidate").value;
  $("review-candidate").replaceChildren(new Option("請選擇候選人", ""));
  config.candidates.forEach((name, i) => $("review-candidate").append(new Option(name, String(i))));
  if ($("review-dialog").open) $("review-candidate").value = draftCandidate;
  $("candidate-list").replaceChildren(...config.candidates.map((name) => { const li = document.createElement("li"); li.textContent = name; return li; }));
  $("upload-limit").textContent = `單張上限 ${config.limits.max_upload_mb} MB・${(config.limits.max_pixels / 10000).toLocaleString("zh-TW")} 萬像素`;
  const retry = state.imageFailed && $("ballot-image").dataset.recordId === state.currentId;
  render(); if (current() && retry) loadImage(current(), true);
  if (state.needsSync) throw new Error("服務仍有操作正在處理，請稍後再按「重新整理狀態」。");
}
$("refresh-state").addEventListener("click", () => perform("refresh", async () => { await refreshState(); feedback("紀錄與模組狀態已更新。"); }));
$("review-refresh").addEventListener("click", () => perform("refresh", async () => {
  try {
    await refreshState();
    const record = state.records.find((item) => item.id === state.reviewingId);
    if (!record) { state.needsSync = true; throw new Error("這張選票已不在目前服務中。請保留草稿文字後關閉複檢。"); }
    $("review-error").textContent = record.review ? "已重新取得紀錄，伺服器已有複檢結果。畫面保留你的草稿，請確認後再儲存。" : "已重新取得紀錄，畫面保留你的草稿。";
  } catch (error) { $("review-error").textContent = error.message; }
  $("review-error").hidden = false; feedback("");
}));
$("history-search").addEventListener("input", renderHistory);
$("history-filter").addEventListener("change", renderHistory);
perform("refresh", async () => { await refreshState(); feedback(""); });
