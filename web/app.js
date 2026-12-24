const state = {
  config: {
    version: "0.3.7",
    default_output: "",
    bitrates: [96, 128, 192, 320],
  },
  view: "search",
  provider: "rss",
  episodes: [],
  selected: new Set(),
  isSearching: false,
  isDownloading: false,
  jobs: [],
  toastTimer: null,
  audition: {
    index: null,
    episode: null,
    lyricLines: [],
    lyricIndex: -1,
    lyricSource: "",
    lyricToken: 0,
    lyricFrame: null,
  },
};

const elements = {
  versionTag: document.querySelector("#versionTag"),
  viewTabs: Array.from(document.querySelectorAll(".view-tab")),
  searchView: document.querySelector("#searchView"),
  resultsView: document.querySelector("#resultsView"),
  backToSearchBtn: document.querySelector("#backToSearchBtn"),
  emptySearchBtn: document.querySelector("#emptySearchBtn"),
  providerTabs: Array.from(document.querySelectorAll(".provider-tab")),
  rssPanel: document.querySelector("#rssPanel"),
  officialPanel: document.querySelector("#officialPanel"),
  rssContent: document.querySelector("#rssContent"),
  officialContent: document.querySelector("#officialContent"),
  searchForm: document.querySelector("#searchForm"),
  query: document.querySelector("#query"),
  artist: document.querySelector("#artist"),
  album: document.querySelector("#album"),
  aliases: document.querySelector("#aliases"),
  searchBtn: document.querySelector("#searchBtn"),
  officialQuery: document.querySelector("#officialQuery"),
  officialSearchLink: document.querySelector("#officialSearchLink"),
  qqLinkBlock: document.querySelector("#qqLinkBlock"),
  neteaseLinkBlock: document.querySelector("#neteaseLinkBlock"),
  qqShareLink: document.querySelector("#qqShareLink"),
  qqOpenBtn: document.querySelector("#qqOpenBtn"),
  neteaseShareLink: document.querySelector("#neteaseShareLink"),
  neteaseEmbedBtn: document.querySelector("#neteaseEmbedBtn"),
  neteaseEmbedWrap: document.querySelector("#neteaseEmbedWrap"),
  neteasePlayer: document.querySelector("#neteasePlayer"),
  resultCount: document.querySelector("#resultCount"),
  bitrateCurrent: document.querySelector("#bitrateCurrent"),
  bitrateInputs: Array.from(document.querySelectorAll('input[name="bitrate"]')),
  outputDir: document.querySelector("#outputDir"),
  overwriteToggle: document.querySelector("#overwriteToggle"),
  resultsEmpty: document.querySelector("#resultsEmpty"),
  resultsLoading: document.querySelector("#resultsLoading"),
  resultsArea: document.querySelector("#resultsArea"),
  resultsList: document.querySelector("#resultsList"),
  selectAll: document.querySelector("#selectAll"),
  downloadSelectedBtn: document.querySelector("#downloadSelectedBtn"),
  selectedCount: document.querySelector("#selectedCount"),
  queueSection: document.querySelector("#queueSection"),
  queueSummary: document.querySelector("#queueSummary"),
  queueList: document.querySelector("#queueList"),
  officialTitle: document.querySelector("#officialTitle"),
  officialHeadline: document.querySelector("#officialHeadline"),
  officialDescription: document.querySelector("#officialDescription"),
  officialStageLink: document.querySelector("#officialStageLink"),
  officialVinylText: document.querySelector("#officialVinylText"),
  auditionBar: document.querySelector("#auditionBar"),
  auditionTitle: document.querySelector("#auditionTitle"),
  auditionMeta: document.querySelector("#auditionMeta"),
  auditionLyric: document.querySelector("#auditionLyric"),
  auditionLyricText: document.querySelector("#auditionLyricText"),
  auditionToggle: document.querySelector("#auditionToggle"),
  auditionClose: document.querySelector("#auditionClose"),
  auditionAudio: document.querySelector("#auditionAudio"),
  auditionCurrent: document.querySelector("#auditionCurrent"),
  auditionDuration: document.querySelector("#auditionDuration"),
  auditionSeek: document.querySelector("#auditionSeek"),
  toast: document.querySelector("#toast"),
};

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function formatBytes(value) {
  const bytes = Number(value);
  if (!Number.isFinite(bytes) || bytes <= 0) return "";
  const units = ["B", "KB", "MB", "GB"];
  let size = bytes;
  let index = 0;
  while (size >= 1000 && index < units.length - 1) {
    size /= 1000;
    index += 1;
  }
  const digits = index === 0 ? 0 : size >= 100 ? 0 : 1;
  return `${size.toFixed(digits)} ${units[index]}`;
}

function formatType(contentType) {
  const raw = String(contentType || "").toLowerCase();
  if (!raw) return "";
  if (raw.includes("mpeg") || raw.includes("mp3")) return "MP3 来源";
  if (raw.includes("m4a") || raw.includes("mp4")) return "M4A 来源";
  if (raw.includes("aac")) return "AAC 来源";
  if (raw.includes("ogg")) return "OGG 来源";
  if (raw.includes("wav")) return "WAV 来源";
  if (raw.includes("flac")) return "FLAC 来源";
  return raw.split("/").pop().slice(0, 12).toUpperCase();
}

function formatTime(seconds) {
  const value = Number(seconds);
  if (!Number.isFinite(value) || value <= 0) return "00:00";
  const whole = Math.floor(value);
  const hours = Math.floor(whole / 3600);
  const minutes = Math.floor((whole % 3600) / 60);
  const secs = whole % 60;
  if (hours > 0) {
    return `${hours}:${String(minutes).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
  }
  return `${String(minutes).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

function formatProgressStage(stage) {
  const labels = {
    queued: "排队中",
    preparing: "准备中",
    downloading: "下载中",
    converting: "转换中",
    verifying: "校验中",
    complete: "已完成",
    skipped: "已跳过",
    failed: "失败",
  };
  return labels[stage] || "处理中";
}

function delay(ms) {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

function showToast(message, duration = 3200) {
  window.clearTimeout(state.toastTimer);
  elements.toast.textContent = message;
  elements.toast.classList.add("is-visible");
  state.toastTimer = window.setTimeout(() => {
    elements.toast.classList.remove("is-visible");
  }, duration);
}

async function apiFetch(path, options = {}) {
  const request = {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
  };
  const response = await fetch(path, request);
  let payload;
  try {
    payload = await response.json();
  } catch {
    throw new Error(`服务返回了无法解析的响应（${response.status}）`);
  }
  if (!response.ok) {
    throw new Error(payload.error || `请求失败（${response.status}）`);
  }
  return payload;
}

function getBitrate() {
  const checked = elements.bitrateInputs.find((input) => input.checked);
  return checked ? Number(checked.value) : 128;
}

function getOutputDir() {
  return elements.outputDir.value.trim() || state.config.default_output;
}

function setView(view) {
  const target = view === "results" ? "results" : "search";
  state.view = target;
  elements.searchView.hidden = target !== "search";
  elements.resultsView.hidden = target !== "results";
  elements.viewTabs.forEach((tab) => {
    const active = tab.dataset.view === target;
    tab.classList.toggle("is-active", active);
    tab.setAttribute("aria-selected", active ? "true" : "false");
  });
  window.scrollTo({ top: 0, behavior: "auto" });
}

function setSearching(searching) {
  state.isSearching = searching;
  elements.searchBtn.disabled = searching;
  elements.searchBtn.querySelector("span").textContent = searching ? "正在搜索…" : "搜索公开音频";
}

function setEmptyState(title, description) {
  elements.resultsEmpty.querySelector("h3").textContent = title;
  elements.resultsEmpty.querySelector("p").textContent = description;
  elements.resultsEmpty.hidden = false;
  elements.resultsArea.hidden = true;
  elements.resultsLoading.hidden = true;
  elements.resultCount.textContent = "0 条结果";
}

function renderResults(episodes) {
  stopAudition();
  state.episodes = episodes;
  state.selected.clear();
  elements.selectAll.checked = false;
  elements.selectAll.indeterminate = false;
  elements.resultsList.innerHTML = episodes
    .map((episode) => {
      const author = episode.author ? `播客/演唱：${episode.author}` : "演唱者未标注";
      const size = formatBytes(episode.declared_length);
      const sourceType = formatType(episode.enclosure_type);
      return `
        <article class="result-card" data-index="${Number(episode.index)}">
          <label class="check-line result-check" aria-label="选择 ${escapeHtml(episode.title)}">
            <input class="result-checkbox" type="checkbox" data-index="${Number(episode.index)}">
            <span class="check-box"></span>
          </label>
          <span class="result-index">${String(Number(episode.index)).padStart(2, "0")}</span>
          <div class="result-body">
            <h3 title="${escapeHtml(episode.title)}">${escapeHtml(episode.title)}</h3>
            <p class="result-meta">
              <span class="meta-title">${escapeHtml(episode.podcast || "公开播客")}</span>
              <span>${escapeHtml(author)}</span>
              ${size ? `<span>${escapeHtml(size)}</span>` : ""}
            </p>
            <div class="result-tags">
              <span class="tag">公开 RSS</span>
              ${sourceType ? `<span class="tag tag-neutral">${escapeHtml(sourceType)}</span>` : ""}
            </div>
          </div>
          <div class="result-actions">
            <button class="btn-mini audition-button" type="button" data-index="${Number(episode.index)}" aria-label="试听 ${escapeHtml(episode.title)}">
              <svg viewBox="0 0 24 24" aria-hidden="true"><path class="listen-play-icon" d="M8 5.5v13l10.5-6.5L8 5.5Z"/><path class="listen-pause-icon" d="M7 5h3.5v14H7zM13.5 5H17v14h-3.5z"/></svg>
              <span>试听</span>
            </button>
            <span class="result-bitrate" data-bitrate-label title="当前输出码率">${getBitrate()} kbps</span>
            <button class="btn-mini single-download" type="button" data-index="${Number(episode.index)}">下载此条</button>
          </div>
        </article>
      `;
    })
    .join("");
  elements.resultCount.textContent = `${episodes.length} 条结果`;
  elements.resultsEmpty.hidden = true;
  elements.resultsLoading.hidden = true;
  elements.resultsArea.hidden = false;
  updateSelectionUI();
}

function updateSelectionUI() {
  elements.selectedCount.textContent = String(state.selected.size);
  elements.downloadSelectedBtn.disabled = state.isDownloading || state.selected.size === 0;
  elements.selectAll.checked =
    state.episodes.length > 0 && state.selected.size === state.episodes.length;
  elements.selectAll.indeterminate =
    state.selected.size > 0 && state.selected.size < state.episodes.length;
  elements.resultsList.querySelectorAll(".result-card").forEach((card) => {
    const index = Number(card.dataset.index);
    const checkbox = card.querySelector(".result-checkbox");
    const selected = state.selected.has(index);
    card.classList.toggle("is-selected", selected);
    if (checkbox) checkbox.checked = selected;
  });
  elements.resultsList.querySelectorAll(".single-download").forEach((button) => {
    button.disabled = state.isDownloading;
  });
}

function updateAuditionButtons() {
  const activeIndex = state.audition.index;
  const audio = elements.auditionAudio;
  const playing = activeIndex !== null && !audio.paused && !audio.ended;
  elements.resultsList.querySelectorAll(".result-card").forEach((card) => {
    const active = activeIndex !== null && Number(card.dataset.index) === activeIndex;
    card.classList.toggle("is-auditioning", active);
  });
  elements.resultsList.querySelectorAll(".audition-button").forEach((button) => {
    const active = activeIndex !== null && Number(button.dataset.index) === activeIndex;
    const label = button.querySelector("span");
    button.classList.toggle("is-playing", active && playing);
    button.setAttribute("aria-pressed", active && playing ? "true" : "false");
    if (label) label.textContent = active && playing ? "暂停" : active ? "继续试听" : "试听";
  });
  elements.auditionBar.classList.toggle("is-playing", playing);
  elements.auditionToggle.setAttribute("aria-label", playing ? "暂停试听" : "播放试听");
}

function setLyricLine(text, mode = "idle", tooltip = "") {
  elements.auditionLyricText.textContent = text;
  elements.auditionLyric.dataset.state = mode;
  elements.auditionLyric.title = tooltip || text;
}

function showCurrentLyric(text) {
  elements.auditionLyricText.textContent = text;
  elements.auditionLyric.dataset.state = "current";
  elements.auditionLyric.title = state.audition.lyricSource
    ? `歌词来源：${state.audition.lyricSource}｜${text}`
    : text;
  elements.auditionLyric.classList.remove("is-swap");
  void elements.auditionLyric.offsetWidth;
  elements.auditionLyric.classList.add("is-swap");
}

function stopLyricLoop() {
  if (state.audition.lyricFrame !== null) {
    window.cancelAnimationFrame(state.audition.lyricFrame);
    state.audition.lyricFrame = null;
  }
}

function findLyricIndex(lines, currentTime) {
  let low = 0;
  let high = lines.length - 1;
  let found = -1;
  while (low <= high) {
    const middle = (low + high) >> 1;
    const moment = Number(lines[middle].time);
    if (moment <= currentTime + 0.08) {
      found = middle;
      low = middle + 1;
    } else {
      high = middle - 1;
    }
  }
  return found;
}

function updateAuditionLyric(force = false) {
  const lines = state.audition.lyricLines;
  if (state.audition.index === null || !lines.length) return;
  const audio = elements.auditionAudio;
  const current = Number.isFinite(audio.currentTime) ? audio.currentTime : 0;
  const index = findLyricIndex(lines, current);
  if (index < 0) {
    if (state.audition.lyricIndex !== -1 || force) {
      state.audition.lyricIndex = -1;
      setLyricLine(
        "♪ 前奏…",
        "intro",
        state.audition.lyricSource ? `歌词来源：${state.audition.lyricSource}` : "在线同步歌词"
      );
    }
    return;
  }
  if (!force && index === state.audition.lyricIndex) return;
  state.audition.lyricIndex = index;
  showCurrentLyric(String(lines[index].text || "♪"));
}

function startLyricLoop() {
  stopLyricLoop();
  if (!state.audition.lyricLines.length) return;
  const tick = () => {
    const audio = elements.auditionAudio;
    if (
      state.audition.index === null ||
      audio.paused ||
      audio.ended ||
      !state.audition.lyricLines.length
    ) {
      state.audition.lyricFrame = null;
      return;
    }
    updateAuditionLyric();
    state.audition.lyricFrame = window.requestAnimationFrame(tick);
  };
  state.audition.lyricFrame = window.requestAnimationFrame(tick);
}

function resetAuditionLyrics(message = "正在搜索同步歌词…", mode = "loading") {
  stopLyricLoop();
  state.audition.lyricLines = [];
  state.audition.lyricIndex = -1;
  state.audition.lyricSource = "";
  elements.auditionLyric.classList.remove("is-swap");
  setLyricLine(message, mode, "在线同步歌词");
}

async function fetchAuditionLyrics(episode) {
  const token = ++state.audition.lyricToken;
  resetAuditionLyrics("正在搜索同步歌词…", "loading");
  const params = new URLSearchParams({ title: episode.title || "" });
  const artist = episode.author || episode.podcast || "";
  if (artist) params.set("artist", artist);
  try {
    const payload = await apiFetch(`/api/lyrics?${params.toString()}`);
    if (token !== state.audition.lyricToken || state.audition.index === null) return;
    const lines = (Array.isArray(payload.lines) ? payload.lines : [])
      .map((line) => ({
        time: Number(line?.time),
        text: String(line?.text || "").trim(),
      }))
      .filter((line) => Number.isFinite(line.time) && line.time >= 0 && line.text)
      .sort((left, right) => left.time - right.time);
    if (!lines.length) {
      if (payload.plain_available) {
        setLyricLine("仅找到文本歌词，暂无同步时间轴", "empty", "可在音乐平台查看完整歌词");
      } else {
        setLyricLine("暂未找到这首歌的同步歌词", "empty", "已在线检索公开歌词库");
      }
      return;
    }
    state.audition.lyricLines = lines;
    state.audition.lyricSource = String(payload.source || "在线歌词");
    state.audition.lyricIndex = -1;
    updateAuditionLyric(true);
    const audio = elements.auditionAudio;
    if (!audio.paused && !audio.ended) startLyricLoop();
  } catch (error) {
    if (token !== state.audition.lyricToken || state.audition.index === null) return;
    setLyricLine("歌词搜索暂时不可用", "empty", "请检查网络后重试");
  }
}

function playAuditionAudio() {
  const audio = elements.auditionAudio;
  if (!audio.src) return;
  const playPromise = audio.play();
  if (playPromise && typeof playPromise.catch === "function") {
    playPromise.catch((error) => {
      if (error && error.name === "NotAllowedError") {
        showToast("浏览器阻止了试听播放，请点击底部播放按钮重试。");
        updateAuditionButtons();
      }
    });
  }
}

function stopAudition() {
  const audio = elements.auditionAudio;
  if (!audio) return;
  state.audition.lyricToken += 1;
  stopLyricLoop();
  state.audition.index = null;
  state.audition.episode = null;
  state.audition.lyricLines = [];
  state.audition.lyricIndex = -1;
  state.audition.lyricSource = "";
  elements.auditionLyric.classList.remove("is-swap");
  setLyricLine("开始试听后显示同步歌词", "idle", "在线同步歌词");
  audio.pause();
  audio.removeAttribute("src");
  audio.load();
  elements.auditionBar.hidden = true;
  elements.auditionBar.classList.remove("is-playing");
  elements.auditionCurrent.textContent = "00:00";
  elements.auditionDuration.textContent = "00:00";
  elements.auditionSeek.value = "0";
  document.body.classList.remove("has-audition");
  updateAuditionButtons();
}

function startAudition(episode) {
  const index = Number(episode.index);
  const audio = elements.auditionAudio;
  if (state.audition.index === index) {
    if (audio.paused) playAuditionAudio();
    else audio.pause();
    return;
  }
  stopAudition();
  state.audition.index = index;
  state.audition.episode = episode;
  const author = episode.author ? `作者：${episode.author}` : "演唱者未标注";
  elements.auditionTitle.textContent = episode.title;
  elements.auditionMeta.textContent = `${episode.podcast || "公开播客"} · ${author}`;
  elements.auditionCurrent.textContent = "00:00";
  elements.auditionDuration.textContent = "00:00";
  elements.auditionSeek.value = "0";
  elements.auditionBar.hidden = false;
  document.body.classList.add("has-audition");
  audio.src = `/api/preview?url=${encodeURIComponent(episode.enclosure_url)}`;
  audio.load();
  updateAuditionButtons();
  fetchAuditionLyrics(episode);
  playAuditionAudio();
}

function handleAuditionToggle() {
  if (state.audition.index === null) return;
  if (elements.auditionAudio.paused) playAuditionAudio();
  else elements.auditionAudio.pause();
}

function updateAuditionTime() {
  if (state.audition.index === null) return;
  const audio = elements.auditionAudio;
  const duration = Number.isFinite(audio.duration) ? audio.duration : 0;
  elements.auditionCurrent.textContent = formatTime(audio.currentTime);
  elements.auditionDuration.textContent = formatTime(duration);
  if (duration > 0) {
    elements.auditionSeek.value = String(Math.min(100, (audio.currentTime / duration) * 100));
  }
}

function handleAuditionSeek(event) {
  const audio = elements.auditionAudio;
  const duration = audio.duration;
  if (!Number.isFinite(duration) || duration <= 0) return;
  const target = duration * (Number(event.target.value) / 100);
  audio.currentTime = target;
  elements.auditionCurrent.textContent = formatTime(target);
  updateAuditionLyric(true);
}

function handleAuditionError() {
  if (state.audition.index === null) return;
  const title = state.audition.episode?.title || "该音频";
  showToast(`“${title}”暂时无法试听，可能地址已过期或浏览器不支持该格式；可直接下载后用本地播放器查看。`, 5600);
  stopAudition();
}

async function handleSearch(event) {
  event.preventDefault();
  if (state.isSearching) return;
  const query = elements.query.value.trim();
  if (!query) {
    showToast("请输入歌曲、戏曲或曲艺名称。");
    elements.query.focus();
    return;
  }
  setSearching(true);
  stopAudition();
  setView("results");
  elements.resultsEmpty.hidden = true;
  elements.resultsArea.hidden = true;
  elements.resultsLoading.hidden = false;
  elements.resultCount.textContent = "搜索中";
  try {
    const payload = await apiFetch("/api/search", {
      method: "POST",
      body: JSON.stringify({
        query,
        artist: elements.artist.value.trim(),
        album: elements.album.value.trim(),
        aliases: elements.aliases.value.trim(),
      }),
    });
    const episodes = Array.isArray(payload.episodes) ? payload.episodes : [];
    const errors = Array.isArray(payload.errors) ? payload.errors : [];
    if (episodes.length === 0) {
      const hint = errors.length
        ? "部分公开来源暂时不可用，或目录中没有匹配条目。可以尝试简化曲名、填写别名或直接提供公开专辑 ID。"
        : "没有找到匹配的公开音频。可以尝试简化曲名、填写曲目别名，或提供公开专辑 ID / RSS。";
      setEmptyState("暂时没有找到匹配结果", hint);
      if (errors.length) showToast(`来源提示：${errors[0].slice(0, 150)}`, 5200);
      return;
    }
    renderResults(episodes);
    if (errors.length) showToast(`已找到 ${episodes.length} 条；部分来源提示：${errors[0].slice(0, 130)}`, 5200);
  } catch (error) {
    setEmptyState("搜索没有完成", "请确认本地服务仍在运行，或稍后再试。");
    elements.resultCount.textContent = "搜索失败";
    showToast(error.message || "搜索失败。", 4800);
  } finally {
    setSearching(false);
  }
}

function createQueueItem(episode, bitrate, outputDir) {
  const element = document.createElement("article");
  element.className = "queue-item";
  element.innerHTML = `
    <div class="queue-top">
      <div>
        <div class="queue-title">${escapeHtml(episode.title)}</div>
        <div class="queue-meta">${bitrate} kbps · MP3 · ${escapeHtml(outputDir)}</div>
      </div>
      <span class="queue-status">排队中</span>
    </div>
    <div class="progress-track"><div class="progress-fill"></div></div>
    <p class="queue-detail">等待开始…</p>
  `;
  elements.queueList.appendChild(element);
  if (state.jobs.length === 0) elements.queueSection.hidden = false;
  const item = { element, job: { status: "queued", stage: "queued", progress: 0 } };
  state.jobs.push(item);
  renderQueueItem(item, item.job);
  updateQueueSummary();
  return item;
}

function renderQueueItem(item, job) {
  item.job = { ...item.job, ...job };
  const current = item.job;
  const progress = Math.max(0, Math.min(100, Number(current.progress) || 0));
  const statusLabel = formatProgressStage(current.stage || current.status);
  const element = item.element;
  element.classList.toggle("is-failed", current.status === "failed");
  element.classList.toggle("is-skipped", current.status === "skipped");
  element.classList.toggle("is-complete", current.status === "complete");
  element.querySelector(".queue-status").textContent =
    current.status === "running" ? `${statusLabel} ${progress}%` : statusLabel;
  element.querySelector(".progress-fill").style.width = `${progress}%`;

  const detail = element.querySelector(".queue-detail");
  detail.classList.toggle("is-error", current.status === "failed");
  updateQueueSummary();
  if (current.status === "failed") {
    detail.textContent = current.error || "下载失败。";
    return;
  }
  if (current.status === "complete") {
    const bytes = formatBytes(current.result?.output_bytes);
    detail.textContent = `已保存：${current.output_path || current.filename || ""}${bytes ? ` · ${bytes}` : ""}`;
    return;
  }
  if (current.status === "skipped") {
    detail.textContent = `${current.message || "同名文件已存在。"} ${current.output_path || ""}`;
    return;
  }
  if (current.stage === "downloading") {
    const downloaded = formatBytes(current.bytes_downloaded) || "0 B";
    const total = formatBytes(current.bytes_total);
    detail.textContent = total ? `已下载 ${downloaded} / ${total}` : `已下载 ${downloaded}`;
    return;
  }
  if (current.stage === "converting") {
    detail.textContent = `正在重新编码为 MP3（${current.bitrate || getBitrate()} kbps）…`;
    return;
  }
  if (current.stage === "verifying") {
    detail.textContent = "正在完整解码校验输出文件…";
    return;
  }
  if (current.stage === "preparing") {
    detail.textContent = "正在准备临时文件并连接公开音频源…";
    return;
  }
  detail.textContent = "等待开始…";
}

function updateQueueSummary() {
  const total = state.jobs.length;
  const done = state.jobs.filter((item) =>
    ["complete", "failed", "skipped"].includes(item.job.status)
  ).length;
  elements.queueSummary.textContent = total ? `${total} 个任务 · ${done} 个已结束` : "0 个任务";
}

async function pollJob(jobId, onUpdate) {
  let transientErrors = 0;
  for (let attempt = 0; attempt < 14400; attempt += 1) {
    try {
      const job = await apiFetch(`/api/job/${encodeURIComponent(jobId)}`);
      onUpdate(job);
      transientErrors = 0;
      if (["complete", "failed", "skipped"].includes(job.status)) return job;
    } catch (error) {
      transientErrors += 1;
      if (transientErrors >= 5) throw error;
    }
    await delay(500);
  }
  throw new Error("等待下载完成超时。");
}

async function downloadBatch(episodes) {
  if (state.isDownloading) {
    showToast("当前批次还在下载，请稍候。");
    return;
  }
  if (!episodes.length) {
    showToast("请先选择要下载的音频。");
    return;
  }
  const bitrate = getBitrate();
  const outputDir = getOutputDir();
  const overwrite = elements.overwriteToggle.checked;
  state.isDownloading = true;
  updateSelectionUI();

  let completed = 0;
  let skipped = 0;
  let failed = 0;
  for (const episode of episodes) {
    const queueItem = createQueueItem(episode, bitrate, outputDir);
    try {
      const response = await apiFetch("/api/download", {
        method: "POST",
        body: JSON.stringify({
          episode,
          bitrate,
          output_dir: outputDir,
          overwrite,
        }),
      });
      renderQueueItem(queueItem, response.job);
      const finalJob = await pollJob(response.job_id, (job) => renderQueueItem(queueItem, job));
      if (finalJob.status === "complete") completed += 1;
      else if (finalJob.status === "skipped") skipped += 1;
      else failed += 1;
    } catch (error) {
      failed += 1;
      renderQueueItem(queueItem, {
        status: "failed",
        stage: "failed",
        progress: 0,
        error: error.message || "下载失败。",
      });
    }
    updateQueueSummary();
  }

  state.isDownloading = false;
  updateSelectionUI();
  const parts = [];
  if (completed) parts.push(`完成 ${completed} 个`);
  if (skipped) parts.push(`跳过 ${skipped} 个`);
  if (failed) parts.push(`失败 ${failed} 个`);
  showToast(`批次结束：${parts.join("，") || "没有生成文件"}。`, 5200);
}

function setProvider(provider) {
  state.provider = provider;
  elements.providerTabs.forEach((tab) => {
    const active = tab.dataset.provider === provider;
    tab.classList.toggle("is-active", active);
    tab.setAttribute("aria-selected", active ? "true" : "false");
  });
  const isRss = provider === "rss";
  if (!isRss) stopAudition();
  elements.rssPanel.hidden = !isRss;
  elements.rssContent.hidden = !isRss;
  elements.officialPanel.hidden = isRss;
  elements.officialContent.hidden = isRss;
  if (!isRss) updateOfficialView();
  if (provider !== "netease") {
    elements.neteaseEmbedWrap.hidden = true;
    elements.neteasePlayer.src = "about:blank";
  }
}

function buildQQSearchUrl(query) {
  if (!query) return "https://y.qq.com/";
  return `https://y.qq.com/n/ryqq/search?w=${encodeURIComponent(query)}`;
}

function buildNeteaseSearchUrl(query) {
  if (!query) return "https://music.163.com/";
  return `https://music.163.com/#/search/m/?s=${encodeURIComponent(query)}&type=1`;
}

function updateOfficialView() {
  const query = elements.officialQuery.value.trim();
  const isQQ = state.provider === "qq";
  if (isQQ) {
    elements.officialTitle.textContent = "QQ 音乐 · 官方网页";
    elements.officialHeadline.textContent = "在 QQ 音乐官方页面收听";
    elements.officialDescription.textContent =
      "在“01 检索与设置”中使用官方搜索进入 QQ 音乐网页版，或粘贴已复制的歌曲分享链接。登录、会员与播放权限由平台管理。";
    elements.officialVinylText.textContent = "QQ";
    elements.officialStageLink.href = "https://y.qq.com/";
    elements.officialStageLink.textContent = "前往 QQ 音乐官网 ↗";
    elements.qqLinkBlock.hidden = false;
    elements.neteaseLinkBlock.hidden = true;
    elements.officialSearchLink.href = buildQQSearchUrl(query);
    elements.officialSearchLink.querySelector("span").textContent = "打开 QQ 音乐官方搜索";
  } else {
    elements.officialTitle.textContent = "网易云音乐 · 官方试听";
    elements.officialHeadline.textContent = "用官方外链播放器试听";
    elements.officialDescription.textContent =
      "在“01 检索与设置”中使用官方搜索进入网易云音乐，或粘贴歌曲链接 / 数字 ID，加载官方提供的单曲外链播放器。";
    elements.officialVinylText.textContent = "网易";
    elements.officialStageLink.href = "https://music.163.com/";
    elements.officialStageLink.textContent = "前往网易云音乐官网 ↗";
    elements.qqLinkBlock.hidden = true;
    elements.neteaseLinkBlock.hidden = false;
    elements.officialSearchLink.href = buildNeteaseSearchUrl(query);
    elements.officialSearchLink.querySelector("span").textContent = "打开网易云官方搜索";
  }
}

function openExternal(url) {
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.target = "_blank";
  anchor.rel = "noopener noreferrer";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
}

function extractQQMid(input) {
  const value = String(input || "").trim();
  if (!value) return "";
  const patterns = [
    /songDetail\/([A-Za-z0-9]+)/i,
    /[?&]songmid=([A-Za-z0-9]+)/i,
    /\/song\/([A-Za-z0-9]+)\.html/i,
  ];
  for (const pattern of patterns) {
    const match = value.match(pattern);
    if (match) return match[1];
  }
  return /^[A-Za-z0-9]{10,20}$/.test(value) ? value : "";
}

function extractNeteaseId(input) {
  const value = String(input || "").trim();
  if (!value) return "";
  if (/^\d{4,20}$/.test(value)) return value;
  const patterns = [/[?&]id=(\d+)/i, /\/song\/(\d+)/i, /song\?id=(\d+)/i];
  for (const pattern of patterns) {
    const match = value.match(pattern);
    if (match) return match[1];
  }
  return "";
}

function handleResultChange(event) {
  const checkbox = event.target.closest(".result-checkbox");
  if (!checkbox) return;
  const index = Number(checkbox.dataset.index);
  if (checkbox.checked) state.selected.add(index);
  else state.selected.delete(index);
  updateSelectionUI();
}

function handleResultClick(event) {
  const auditionButton = event.target.closest(".audition-button");
  if (auditionButton) {
    const index = Number(auditionButton.dataset.index);
    const episode = state.episodes.find((item) => Number(item.index) === index);
    if (episode) startAudition(episode);
    return;
  }
  const button = event.target.closest(".single-download");
  if (!button) return;
  const index = Number(button.dataset.index);
  const episode = state.episodes.find((item) => Number(item.index) === index);
  if (episode) downloadBatch([episode]);
}

function updateBitrateLabels() {
  const text = `${getBitrate()} kbps`;
  elements.bitrateCurrent.textContent = text;
  document.querySelectorAll("[data-bitrate-label]").forEach((label) => {
    label.textContent = text;
  });
}

function bindEvents() {
  elements.viewTabs.forEach((tab) => {
    tab.addEventListener("click", () => setView(tab.dataset.view));
  });
  elements.backToSearchBtn.addEventListener("click", () => setView("search"));
  elements.emptySearchBtn.addEventListener("click", () => {
    setView("search");
    elements.query.focus();
  });
  elements.searchForm.addEventListener("submit", handleSearch);
  elements.providerTabs.forEach((tab) => {
    tab.addEventListener("click", () => setProvider(tab.dataset.provider));
  });
  elements.bitrateInputs.forEach((input) => {
    input.addEventListener("change", () => {
      if (input.checked) updateBitrateLabels();
    });
  });
  elements.resultsList.addEventListener("change", handleResultChange);
  elements.resultsList.addEventListener("click", handleResultClick);
  elements.selectAll.addEventListener("change", () => {
    state.selected.clear();
    if (elements.selectAll.checked) {
      state.episodes.forEach((episode) => state.selected.add(Number(episode.index)));
    }
    updateSelectionUI();
  });
  elements.downloadSelectedBtn.addEventListener("click", () => {
    const chosen = state.episodes.filter((episode) => state.selected.has(Number(episode.index)));
    downloadBatch(chosen);
  });
  elements.officialQuery.addEventListener("input", updateOfficialView);
  elements.officialQuery.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      elements.officialSearchLink.click();
    }
  });
  elements.qqOpenBtn.addEventListener("click", () => {
    const mid = extractQQMid(elements.qqShareLink.value);
    if (!mid) {
      showToast("没有识别到 QQ 音乐 songmid，请粘贴歌曲分享链接或 10–20 位 songmid。");
      return;
    }
    openExternal(`https://y.qq.com/n/ryqq/songDetail/${encodeURIComponent(mid)}`);
  });
  elements.neteaseEmbedBtn.addEventListener("click", () => {
    const id = extractNeteaseId(elements.neteaseShareLink.value);
    if (!id) {
      showToast("没有识别到网易云歌曲 ID，请粘贴歌曲链接或纯数字 ID。");
      return;
    }
    elements.neteasePlayer.src =
      `https://music.163.com/outchain/player?type=2&id=${encodeURIComponent(id)}&auto=0&height=66`;
    elements.neteaseEmbedWrap.hidden = false;
  });
  elements.auditionToggle.addEventListener("click", handleAuditionToggle);
  elements.auditionClose.addEventListener("click", stopAudition);
  elements.auditionAudio.addEventListener("play", () => {
    updateAuditionButtons();
    startLyricLoop();
  });
  elements.auditionAudio.addEventListener("pause", () => {
    updateAuditionButtons();
    stopLyricLoop();
  });
  elements.auditionAudio.addEventListener("ended", () => {
    updateAuditionButtons();
    stopLyricLoop();
  });
  elements.auditionAudio.addEventListener("loadedmetadata", () => {
    updateAuditionTime();
    updateAuditionLyric(true);
  });
  elements.auditionAudio.addEventListener("durationchange", updateAuditionTime);
  elements.auditionAudio.addEventListener("timeupdate", () => {
    updateAuditionTime();
    updateAuditionLyric();
  });
  elements.auditionAudio.addEventListener("seeked", () => updateAuditionLyric(true));
  elements.auditionAudio.addEventListener("error", handleAuditionError);
  elements.auditionSeek.addEventListener("input", handleAuditionSeek);
}

async function loadConfig() {
  try {
    const config = await apiFetch("/api/config");
    state.config = { ...state.config, ...config };
    if (config.version) elements.versionTag.textContent = `v${config.version}`;
    if (config.default_output) elements.outputDir.value = config.default_output;
  } catch (error) {
    showToast("未读取到服务配置，仍可继续使用默认设置。");
  }
}

async function init() {
  bindEvents();
  setView("search");
  setProvider("rss");
  updateBitrateLabels();
  updateSelectionUI();
  await loadConfig();
}

init();