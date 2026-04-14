const state = {
  baseUrl: localStorage.getItem("askmydocs.baseUrl") || "http://localhost:8000",
  token: localStorage.getItem("askmydocs.token") || "",
  apiKey: localStorage.getItem("askmydocs.apiKey") || "",
  kbId: null,
  sessionId: null,
  isRecording: false,
  mediaRecorder: null,
  audioChunks: [],
};

const els = {
  kbList: document.querySelector("#kbList"),
  kbForm: document.querySelector("#kbForm"),
  kbName: document.querySelector("#kbName"),
  chatLog: document.querySelector("#chatLog"),
  chatForm: document.querySelector("#chatForm"),
  questionInput: document.querySelector("#questionInput"),
  docInput: document.querySelector("#docInput"),
  sessionHint: document.querySelector("#sessionHint"),
  baseUrlInput: document.querySelector("#baseUrlInput"),
  tokenInput: document.querySelector("#tokenInput"),
  apiKeyInput: document.querySelector("#apiKeyInput"),
  saveConfigBtn: document.querySelector("#saveConfigBtn"),
  voiceBtn: document.querySelector("#voiceBtn"),
  messageTemplate: document.querySelector("#messageTemplate"),
  themeToggle: document.querySelector("#themeToggle"),
};

function fmtNow() {
  return new Date().toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" });
}

function authHeaders(json = true) {
  const headers = {};
  if (json) headers["Content-Type"] = "application/json";
  if (state.token) {
    headers.Authorization = `Bearer ${state.token}`;
  } else if (state.apiKey) {
    headers["X-API-Key"] = state.apiKey;
  }
  return headers;
}

async function api(path, options = {}) {
  const url = `${state.baseUrl}${path}`;
  const res = await fetch(url, options);
  const contentType = res.headers.get("content-type") || "";
  const data = contentType.includes("application/json") ? await res.json() : await res.text();

  if (!res.ok) {
    const message = data?.message || data?.detail?.message || data?.detail || "请求失败";
    throw new Error(typeof message === "string" ? message : JSON.stringify(message));
  }
  return data;
}

function appendMessage(role, content, sources = []) {
  const node = els.messageTemplate.content.cloneNode(true);
  node.querySelector(".role").textContent = role === "user" ? "你" : "AI 助手";
  node.querySelector(".time").textContent = fmtNow();
  node.querySelector(".content").textContent = content;

  const sourceEl = node.querySelector(".sources");
  if (Array.isArray(sources) && sources.length > 0) {
    sourceEl.innerHTML = "";
    sources.slice(0, 3).forEach((src) => {
      const li = document.createElement("li");
      li.textContent = `${src.filename || "unknown"} - 第${src.chunk_index ?? "?"}段`;
      sourceEl.appendChild(li);
    });
  } else {
    sourceEl.remove();
  }

  els.chatLog.appendChild(node);
  els.chatLog.scrollTop = els.chatLog.scrollHeight;
}

function appendStreamingMessage() {
  const node = els.messageTemplate.content.cloneNode(true);
  node.querySelector(".role").textContent = "AI 助手";
  node.querySelector(".time").textContent = fmtNow();
  const contentEl = node.querySelector(".content");
  const sourcesEl = node.querySelector(".sources");
  sourcesEl.innerHTML = "";
  els.chatLog.appendChild(node);
  els.chatLog.scrollTop = els.chatLog.scrollHeight;
  return { contentEl, sourcesEl };
}

async function loadKbs() {
  els.kbList.innerHTML = "";
  try {
    const data = await api("/api/kb", { headers: authHeaders(false) });
    data.forEach((kb) => {
      const li = document.createElement("li");
      const btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = kb.name;
      btn.className = kb.id === state.kbId ? "active" : "";
      btn.addEventListener("click", () => selectKb(kb.id, kb.name));
      li.appendChild(btn);
      els.kbList.appendChild(li);
    });
  } catch (err) {
    appendMessage("assistant", `加载知识库失败：${err.message}`);
  }
}

async function selectKb(kbId, kbName) {
  state.kbId = kbId;
  state.sessionId = null;
  els.sessionHint.textContent = `已选择知识库：${kbName}，准备创建会话...`;
  [...els.kbList.querySelectorAll("button")].forEach((btn) => {
    btn.classList.toggle("active", btn.textContent === kbName);
  });
  await createSession();
}

async function createSession() {
  if (!state.kbId) return;
  try {
    const payload = { title: `会话 ${new Date().toLocaleDateString("zh-CN")}` };
    const data = await api(`/api/kb/${state.kbId}/sessions`, {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify(payload),
    });
    state.sessionId = data.id;
    els.sessionHint.textContent = `会话已创建：#${state.sessionId}`;
  } catch (err) {
    appendMessage("assistant", `创建会话失败：${err.message}`);
  }
}

async function sendQuestion(question) {
  if (!state.kbId) {
    appendMessage("assistant", "请先创建或选择知识库。");
    return;
  }
  if (!state.sessionId) {
    await createSession();
  }

  appendMessage("user", question);
  const { contentEl, sourcesEl } = appendStreamingMessage();

  try {
    const res = await fetch(`${state.baseUrl}/api/sessions/${state.sessionId}/chat?stream=true`, {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({ question }),
    });

    if (!res.ok || !res.body) {
      const failMsg = await res.text();
      throw new Error(failMsg || "流式请求失败");
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      let idx;
      while ((idx = buffer.indexOf("\n\n")) >= 0) {
        const chunk = buffer.slice(0, idx);
        buffer = buffer.slice(idx + 2);

        const line = chunk
          .split("\n")
          .find((l) => l.startsWith("data:"));
        if (!line) continue;

        const payloadStr = line.slice(5).trim();
        if (!payloadStr) continue;

        const payload = JSON.parse(payloadStr);
        if (payload.type === "delta") {
          contentEl.textContent += payload.data;
        }
        if (payload.type === "sources") {
          sourcesEl.innerHTML = "";
          (payload.data || []).slice(0, 3).forEach((src) => {
            const li = document.createElement("li");
            li.textContent = `${src.filename || "unknown"} - 第${src.chunk_index ?? "?"}段`;
            sourcesEl.appendChild(li);
          });
        }
        if (payload.type === "error") {
          contentEl.textContent += `\n[错误] ${payload.message}`;
        }
      }

      els.chatLog.scrollTop = els.chatLog.scrollHeight;
    }
  } catch (err) {
    contentEl.textContent = `请求失败：${err.message}`;
  }
}

async function uploadDocument(file) {
  if (!state.kbId) {
    appendMessage("assistant", "请先选择知识库再上传文档。");
    return;
  }
  const form = new FormData();
  form.append("file", file);

  try {
    const data = await api(`/api/kb/${state.kbId}/documents`, {
      method: "POST",
      headers: authHeaders(false),
      body: form,
    });
    appendMessage("assistant", `文档已上传：${data.filename}（id: ${data.id}，状态: ${data.status}）`);
  } catch (err) {
    appendMessage("assistant", `文档上传失败：${err.message}`);
  }
}

async function ensureVoiceFileExt(file) {
  const name = file.name || "voice.webm";
  const lower = name.toLowerCase();
  if (lower.endsWith(".wav") || lower.endsWith(".mp3") || lower.endsWith(".m4a")) {
    return file;
  }

  if (window.AudioContext || window.webkitAudioContext) {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    const audioCtx = new Ctx();
    const arrayBuffer = await file.arrayBuffer();
    const decoded = await audioCtx.decodeAudioData(arrayBuffer);
    const wav = audioBufferToWav(decoded);
    return new File([wav], "voice.wav", { type: "audio/wav" });
  }

  return new File([file], "voice.wav", { type: "audio/wav" });
}

function audioBufferToWav(buffer) {
  const channels = buffer.numberOfChannels;
  const sampleRate = buffer.sampleRate;
  const samples = buffer.length;
  const bytesPerSample = 2;
  const blockAlign = channels * bytesPerSample;
  const byteRate = sampleRate * blockAlign;
  const dataSize = samples * blockAlign;
  const wavBuffer = new ArrayBuffer(44 + dataSize);
  const view = new DataView(wavBuffer);

  let offset = 0;
  const writeStr = (s) => {
    for (let i = 0; i < s.length; i += 1) {
      view.setUint8(offset + i, s.charCodeAt(i));
    }
    offset += s.length;
  };

  writeStr("RIFF");
  view.setUint32(offset, 36 + dataSize, true);
  offset += 4;
  writeStr("WAVE");
  writeStr("fmt ");
  view.setUint32(offset, 16, true);
  offset += 4;
  view.setUint16(offset, 1, true);
  offset += 2;
  view.setUint16(offset, channels, true);
  offset += 2;
  view.setUint32(offset, sampleRate, true);
  offset += 4;
  view.setUint32(offset, byteRate, true);
  offset += 4;
  view.setUint16(offset, blockAlign, true);
  offset += 2;
  view.setUint16(offset, 16, true);
  offset += 2;
  writeStr("data");
  view.setUint32(offset, dataSize, true);
  offset += 4;

  const channelData = [];
  for (let c = 0; c < channels; c += 1) {
    channelData.push(buffer.getChannelData(c));
  }

  let pos = offset;
  for (let i = 0; i < samples; i += 1) {
    for (let c = 0; c < channels; c += 1) {
      let sample = Math.max(-1, Math.min(1, channelData[c][i]));
      sample = sample < 0 ? sample * 0x8000 : sample * 0x7fff;
      view.setInt16(pos, Math.round(sample), true);
      pos += 2;
    }
  }

  return new Blob([wavBuffer], { type: "audio/wav" });
}

async function startOrStopVoice() {
  if (!state.isRecording) {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream);
      state.audioChunks = [];
      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) state.audioChunks.push(event.data);
      };
      recorder.onstop = async () => {
        const blob = new Blob(state.audioChunks, { type: "audio/webm" });
        try {
          const rawFile = new File([blob], "voice.webm", { type: "audio/webm" });
          const file = await ensureVoiceFileExt(rawFile);
          const form = new FormData();
          form.append("file", file);

          const data = await api("/api/voice/stt", {
            method: "POST",
            headers: authHeaders(false),
            body: form,
          });
          els.questionInput.value = data.text || "";
        } catch (err) {
          appendMessage("assistant", `语音识别失败：${err.message}`);
        }
      };

      recorder.start();
      state.mediaRecorder = recorder;
      state.isRecording = true;
      els.voiceBtn.textContent = "停止录音";
    } catch (err) {
      appendMessage("assistant", `无法启用麦克风：${err.message}`);
    }
    return;
  }

  state.mediaRecorder.stop();
  state.isRecording = false;
  els.voiceBtn.textContent = "语音识别";
}

function loadConfigToForm() {
  els.baseUrlInput.value = state.baseUrl;
  els.tokenInput.value = state.token;
  els.apiKeyInput.value = state.apiKey;
}

function saveConfig() {
  state.baseUrl = els.baseUrlInput.value.trim() || "http://localhost:8000";
  state.token = els.tokenInput.value.trim();
  state.apiKey = els.apiKeyInput.value.trim();
  localStorage.setItem("askmydocs.baseUrl", state.baseUrl);
  localStorage.setItem("askmydocs.token", state.token);
  localStorage.setItem("askmydocs.apiKey", state.apiKey);
  appendMessage("assistant", "配置已保存。若鉴权信息正确，可直接创建知识库并开始对话。");
  loadKbs();
}

function initTheme() {
  const saved = localStorage.getItem("askmydocs.theme");
  if (saved) document.body.dataset.theme = saved;
}

function toggleTheme() {
  const next = document.body.dataset.theme === "dusk" ? "" : "dusk";
  if (next) {
    document.body.dataset.theme = next;
    localStorage.setItem("askmydocs.theme", next);
  } else {
    delete document.body.dataset.theme;
    localStorage.removeItem("askmydocs.theme");
  }
}

els.kbForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const name = els.kbName.value.trim();
  if (!name) return;

  try {
    await api("/api/kb", {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({ name }),
    });
    els.kbName.value = "";
    await loadKbs();
  } catch (err) {
    appendMessage("assistant", `创建知识库失败：${err.message}`);
  }
});

els.chatForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const question = els.questionInput.value.trim();
  if (!question) return;
  els.questionInput.value = "";
  await sendQuestion(question);
});

els.docInput.addEventListener("change", async () => {
  const file = els.docInput.files?.[0];
  if (!file) return;
  await uploadDocument(file);
  els.docInput.value = "";
});

els.saveConfigBtn.addEventListener("click", saveConfig);
els.voiceBtn.addEventListener("click", startOrStopVoice);
els.themeToggle.addEventListener("click", toggleTheme);

initTheme();
loadConfigToForm();
loadKbs();
appendMessage(
  "assistant",
  "欢迎使用 AskMyDocs。先在下方填入 JWT 或 API Key，点击保存，然后创建知识库、上传文档并开始问答。",
);
