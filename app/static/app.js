const form = document.querySelector("#uploadForm");
const fileInput = document.querySelector("#fileInput");
const analyzeInput = document.querySelector("#analyzeInput");
const fileList = document.querySelector("#fileList");
const submitButton = document.querySelector("#submitButton");
const statusBadge = document.querySelector("#statusBadge");
const progressBar = document.querySelector("#progressBar");
const message = document.querySelector("#message");
const emptyState = document.querySelector("#emptyState");
const resultContent = document.querySelector("#resultContent");
const projectIdLabel = document.querySelector("#projectId");
const refreshProjects = document.querySelector("#refreshProjects");
const projectList = document.querySelector("#projectList");
const askButton = document.querySelector("#askButton");
const qaAnswer = document.querySelector("#qaAnswer");
const preprocessPanel = document.querySelector("#preprocessPanel");
const reanalyzeButton = document.querySelector("#reanalyzeButton");
const statsGrid = document.querySelector("#statsGrid");
const skippedCount = document.querySelector("#skippedCount");
const skippedList = document.querySelector("#skippedList");
const manifestLink = document.querySelector("#manifestLink");

let pollTimer = null;
let currentProjectId = null;
let currentContentMode = null;
let loadedManifestProjectId = null;
let manifestRequestProjectId = null;

fileInput.addEventListener("change", renderFileList);
form.addEventListener("submit", handleUpload);
refreshProjects.addEventListener("click", loadProjects);
askButton.addEventListener("click", askQuestion);
reanalyzeButton.addEventListener("click", reanalyzeCurrentProject);
loadProjects();

function renderFileList() {
  fileList.innerHTML = "";
  for (const file of fileInput.files) {
    const row = document.createElement("div");
    row.className = "file-item";
    row.innerHTML = `<strong>${escapeHtml(file.name)}</strong><span>${formatSize(file.size)}</span>`;
    fileList.appendChild(row);
  }
}

async function handleUpload(event) {
  event.preventDefault();
  if (!fileInput.files.length) {
    setMessage("请先选择 SDK 材料。", "error");
    return;
  }

  const formData = new FormData();
  for (const file of fileInput.files) formData.append("files", file);

  setBusy(true);
  setMessage("项目已创建，正在上传资料。", "busy");
  setProgressByStage("uploaded", 0, 0);

  try {
    const analyze = analyzeInput.checked ? "true" : "false";
    const response = await fetch(`/api/projects/upload?analyze=${analyze}`, { method: "POST", body: formData });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "处理失败");
    renderProject(data);
    await loadProjects();
    startPolling(data.project_id);
    fileInput.value = "";
    renderFileList();
  } catch (error) {
    setProgressByStage("failed", 1, 1);
    setMessage(error.message, "error");
  } finally {
    setBusy(false);
  }
}

async function loadProjects() {
  try {
    const response = await fetch("/api/projects");
    const projects = await response.json();
    if (!projects.length) {
      projectList.replaceChildren(createEmptyMini("暂无历史项目"));
      return;
    }

    const existing = new Map(
      [...projectList.querySelectorAll(".project-item")].map((item) => [item.dataset.projectId, item]),
    );
    for (const placeholder of projectList.querySelectorAll(".empty-mini")) placeholder.remove();
    const fragment = document.createDocumentFragment();
    for (const project of projects) {
      const button = existing.get(project.project_id) || createProjectButton(project.project_id);
      updateProjectButton(button, project);
      existing.delete(project.project_id);
      fragment.appendChild(button);
    }

    for (const stale of existing.values()) stale.remove();
    projectList.appendChild(fragment);
  } catch {
    if (!projectList.children.length) {
      projectList.replaceChildren(createEmptyMini("历史项目加载失败"));
    }
  }
}

function createProjectButton(projectId) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "project-item";
  button.dataset.projectId = projectId;
  button.innerHTML = "<strong></strong><span></span><span></span>";
  button.addEventListener("click", async () => {
    try {
      const loaded = await fetchProject(projectId);
      if (isActiveStatus(loaded.status)) startPolling(loaded.project_id);
    } catch (error) {
      setMessage(error.message, "error");
    }
  });
  return button;
}

function updateProjectButton(button, project) {
  const title = project.sdk_name
    || project.file_names?.[0]
    || project.uploaded_files?.[0]?.file_name
    || project.project_id;
  const fileCount = project.file_count ?? project.uploaded_files?.length ?? 0;
  const chunkCount = project.chunk_count ?? project.extracted_chunks?.length ?? 0;
  const fields = button.children;
  fields[0].textContent = title;
  fields[1].textContent = `${statusLabel(project.status)} · ${fileCount} 个文件 · ${chunkCount} 个片段`;
  fields[2].textContent = formatDate(project.updated_at);
}

function updateHistoryProject(project) {
  const button = projectList.querySelector(`[data-project-id="${CSS.escape(project.project_id)}"]`);
  if (button) {
    updateProjectButton(button, project);
  } else {
    loadProjects();
  }
}

function createEmptyMini(text) {
  const empty = document.createElement("div");
  empty.className = "empty-mini";
  empty.textContent = text;
  return empty;
}

async function fetchProject(projectId) {
  const response = await fetch(`/api/projects/${projectId}`);
  const project = await response.json();
  if (!response.ok) throw new Error(project.detail || "项目加载失败");
  renderProject(project);
  return project;
}

function startPolling(projectId) {
  stopPolling();
  pollTimer = window.setInterval(async () => {
    try {
      const project = await fetchProject(projectId);
      updateHistoryProject(project);
      if (!isActiveStatus(project.status)) stopPolling();
    } catch (error) {
      stopPolling();
      setMessage(error.message, "error");
    }
  }, 1200);
}

function stopPolling() {
  if (pollTimer) {
    window.clearInterval(pollTimer);
    pollTimer = null;
  }
}

function renderProject(project) {
  const projectChanged = currentProjectId !== project.project_id;
  if (projectChanged) {
    currentContentMode = null;
    loadedManifestProjectId = null;
    manifestRequestProjectId = null;
    preprocessPanel.classList.add("hidden");
  }

  currentProjectId = project.project_id;
  projectIdLabel.textContent = project.project_id;
  reanalyzeButton.disabled = false;
  renderProgress(project);

  if (!project.analysis) {
    const hasProcessedResult = Boolean(project.processed_manifest_path || project.status === "completed");
    if (hasProcessedResult) {
      emptyState.classList.add("hidden");
      resultContent.classList.remove("hidden");
      if (currentContentMode !== "preprocessed") {
        renderEmptyAnalysis();
        currentContentMode = "preprocessed";
      }
      loadManifest(project.project_id);
    } else {
      emptyState.classList.remove("hidden");
      resultContent.classList.add("hidden");
      emptyState.querySelector("strong").textContent = statusLabel(project.status);
      emptyState.querySelector("span").textContent = project.error || progressMessage(project) || statusMessage(project.status);
      currentContentMode = "empty";
    }
    return;
  }

  const analysis = project.analysis;
  emptyState.classList.add("hidden");
  resultContent.classList.remove("hidden");

  if (currentContentMode !== "analysis") {
    setText("#sdkName", analysis.sdk_name || "未识别");
    setText("#platformName", analysis.language_or_platform || "未识别");
    setText("#materialType", analysis.material_type || "未识别");
    setText("#summaryText", analysis.summary || "");
    renderInstallation(analysis.installation || []);
    renderApis(analysis.core_apis || []);
    renderRoadmap("#techRouteList", analysis.technical_route || [], "layer", "recommendation", "implementation_steps", "reasoning");
    renderRoadmap("#roadmapList", analysis.development_roadmap || [], "phase", "goal", "tasks");
    setExportLinks(project.project_id);
    currentContentMode = "analysis";
  }
  loadManifest(project.project_id);
}

function renderProgress(project) {
  const progress = project.progress || {};
  const stage = progress.stage || project.status;
  const current = Number(progress.current || 0);
  const total = Number(progress.total || 0);
  setProgressByStage(stage, current, total);
  setMessage(progressMessage(project) || statusMessage(project.status), stateForStatus(project.status));
}

function progressMessage(project) {
  const progress = project.progress || {};
  const base = project.error || progress.message;
  if (!base) return "";
  if (progress.total && progress.total > 0) {
    return `${base}（${progress.current || 0}/${progress.total}）`;
  }
  return base;
}

function renderEmptyAnalysis() {
  emptyState.classList.add("hidden");
  setText("#sdkName", "未分析");
  setText("#platformName", "未分析");
  setText("#materialType", "已预处理");
  setText("#summaryText", "当前项目已完成预处理，但尚未生成分析报告。可以查看处理统计，或重新上传时勾选 AI 分析。");
  renderInstallation([]);
  renderApis([]);
  renderRoadmap("#techRouteList", [], "layer", "recommendation", "implementation_steps", "reasoning");
  renderRoadmap("#roadmapList", [], "phase", "goal", "tasks");
}

async function loadManifest(projectId) {
  if (loadedManifestProjectId === projectId || manifestRequestProjectId === projectId) return;
  manifestRequestProjectId = projectId;
  try {
    const response = await fetch(`/api/projects/${projectId}/processed/manifest`);
    if (!response.ok) return;
    const manifest = await response.json();
    if (currentProjectId !== projectId) return;
    renderManifest(projectId, manifest);
    loadedManifestProjectId = projectId;
  } catch {
    // The manifest may not exist yet while preprocessing is still running.
  } finally {
    if (manifestRequestProjectId === projectId) manifestRequestProjectId = null;
  }
}

function renderManifest(projectId, manifest) {
  const stats = manifest.preprocess_stats || {};
  const chunks = manifest.chunks || {};
  const types = chunks.types || {};
  preprocessPanel.classList.remove("hidden");
  manifestLink.href = `/api/projects/${projectId}/processed/manifest`;

  const cards = [
    ["处理文件", stats.processed_file_count],
    ["跳过文件", stats.skipped_file_count],
    ["ZIP 内文件", stats.zip_seen_files],
    ["已解压", stats.zip_extracted_files],
    ["解压大小", `${stats.zip_extracted_mb || 0} MB`],
    ["代码文件", stats.code_file_count],
    ["代码字符", stats.total_code_chars],
    ["Chunk 总数", chunks.count],
    ["正文 Chunk", types.markdown_section || 0],
    ["代码 Chunk", types.code_symbol || 0],
    ["表格 Chunk", types.table || 0],
  ];

  statsGrid.innerHTML = cards
    .map(([label, value]) => `<div class="stat-card"><span>${escapeHtml(label)}</span><strong>${escapeHtml(value ?? 0)}</strong></div>`)
    .join("");

  const skipped = manifest.skipped_files || [];
  skippedCount.textContent = skipped.length ? `(${skipped.length})` : "(0)";
  if (!skipped.length) {
    skippedList.innerHTML = `<div class="empty-mini">没有跳过文件</div>`;
    return;
  }
  skippedList.innerHTML = skipped
    .slice(0, 50)
    .map((item) => `<div class="skipped-item"><strong>${escapeHtml(item.source_file)}</strong><span>${escapeHtml(item.reason)}</span></div>`)
    .join("");
  if (skipped.length > 50) {
    skippedList.innerHTML += `<div class="empty-mini">仅显示前 50 条，其余请查看 manifest。</div>`;
  }
}

async function askQuestion() {
  if (!currentProjectId) {
    showAnswer("请先选择一个已处理的项目。", true);
    return;
  }
  const question = document.querySelector("#qaQuestion").value.trim();
  if (!question) {
    showAnswer("请先输入问题。", true);
    return;
  }

  askButton.disabled = true;
  askButton.textContent = "回答中...";
  showAnswer("正在检索 SDK 材料并生成回答。", false);

  try {
    const response = await fetch(`/api/projects/${currentProjectId}/ask`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question,
        language: document.querySelector("#qaLanguage").value.trim(),
        hardware: document.querySelector("#qaHardware").value.trim(),
        runtime: document.querySelector("#qaRuntime").value.trim(),
        extra_context: document.querySelector("#qaExtra").value.trim(),
      }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.detail || "问答失败");
    const sources = (payload.sources || [])
      .slice(0, 6)
      .map((source) => `<li>${escapeHtml(source.source_file)} ${escapeHtml((source.heading_path || []).join(" > "))}</li>`)
      .join("");
    showAnswer(`<div>${markdownLite(payload.answer)}</div><h4>检索来源</h4><ul>${sources}</ul>`, false, true);
  } catch (error) {
    showAnswer(error.message, true);
  } finally {
    askButton.disabled = false;
    askButton.textContent = "提问";
  }
}

async function reanalyzeCurrentProject() {
  if (!currentProjectId) {
    setMessage("请先从历史项目中选择一个项目。", "error");
    return;
  }

  reanalyzeButton.disabled = true;
  setMessage("正在基于现有切块继续 AI 分析当前项目。", "busy");

  try {
    const response = await fetch(`/api/projects/${currentProjectId}/analyze`, { method: "POST" });
    const project = await response.json();
    if (!response.ok) throw new Error(project.detail || "继续 AI 分析启动失败");
    renderProject(project);
    updateHistoryProject(project);
    startPolling(project.project_id);
  } catch (error) {
    setMessage(error.message, "error");
    reanalyzeButton.disabled = false;
  }
}

function renderInstallation(items) {
  const root = document.querySelector("#installationList");
  root.innerHTML = "";
  for (const item of items) {
    const li = document.createElement("li");
    const commands = (item.commands || []).map((cmd) => `<code>${escapeHtml(cmd)}</code>`).join("<br>");
    li.innerHTML = `<strong>${escapeHtml(item.title || "")}</strong><p>${escapeHtml(item.description || "")}</p>${commands}`;
    root.appendChild(li);
  }
}

function renderApis(items) {
  const root = document.querySelector("#apiList");
  root.innerHTML = "";
  for (const api of items) {
    const block = document.createElement("div");
    block.className = "mini-block";
    const params = (api.parameters || []).map((param) => `<li>${escapeHtml(param.name || "")}: ${escapeHtml(param.description || "")}</li>`).join("");
    block.innerHTML = `<strong>${escapeHtml(api.name || "")}</strong><p>${escapeHtml(api.description || "")}</p><ul>${params}</ul>`;
    root.appendChild(block);
  }
}

function renderRoadmap(selector, items, titleKey, bodyKey, listKey, extraKey) {
  const root = document.querySelector(selector);
  root.innerHTML = "";
  for (const item of items) {
    const block = document.createElement("div");
    block.className = "mini-block";
    const list = (item[listKey] || []).map((task) => `<li>${escapeHtml(task)}</li>`).join("");
    const extra = extraKey && item[extraKey] ? `<p class="muted">${escapeHtml(item[extraKey])}</p>` : "";
    block.innerHTML = `<strong>${escapeHtml(item[titleKey] || "")}</strong><p>${escapeHtml(item[bodyKey] || "")}</p>${extra}<ul>${list}</ul>`;
    root.appendChild(block);
  }
}

function setExportLinks(projectId) {
  document.querySelector("#markdownLink").href = `/api/projects/${projectId}/export/markdown`;
  document.querySelector("#htmlLink").href = `/api/projects/${projectId}/export/html`;
  document.querySelector("#wordLink").href = `/api/projects/${projectId}/export/word`;
}

function showAnswer(content, isError = false, isHtml = false) {
  qaAnswer.classList.remove("hidden");
  qaAnswer.classList.toggle("error-box", isError);
  qaAnswer.innerHTML = isHtml ? content : escapeHtml(content);
}

function markdownLite(text) {
  return escapeHtml(text).replace(/\n/g, "<br>");
}

function setBusy(isBusy) {
  submitButton.disabled = isBusy;
  submitButton.textContent = isBusy ? "上传中..." : "上传并创建新项目";
}

function setMessage(text, state) {
  message.textContent = text;
  statusBadge.className = `badge ${state || ""}`;
  statusBadge.textContent = state === "busy" ? "处理中" : state === "done" ? "已完成" : state === "error" ? "出错" : "待上传";
}

function setProgressByStage(stage, current, total) {
  if (total && total > 0) {
    progressBar.style.width = `${Math.max(5, Math.min(100, Math.round((current / total) * 100)))}%`;
    return;
  }
  const widths = {
    uploaded: "10%",
    preprocessing: "25%",
    chunking: "42%",
    embedding: "62%",
    retrieving: "76%",
    generating_report: "88%",
    completed: "100%",
    failed: "100%",
  };
  progressBar.style.width = widths[stage] || "0";
}

function isActiveStatus(status) {
  return ["uploaded", "extracting", "analyzing"].includes(status);
}

function statusLabel(status) {
  return { uploaded: "已创建", extracting: "处理中", analyzing: "分析中", completed: "已完成", failed: "失败" }[status] || status;
}

function statusMessage(status) {
  return {
    uploaded: "项目已创建，等待后台任务开始。",
    extracting: "正在预处理、切块或构建中间产物。",
    analyzing: "正在构建 RAG 索引或生成分析报告。",
    completed: "处理完成，可以查看结果、导出报告或向 SDK 提问。",
    failed: "处理失败，请查看错误信息。",
  }[status] || status;
}

function stateForStatus(status) {
  if (["uploaded", "extracting", "analyzing"].includes(status)) return "busy";
  if (status === "completed") return "done";
  if (status === "failed") return "error";
  return "";
}

function setText(selector, value) {
  document.querySelector(selector).textContent = value;
}

function formatDate(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("zh-CN", { hour12: false });
}

function formatSize(size) {
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / 1024 / 1024).toFixed(1)} MB`;
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}
