"use strict";

const $ = (id) => document.getElementById(id);
const form = $("process-form");
const input = $("image-input");
const MAX_BYTES = 10 * 1024 * 1024;
let selectedFile = null;
let originalUrl = null;
let resultUrl = null;
let busy = false;
let selectionVersion = 0;

function bytes(size) {
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KiB`;
  return `${(size / 1024 / 1024).toFixed(2)} MiB`;
}

function showError(message) {
  $("message").textContent = message || "";
  $("message").hidden = !message;
}

function releaseResult() {
  $("result-preview").hidden = true;
  $("result-preview").removeAttribute("src");
  if (resultUrl) URL.revokeObjectURL(resultUrl);
  resultUrl = null;
  $("result-placeholder").hidden = false;
  $("download-button").hidden = true;
  $("download-button").removeAttribute("href");
  $("result-format").textContent = "待处理";
  $("result-meta").textContent = "更合适的尺寸，更多种可能";
}

function updateQuality() {
  const png = form.elements.format.value === "png";
  $("quality").disabled = png || busy;
  $("quality-value").textContent = png ? "无损" : `${$("quality").value}%`;
  $("quality-hint").textContent = png ? "PNG 为无损输出，保留透明度，不使用质量参数。" : "在文件大小与清晰度之间，找到平衡。";
}

function setBusy(value) {
  busy = value;
  $("process-button").disabled = busy || !selectedFile;
  $("settings-fields").disabled = busy;
  input.disabled = busy;
  $("remove-file").disabled = busy;
  $("process-label").textContent = busy ? "正在处理…" : "开始处理";
  form.classList.toggle("processing", busy);
  document.querySelector(".results-section").setAttribute("aria-busy", String(busy));
  updateQuality();
}

function resetSelection() {
  selectionVersion += 1;
  selectedFile = null;
  input.value = "";
  $("original-preview").hidden = true;
  $("original-preview").removeAttribute("src");
  if (originalUrl) URL.revokeObjectURL(originalUrl);
  originalUrl = null;
  $("original-placeholder").hidden = false;
  $("selected-file").hidden = true;
  $("original-format").textContent = "待上传";
  $("original-meta").textContent = "保留每一份原始灵感";
  $("result-status").textContent = "上传图片，预览你的创作。";
  releaseResult();
  setBusy(false);
}

async function chooseFile(file) {
  if (busy || !file) return;
  resetSelection();
  showError("");
  const version = selectionVersion;
  if (!file.size) return showError("图片文件为空，请重新选择。");
  if (file.size > MAX_BYTES) return showError("图片不得大于 10 MiB，请选择较小的图片。");
  // 先读取签名和尺寸，避免浏览器尝试解码明显过大的图片；服务端再次验证真实内容。
  try {
    const buffer = await file.slice(0, 256 * 1024).arrayBuffer();
    if (version !== selectionVersion) return;
    const view = new DataView(buffer);
    const data = new Uint8Array(buffer);
    let format, width, height;
    if (data.length >= 24 && [137, 80, 78, 71, 13, 10, 26, 10].every((value, i) => data[i] === value)) {
      format = "PNG";
      width = view.getUint32(16); height = view.getUint32(20);
    } else if (data.length >= 3 && data[0] === 255 && data[1] === 216 && data[2] === 255) {
      format = "JPEG";
      let offset = 2;
      while (offset + 4 < data.length) {
        if (data[offset] !== 255) break;
        while (data[offset] === 255) offset += 1;
        const marker = data[offset++];
        if (marker === 217 || marker === 218) break;
        if (marker === 1 || (marker >= 208 && marker <= 215)) continue;
        if (offset + 2 > data.length) break;
        const length = view.getUint16(offset);
        if (length < 2 || offset + length > data.length) break;
        if ([192, 193, 194, 195, 197, 198, 199, 201, 202, 203, 205, 206, 207].includes(marker) && length >= 7) {
          height = view.getUint16(offset + 3); width = view.getUint16(offset + 5); break;
        }
        offset += length;
      }
    } else return showError("仅支持 JPG 或 PNG 图片，请检查文件内容。");
    if (width * height > 20_000_000) return showError("图片像素总数不能超过 2000 万。");
    const url = URL.createObjectURL(file);
    const preview = new Image();
    try {
      preview.src = url;
      await preview.decode();
    } catch {
      URL.revokeObjectURL(url);
      if (version === selectionVersion) showError("无法读取图片，请选择完整、有效的 JPG 或 PNG 文件。");
      return;
    }
    if (version !== selectionVersion) { URL.revokeObjectURL(url); return; }
    if (preview.naturalWidth * preview.naturalHeight > 20_000_000) {
      URL.revokeObjectURL(url);
      return showError("图片像素总数不能超过 2000 万。");
    }
    selectedFile = file;
    originalUrl = url;
    $("original-preview").src = url;
    $("original-preview").hidden = false;
    $("original-placeholder").hidden = true;
    $("selected-file").hidden = false;
    $("file-name").textContent = file.name;
    const metadata = `${preview.naturalWidth} × ${preview.naturalHeight} px · ${bytes(file.size)}`;
    $("file-info").textContent = `${format} · ${metadata}`;
    $("original-meta").textContent = metadata;
    $("original-format").textContent = format;
    $("result-status").textContent = "图片已就绪，设置参数后开始处理。";
    setBusy(false);
  } catch {
    if (version === selectionVersion) showError("读取文件失败，请重新选择图片。");
  }
}

input.addEventListener("change", () => chooseFile(input.files[0]));
$("remove-file").addEventListener("click", () => { resetSelection(); showError(""); input.focus(); });
const dropZone = $("drop-zone");
for (const name of ["dragenter", "dragover"]) dropZone.addEventListener(name, (event) => {
  event.preventDefault();
  if (!busy) dropZone.classList.add("drag-over");
});
for (const name of ["dragleave", "drop"]) dropZone.addEventListener(name, (event) => {
  event.preventDefault(); dropZone.classList.remove("drag-over");
});
dropZone.addEventListener("drop", (event) => {
  if (busy) return;
  if (event.dataTransfer.files.length !== 1) return showError("请一次选择一张 JPG 或 PNG 图片。");
  chooseFile(event.dataTransfer.files[0]);
});
$("settings-fields").addEventListener("input", () => {
  updateQuality();
  if (resultUrl) {
    releaseResult();
    $("result-status").textContent = "参数已修改，请重新处理以生成最新结果。";
  }
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (busy || !selectedFile || !form.reportValidity()) return;
  const outputFormat = form.elements.format.value;
  const body = new FormData();
  body.append("image", selectedFile);
  body.append("max_width", $("max-width").value);
  body.append("max_height", $("max-height").value);
  body.append("format", outputFormat);
  if (outputFormat !== "png") body.append("quality", $("quality").value);
  showError(""); releaseResult(); setBusy(true);
  $("result-status").textContent = "正在调整尺寸和编码图片，请稍候…";
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 60000);
  try {
    const response = await fetch("/api/process", { method: "POST", body, signal: controller.signal });
    if (!response.ok) {
      const error = await response.json().catch(() => null);
      throw new Error(error?.error?.message || `处理失败（HTTP ${response.status}），请重试。`);
    }
    const blob = await response.blob();
    resultUrl = URL.createObjectURL(blob);
    const preview = $("result-preview");
    preview.src = resultUrl;
    await preview.decode();
    preview.hidden = false;
    $("result-placeholder").hidden = true;
    $("result-format").textContent = outputFormat.toUpperCase();
    const width = response.headers.get("X-Image-Width");
    const height = response.headers.get("X-Image-Height");
    $("result-meta").textContent = `${width} × ${height} px · ${bytes(blob.size)}`;
    const difference = (blob.size - selectedFile.size) / selectedFile.size * 100;
    const change = document.createElement("span");
    change.className = `change${difference > 0 ? " increase" : ""}`;
    change.textContent = difference === 0 ? "大小不变" : `${difference > 0 ? "增大" : "减小"} ${Math.abs(difference).toFixed(1)}%`;
    $("result-meta").append(change);
    $("download-button").href = resultUrl;
    $("download-button").download = `processed.${outputFormat === "jpeg" ? "jpg" : outputFormat}`;
    $("download-button").hidden = false;
    $("result-status").textContent = "处理完成。对比一下，满意就下载吧。";
  } catch (error) {
    releaseResult();
    showError(error.name === "AbortError" ? "处理超时，请缩小图片后重试。" : error instanceof TypeError ? "无法连接处理服务，请检查网络或服务是否启动。" : error.message);
    $("result-status").textContent = "处理未完成，可以调整后再次尝试。";
  } finally {
    clearTimeout(timer); setBusy(false);
  }
});
window.addEventListener("pagehide", (event) => {
  if (!event.persisted) {
    if (originalUrl) URL.revokeObjectURL(originalUrl);
    if (resultUrl) URL.revokeObjectURL(resultUrl);
  }
});
updateQuality();
