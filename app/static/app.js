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

let pollTimer = null;
let currentProjectId = null;

fileInput.addEventListener("change", renderFileList);
form.addEventListener("submit", handleUpload);
refreshProjects.addEventListener("click", loadProjects);
askButton.addEventListener("click", askQuestion);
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
  for (const file of fileInput.files) {
    formData.append("files", file);
  }

  setBusy(true);
  setMessage("项目已创建，正在上传资料。", "busy");
  setProgress("uploaded");

  try {
    const analyze = analyzeInput.checked ? "true" : "false";
    const response = await fetch(`/api/projects/upload?analyze=${analyze}`, { method: "POST", body: formData });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "处理失败");

    renderProject(data);
    await loadProjects();
    startPolling(data.project_id);
  } catch (error) {
    setProgress("failed");
    setMessage(error.message, "error");
  } finally {
    setBusy(false);
  }
}

async function loadProjects() {
  try {
    const response = await fetch("/api/projects");
    const projects = await response.json();
    projectList.innerHTML = "";
    if (!projects.length) {
      projectList.innerHTML = `<div class="empty-mini">暂无历史项目</div>`;
      return;
    }
    for (const project of projects) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "project-item";
      const title = project.sdk_name || project.file_names[0] || project.project_id;
      button.innerHTML = `
        <strong>${escapeHtml(title)}</strong>
        <span>${escapeHtml(statusLabel(project.status))} · ${project.file_count} 个文件 · ${project.chunk_count} 个片段</span>
        <span>${formatDate(project.updated_at)}</span>
      `;
      button.addEventListener("click", async () => {
        try {
          const loaded = await fetchProject(project.project_id);
          if (isActiveStatus(loaded.status)) startPolling(loaded.project_id);
        } catch (error) {
          setMessage(error.message, "error");
        }
      });
      projectList.appendChild(button);
    }
  } catch (error) {
    projectList.innerHTML = `<div class="empty-mini">历史项目加载失败</div>`;
  }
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
      await loadProjects();
      if (!isActiveStatus(project.status)) stopPolling();
    } catch (error) {
      stopPolling();
      setMessage(error.message, "error");
    }
  }, 1800);
}

function stopPolling() {
  if (pollTimer) {
    window.clearInterval(pollTimer);
    pollTimer = null;
  }
}

function renderProject(project) {
  currentProjectId = project.project_id;
  projectIdLabel.textContent = project.project_id;
  setProgress(project.status);
  setMessage(project.error || statusMessage(project.status), stateForStatus(project.status));

  if (!project.analysis) {
    emptyState.classList.remove("hidden");
    resultContent.classList.add("hidden");
    emptyState.querySelector("strong").textContent = statusLabel(project.status);
    emptyState.querySelector("span").textContent = project.error || statusMessage(project.status);
    return;
  }

  const analysis = project.analysis;
  emptyState.classList.add("hidden");
  resultContent.classList.remove("hidden");

  setText("#sdkName", analysis.sdk_name || "未识别");
  setText("#platformName", analysis.language_or_platform || "未识别");
  setText("#materialType", analysis.material_type || "未识别");
  setText("#summaryText", analysis.summary || "");
  renderInstallation(analysis.installation || []);
  renderApis(analysis.core_apis || []);
  renderRoadmap("#techRouteList", analysis.technical_route || [], "layer", "recommendation", "implementation_steps", "reasoning");
  renderRoadmap("#roadmapList", analysis.development_roadmap || [], "phase", "goal", "tasks");
  setExportLinks(project.project_id);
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
  submitButton.textContent = isBusy ? "处理中..." : "开始处理";
}

function setMessage(text, state) {
  message.textContent = text;
  statusBadge.className = `badge ${state || ""}`;
  statusBadge.textContent = state === "busy" ? "处理中" : state === "done" ? "已完成" : state === "error" ? "出错" : "待上传";
}

function setProgress(status) {
  const widths = { uploaded: "18%", extracting: "45%", analyzing: "72%", completed: "100%", failed: "100%" };
  progressBar.style.width = widths[status] || "0";
}

function isActiveStatus(status) {
  return ["uploaded", "extracting", "analyzing"].includes(status);
}

function statusLabel(status) {
  return { uploaded: "已创建", extracting: "提取中", analyzing: "分析中", completed: "已完成", failed: "失败" }[status] || status;
}

function statusMessage(status) {
  return {
    uploaded: "项目已创建，等待后台任务开始。",
    extracting: "正在识别文件类型并提取文本。",
    analyzing: "正在调用 AI 分析 SDK 材料。",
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
