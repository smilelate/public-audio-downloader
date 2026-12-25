const KNOWN_SOURCES = ["rss", "jamendo", "audius", "archive", "soundcloud", "netdisk", "yueting"];
const DEFAULT_SOURCES = ["rss", "audius", "archive", "netdisk", "yueting"];
const SOURCES_STORAGE_KEY = "sx_sources_v3";
const JAMENDO_STORAGE_KEY = "sx_jamendo_client_id";
const NETDISK_PROVIDERS = {
  quark: { label: "夸克网盘", short: "夸克", glyph: "夸" },
  baidu: { label: "百度网盘", short: "百度", glyph: "百" },
};

function loadSavedSources() {
  try {
    const raw = localStorage.getItem(SOURCES_STORAGE_KEY);
    if (!raw) return DEFAULT_SOURCES.slice();
    const parsed = JSON.parse(raw);
    const list = Array.isArray(parsed)
      ? KNOWN_SOURCES.filter((source) => parsed.includes(source))
      : [];
    return list.length ? list : DEFAULT_SOURCES.slice();
  } catch {
    return DEFAULT_SOURCES.slice();
  }
}

const state = {
  config: {
    version: "0.4.1",
    default_output: "",
    bitrates: [96, 128, 192, 320],
    search_sources: KNOWN_SOURCES,
    jamendo_configured: false,
    soundcloud_configured: false,
  },
  view: "search",
  provider: "rss",
  sources: new Set(loadSavedSources()),
  episodes: [],
  selected: new Set(),
  isSearching: false,
  isDownloading: false,
  jobs: [],
  netdiskPending: new Set(),
  toastTimer: null,
  audition: {
    index: null,
    episode: null,
    queue: [],
    queuePos: -1,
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
  sourceInputs: Array.from(document.querySelectorAll('input[name="source"]')),
  jamendoConfig: document.querySelector("#jamendoConfig"),
  jamendoClientId: document.querySelector("#jamendoClientId"),
  sourceSummary: document.querySelector("#sourceSummary"),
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
  playSelectedBtn: document.querySelector("#playSelectedBtn"),
  playSelectedCount: document.querySelector("#playSelectedCount"),
  downloadSelectedBtn: document.querySelector("#downloadSelectedBtn"),
  selectedCount: document.querySelector("#selectedCount"),
  quickChips: Array.from(document.querySelectorAll(".quick-chip")),
  queueSection: document.querySelector("#queueSection"),
  queueSummary: document.querySelector("#queueSummary"),
  queueList: document.querySelector("#queueList"),
  officialTitle: document.querySelector("#officialTitle"),
  officialHeadline: document.querySelector("#officialHeadline"),
  officialDescription: document.querySelector("#officialDescription"),
  officialStageLink: document.querySelector("#officialStageLink"),
  officialVinylText: document.querySelector("#officialVinylText"),
  auditionBar: document.querySelector("#auditionBar"),
  auditionCover: document.querySelector("#auditionCover"),
  auditionDownload: document.querySelector("#auditionDownload"),
  auditionMute: document.querySelector("#auditionMute"),
  auditionPrev: document.querySelector("#auditionPrev"),
  auditionNext: document.querySelector("#auditionNext"),
  auditionTitle: document.querySelector("#auditionTitle"),
  auditionMeta: document.querySelector("#auditionMeta"),
  auditionLyric: document.querySelector("#auditionLyric"),
  auditionLyricText: document.querySelector("#auditionLyricText"),
  auditionToggle: document.querySelector("#auditionToggle"),
  auditionClose: document.querySelector("#auditionClose"),
  auditionAudio: document.querySelector("#auditionAudio"),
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

function hashSeed(value) {
  let hash = 2166136261;
  const text = String(value || "");
  for (let index = 0; index < text.length; index += 1) {
    hash ^= text.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  return hash >>> 0;
}

function episodeSeed(episode) {
  return `${Number(episode?.index) || 0}|${episode?.title || ""}|${episode?.enclosure_url || ""}`;
}

function coverVars(episode) {
  const hash = hashSeed(episodeSeed(episode));
  const hue = hash % 360;
  const hue2 = (hue + 28 + ((hash >> 8) % 24)) % 360;
  return `--cover-a: hsl(${hue} 52% 52%); --cover-b: hsl(${hue2} 48% 36%);`;
}

function coverGlyph(title) {
  const text = String(title || "").trim();
  if (!text) return "♪";
  const first = Array.from(text)[0];
  return /[a-z]/i.test(first) ? first.toUpperCase() : first;
}

function buildWaveform(seedValue, count = 56) {
  let state = hashSeed(seedValue) || 1;
  const bars = [];
  for (let index = 0; index < count; index += 1) {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    const random = state / 4294967296;
    const envelope = 0.55 + 0.45 * Math.sin((index / count) * Math.PI * 2.6 + (hashSeed(seedValue) % 13));
    const height = Math.max(12, Math.min(100, Math.round((22 + random * 78) * envelope)));
    bars.push(`<span style="--h:${height}%"></span>`);
  }
  return bars.join("");
}

function formatDate(value) {
  const text = String(value || "").trim();
  if (!text) return "";
  const date = new Date(text);
  if (Number.isNaN(date.getTime())) return "";
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function updateWaveProgress(container, fraction) {
  if (!container) return;
  const bars = Array.from(container.querySelectorAll("span"));
  const played = Math.round(Math.max(0, Math.min(1, fraction)) * bars.length);
  bars.forEach((bar, index) => {
    bar.classList.toggle("is-played", index < played);
  });
}

function applyMuteState() {
  const muted = Boolean(elements.auditionAudio.muted);
  elements.auditionMute.classList.toggle("is-muted", muted);
  elements.auditionMute.setAttribute("aria-label", muted ? "取消静音" : "静音");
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
  elements.searchBtn.querySelector("span").textContent = searching ? "正在搜索…" : "搜索音源";
}

function setEmptyState(title, description) {
  elements.resultsEmpty.querySelector("h3").textContent = title;
  elements.resultsEmpty.querySelector("p").textContent = description;
  elements.resultsEmpty.hidden = false;
  elements.resultsArea.hidden = true;
  elements.resultsLoading.hidden = true;
  elements.resultCount.textContent = "0 条结果";
  if (elements.sourceSummary) {
    elements.sourceSummary.hidden = true;
    elements.sourceSummary.classList.remove("is-partial");
  }
}

function getSelectedSources() {
  const checked = elements.sourceInputs
    .filter((input) => input.checked)
    .map((input) => input.value);
  return KNOWN_SOURCES.filter((source) => checked.includes(source));
}

function saveSources() {
  try {
    localStorage.setItem(SOURCES_STORAGE_KEY, JSON.stringify(Array.from(state.sources)));
  } catch {
    /* Storage can be unavailable in private windows; selection still works for this page. */
  }
}

function updateSourceStatuses() {
  const config = state.config || {};
  const hasJamendoId = Boolean(elements.jamendoClientId?.value.trim());
  const labels = {
    rss: "完整下载",
    jamendo: config.jamendo_configured
      ? "已配置环境变量"
      : hasJamendoId
        ? "使用本地 Client ID"
        : "需 Client ID",
    audius: "公开 API",
    archive: "开放音频",
    soundcloud: config.soundcloud_configured ? "已配置凭证" : "需 OAuth",
    netdisk: "夸克 · 百度",
    yueting: "MP3 直链",
  };
  KNOWN_SOURCES.forEach((source) => {
    const node = document.querySelector(`[data-source-status="${source}"]`);
    if (node) node.textContent = labels[source] || "";
  });
}

function updateSourceUI() {
  const selected = new Set();
  elements.sourceInputs.forEach((input) => {
    const chip = input.closest(".source-chip");
    if (chip) chip.classList.toggle("is-active", input.checked);
    if (input.checked) selected.add(input.value);
  });
  state.sources = selected;
  if (elements.jamendoConfig) elements.jamendoConfig.hidden = !selected.has("jamendo");
  updateSourceStatuses();
  saveSources();
}

function renderSourceSummary() {
  if (!elements.sourceSummary) return;
  /* Keep only the plain result-count badge; never list upstream sources or errors. */
  elements.sourceSummary.hidden = true;
  elements.sourceSummary.textContent = "";
  elements.sourceSummary.classList.remove("is-partial");
  elements.sourceSummary.removeAttribute("title");
}

function licenseTagFor(license) {
  const text = String(license || "").trim();
  if (!text) return "";
  const lower = text.toLowerCase();
  const isOpen =
    lower.includes("creativecommons.org") ||
    lower.includes("publicdomain") ||
    lower.includes("cc0") ||
    lower.includes("cc-by") ||
    lower.includes("cc by") ||
    lower.includes("attribution") ||
    lower.includes("sharealike");
  const label = isOpen ? "开放授权" : "版权保留";
  return `<span class="tag tag-outline" title="${escapeHtml(text)}">${label}</span>`;
}

function isNetdiskEpisode(episode) {
  return episode?.source === "netdisk";
}

function isYuetingEpisode(episode) {
  return episode?.source === "yueting";
}

function netdiskProvider(episode) {
  const key = String(episode?.pan_type || "").toLowerCase();
  return NETDISK_PROVIDERS[key] || { label: "网盘资源", short: "网盘", glyph: "盘" };
}

async function copyText(value) {
  const text = String(value || "");
  if (!text) return false;
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    /* Fall through to the legacy copy path. */
  }
  try {
    const area = document.createElement("textarea");
    area.value = text;
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    const ok = document.execCommand("copy");
    area.remove();
    return ok;
  } catch {
    return false;
  }
}

function renderNetdiskRow(episode) {
  const index = Number(episode.index);
  const provider = netdiskProvider(episode);
  const rawPan = String(episode.pan_type || "").toLowerCase();
  const panType = ["quark", "baidu"].includes(rawPan) ? rawPan : "other";
  const panUrl = String(episode.pan_url || "").trim();
  const category = episode.category || episode.podcast || "网盘资源";
  const date = formatDate(episode.pub_date);
  const linkHtml = panUrl
    ? `<a class="inline-link link-status link-status-download netdisk-link" href="${escapeHtml(panUrl)}" target="_blank" rel="noopener noreferrer" title="打开网盘资源">可下载</a>`
    : '<button class="inline-fetch" type="button" data-index="' + index + '">获取链接</button>';
  const actionHtml = panUrl
    ? `<a class="icon-action netdisk-open" href="${escapeHtml(panUrl)}" target="_blank" rel="noopener noreferrer" title="打开网盘链接" aria-label="打开网盘链接"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 17 17 7M9 7h8v8"/></svg></a>
       <button class="icon-action netdisk-copy" type="button" data-url="${escapeHtml(panUrl)}" title="复制网盘链接" aria-label="复制网盘链接"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="8" y="8" width="10" height="11" rx="2"/><path d="M6 15H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v1"/></svg></button>`
    : `<button class="icon-action netdisk-fetch" type="button" data-index="${index}" title="获取网盘链接" aria-label="获取网盘链接"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/></svg></button>`;
  return `
    <article class="result-card result-netdisk" data-index="${index}" data-source="netdisk" data-pan="${panType}">
      <span class="netdisk-mark" aria-hidden="true">盘</span>
      <div class="result-cover netdisk-cover netdisk-cover-${panType}" aria-hidden="true">${escapeHtml(provider.glyph)}</div>
      <div class="result-body">
        <h3 title="${escapeHtml(episode.title)}">${escapeHtml(episode.title)}</h3>
      </div>
      <div class="result-link-cell">${linkHtml}</div>
      <div class="result-meta-col">
        <span class="netdisk-provider netdisk-provider-${panType}">${escapeHtml(provider.label)}</span>
        <span class="result-bitrate">分享链接</span>
      </div>
      <div class="result-tags-col">
        <span class="result-category" title="${escapeHtml(category)}">${escapeHtml(category)}</span>
        <div class="result-tags">
          <span class="tag tag-source source-netdisk">网盘资源</span>
          <span class="tag">${panUrl ? "已附链接" : "待获取链接"}</span>
          <span class="tag">约30分钟有效</span>
          ${date ? `<span class="tag">${escapeHtml(date)}</span>` : ""}
        </div>
      </div>
      <div class="result-actions">${actionHtml}</div>
    </article>
  `;
}

function renderResults(episodes, meta = {}) {
  stopAudition();
  state.episodes = episodes;
  state.selected.clear();
  elements.selectAll.checked = false;
  elements.selectAll.indeterminate = false;
  elements.resultsList.innerHTML = episodes
    .map((episode) => {
      if (isNetdiskEpisode(episode)) return renderNetdiskRow(episode);
      const index = Number(episode.index);
      const source = KNOWN_SOURCES.includes(episode.source) ? episode.source : "rss";
      const sourceLabel = episode.source_label || (source === "rss" ? "公开 RSS" : source);
      const downloadable = episode.download_allowed !== false;
      const author = episode.author || "演唱者未标注";
      const podcast = episode.podcast || sourceLabel;
      const size = formatBytes(episode.declared_length);
      const duration = Number(episode.duration) > 0 ? formatTime(episode.duration) : "";
      const sizeDisplay = size || (duration ? `时长 ${duration}` : "大小未知");
      const sourceType = formatType(episode.enclosure_type);
      const date = formatDate(episode.pub_date);
      const seed = episodeSeed(episode);
      const licenseTag = licenseTagFor(episode.license);
      const indexLabel = source === "rss"
        ? `第 ${String(index).padStart(2, "0")} 期`
        : `序号 ${String(index).padStart(2, "0")}`;
      const tagParts = [
        `<span class="tag tag-source source-${source}">${escapeHtml(sourceLabel)}</span>`,
        `<span class="tag">${escapeHtml(indexLabel)}</span>`,
        sourceType ? `<span class="tag">${escapeHtml(sourceType)}</span>` : "",
        source === "yueting" ? '<span class="tag tag-outline">MP3 直链</span>' : "",
        size ? `<span class="tag">源文件 ${escapeHtml(size)}</span>` : "",
        duration && !size ? `<span class="tag">时长 ${escapeHtml(duration)}</span>` : "",
        downloadable
          ? '<span class="tag tag-downloadable">可下载</span>'
          : '<span class="tag tag-listen-only">仅试听</span>',
        licenseTag,
        date ? `<span class="tag">${escapeHtml(date)}</span>` : "",
        '<span class="tag tag-outline">输出 MP3</span>',
        episode.page_url ? '<span class="tag tag-outline">含来源链接</span>' : "",
      ];
      const tagPlain = [
        sourceLabel,
        indexLabel,
        sourceType,
        source === "yueting" ? "MP3 直链" : "",
        size ? `源文件 ${size}` : "",
        duration && !size ? `时长 ${duration}` : "",
        downloadable ? "可下载" : "仅试听",
        episode.license ? (licenseTag.includes("开放授权") ? "开放授权" : "版权保留") : "",
        date,
        "输出 MP3",
        episode.page_url ? "含来源链接" : "",
      ].filter(Boolean).join(" · ");
      const tags = tagParts.filter(Boolean).join("");
      const coverImage = episode.cover_url
        ? `<img class="result-cover-img" src="${escapeHtml(episode.cover_url)}" alt="" loading="lazy" referrerpolicy="no-referrer">`
        : "";
      const linker = isYuetingEpisode(episode) && episode.enclosure_url
        ? `<div class="result-link-cell"><button class="inline-link link-status link-status-listen audio-status-btn" type="button" data-index="${index}" title="点击在线试听">可在线试听</button></div>`
        : `<button class="result-wave-btn wave-button" type="button" data-index="${index}" aria-label="试听 ${escapeHtml(episode.title)}" title="点击试听 / 暂停">
            <span class="waveform-bars" data-wave-index="${index}">${buildWaveform(seed)}</span>
          </button>`;
      return `
        <article class="result-card${isYuetingEpisode(episode) && episode.enclosure_url ? " has-link" : ""}" data-index="${index}" data-source="${source}">
          <label class="check-line result-check" aria-label="选择 ${escapeHtml(episode.title)}">
            <input class="result-checkbox" type="checkbox" data-index="${index}">
            <span class="check-box"></span>
          </label>
          <div class="result-cover" style="${coverVars(episode)}" aria-hidden="true">${coverImage}${escapeHtml(coverGlyph(episode.title))}</div>
          <div class="result-body">
            <h3 title="${escapeHtml(episode.title)}">${escapeHtml(episode.title)}</h3>
            <p class="result-author" title="${escapeHtml(author)}">${escapeHtml(author)}</p>
          </div>
          ${linker}
          <div class="result-meta-col">
            <span class="result-size">${escapeHtml(sizeDisplay)}</span>
            <span class="result-bitrate" data-bitrate-label title="当前输出码率">${getBitrate()} kbps</span>
          </div>
          <div class="result-tags-col">
            <span class="result-category" title="${escapeHtml(podcast)}">${escapeHtml(podcast)}</span>
            <div class="result-tags" title="${escapeHtml(tagPlain)}">${tags}</div>
          </div>
          <div class="result-actions">
            <button class="icon-action audition-button" type="button" data-index="${index}" aria-label="试听 ${escapeHtml(episode.title)}" title="试听">
              <svg viewBox="0 0 24 24" aria-hidden="true"><path class="listen-play-icon" d="M8 5.5v13l10.5-6.5L8 5.5Z"/><path class="listen-pause-icon" d="M7 5h3.5v14H7zM13.5 5H17v14h-3.5z"/></svg>
              <span class="action-label">试听</span>
            </button>
            <button class="icon-action single-download" type="button" data-index="${index}" data-downloadable="${downloadable}" aria-label="${downloadable ? `下载 ${escapeHtml(episode.title)}` : `${escapeHtml(episode.title)} 仅支持试听`}" title="${downloadable ? "下载此条" : "该来源未开放下载，仅支持试听"}"${downloadable ? "" : " disabled"}>
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4v10M8 10.5l4 4 4-4M5 19h14"/></svg>
            </button>
          </div>
        </article>
      `;
    })
    .join("");
  elements.resultCount.textContent = `${episodes.length} 条结果`;
  elements.resultsEmpty.hidden = true;
  elements.resultsLoading.hidden = true;
  elements.resultsArea.hidden = false;
  renderSourceSummary(meta);
  updateSelectionUI();
}

function updateSelectionUI() {
  const playable = state.episodes.filter((episode) => !isNetdiskEpisode(episode));
  elements.selectedCount.textContent = String(state.selected.size);
  elements.playSelectedCount.textContent = String(state.selected.size);
  elements.playSelectedBtn.disabled = state.selected.size === 0;
  elements.downloadSelectedBtn.disabled = state.isDownloading || state.selected.size === 0;
  elements.selectAll.checked =
    playable.length > 0 && state.selected.size === playable.length;
  elements.selectAll.indeterminate =
    state.selected.size > 0 && state.selected.size < playable.length;
  elements.resultsList.querySelectorAll(".result-card:not(.result-netdisk)").forEach((card) => {
    const index = Number(card.dataset.index);
    const checkbox = card.querySelector(".result-checkbox");
    const selected = state.selected.has(index);
    card.classList.toggle("is-selected", selected);
    if (checkbox) checkbox.checked = selected;
  });
  elements.resultsList.querySelectorAll(".single-download").forEach((button) => {
    button.disabled = state.isDownloading || button.dataset.downloadable === "false";
  });
}

async function fetchNetdiskLink(index) {
  const episode = state.episodes.find((item) => Number(item.index) === index);
  if (!episode || !isNetdiskEpisode(episode) || episode.pan_url) return;
  const resourceId = String(episode.pan_id || "").trim();
  if (!resourceId) {
    showToast("该条资源缺少链接标识，请重新搜索。");
    return;
  }
  if (state.netdiskPending.has(index)) return;
  state.netdiskPending.add(index);
  const buttons = elements.resultsList.querySelectorAll(
    `.netdisk-fetch[data-index="${index}"], .inline-fetch[data-index="${index}"]`
  );
  buttons.forEach((button) => {
    button.disabled = true;
    if (button.classList.contains("inline-fetch")) button.textContent = "获取中…";
  });
  try {
    const payload = await apiFetch("/api/netdisk/link", {
      method: "POST",
      body: JSON.stringify({ id: resourceId }),
    });
    const url = String(payload?.url || "").trim();
    if (!url) throw new Error("empty");
    episode.pan_url = url;
    const row = elements.resultsList.querySelector(`.result-card[data-index="${index}"]`);
    if (row) row.outerHTML = renderNetdiskRow(episode);
    showToast("网盘链接已附加到结果列表", 2600);
  } catch {
    buttons.forEach((button) => {
      button.disabled = false;
      if (button.classList.contains("inline-fetch")) button.textContent = "获取链接";
    });
    showToast("当前环境下暂未获取到链接，请稍后重试。", 3600);
  } finally {
    state.netdiskPending.delete(index);
  }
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
  const { queue, queuePos } = state.audition;
  const inPlaylist = queue.length > 1 && queuePos >= 0;
  elements.auditionPrev.hidden = !inPlaylist;
  elements.auditionNext.hidden = !inPlaylist;
  elements.auditionPrev.disabled = !inPlaylist || queuePos <= 0;
  elements.auditionNext.disabled = !inPlaylist || queuePos >= queue.length - 1;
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
  state.audition.queue = [];
  state.audition.queuePos = -1;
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
  elements.auditionCover.textContent = "♪";
  elements.auditionCover.removeAttribute("style");
  elements.auditionDownload.disabled = true;
  document.body.classList.remove("has-audition");
  updateAuditionButtons();
}

function playEpisode(episode, queueIndexes, queuePos) {
  const index = Number(episode.index);
  const audio = elements.auditionAudio;
  stopAudition();
  state.audition.queue = queueIndexes.slice();
  state.audition.queuePos = queuePos;
  state.audition.index = index;
  state.audition.episode = episode;
  const author = episode.author ? `作者：${episode.author}` : "演唱者未标注";
  const total = state.audition.queue.length;
  const playlistNote = total > 1 ? ` · 连播 ${queuePos + 1}/${total}` : "";
  const downloadAllowed = episode.download_allowed !== false;
  elements.auditionTitle.textContent = episode.title;
  elements.auditionMeta.textContent = `${episode.podcast || episode.source_label || "公开音源"} · ${author}${playlistNote}`;
  elements.auditionCover.setAttribute("style", coverVars(episode));
  elements.auditionCover.textContent = coverGlyph(episode.title);
  elements.auditionDownload.disabled = !downloadAllowed;
  elements.auditionDownload.title = downloadAllowed ? "下载当前试听音频" : "该来源仅支持试听";
  elements.auditionDownload.setAttribute("aria-label", downloadAllowed ? "下载当前试听音频" : "该来源仅支持试听");
  elements.auditionBar.hidden = false;
  document.body.classList.add("has-audition");
  applyMuteState();
  audio.src = `/api/preview?url=${encodeURIComponent(episode.enclosure_url)}`;
  audio.load();
  updateAuditionButtons();
  fetchAuditionLyrics(episode);
  playAuditionAudio();
}

function startAudition(episode) {
  if (!episode || isNetdiskEpisode(episode)) return;
  const index = Number(episode.index);
  const audio = elements.auditionAudio;
  if (state.audition.index === index) {
    if (audio.paused) playAuditionAudio();
    else audio.pause();
    return;
  }
  const { queue, queuePos } = state.audition;
  const queuedPos = queue.indexOf(index);
  if (queue.length > 1 && queuedPos >= 0) {
    playEpisode(episode, queue, queuedPos);
    return;
  }
  playEpisode(episode, [index], 0);
}

function startPlaylist(episodes) {
  const list = episodes.filter(Boolean);
  if (!list.length) return;
  const queue = list.map((episode) => Number(episode.index));
  playEpisode(list[0], queue, 0);
}

function moveInPlaylist(delta) {
  const { queue, queuePos } = state.audition;
  const targetPos = queuePos + delta;
  if (queuePos < 0 || targetPos < 0 || targetPos >= queue.length) return;
  const target = state.episodes.find((episode) => Number(episode.index) === queue[targetPos]);
  if (target) playEpisode(target, queue, targetPos);
}

function handleAuditionEnded() {
  const { queue, queuePos } = state.audition;
  if (queue.length > 1 && queuePos >= 0 && queuePos < queue.length - 1) {
    const next = state.episodes.find((episode) => Number(episode.index) === queue[queuePos + 1]);
    if (next) {
      playEpisode(next, queue, queuePos + 1);
      return;
    }
  }
  updateAuditionButtons();
  stopLyricLoop();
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
  const fraction = duration > 0 ? Math.min(1, audio.currentTime / duration) : 0;
  const activeCard = elements.resultsList.querySelector(
    `.result-card[data-index="${state.audition.index}"]`
  );
  if (activeCard) updateWaveProgress(activeCard.querySelector(".waveform-bars"), fraction);
}

function handleAuditionError() {
  if (state.audition.index === null) return;
  const title = state.audition.episode?.title || "该音频";
  const { queue, queuePos } = state.audition;
  if (queue.length > 1 && queuePos >= 0 && queuePos < queue.length - 1) {
    const next = state.episodes.find((episode) => Number(episode.index) === queue[queuePos + 1]);
    if (next) {
      showToast(`“${title}”暂时无法试听，已自动跳到下一首。`, 4600);
      playEpisode(next, queue, queuePos + 1);
      return;
    }
  }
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
  const sources = getSelectedSources();
  if (!sources.length) {
    showToast("请至少选择一个检索音源。");
    return;
  }
  setSearching(true);
  stopAudition();
  setView("results");
  elements.resultsEmpty.hidden = true;
  elements.resultsArea.hidden = true;
  elements.resultsLoading.hidden = false;
  elements.resultCount.textContent = "搜索中";
  if (elements.sourceSummary) elements.sourceSummary.hidden = true;
  try {
    const payload = await apiFetch("/api/search", {
      method: "POST",
      body: JSON.stringify({
        query,
        artist: elements.artist.value.trim(),
        album: elements.album.value.trim(),
        aliases: elements.aliases.value.trim(),
        sources,
        jamendo_client_id: elements.jamendoClientId.value.trim(),
      }),
    });
    const episodes = Array.isArray(payload.episodes) ? payload.episodes : [];
    const limited = Array.isArray(payload.errors) && payload.errors.length > 0;
    if (episodes.length === 0) {
      const hint = limited
        ? "当前环境下已全部列举，可尝试更换关键词或音源组合。"
        : "所选音源没有找到匹配音频。可以尝试简化曲名、填写曲目别名，或更换音源组合。";
      setEmptyState("暂时没有找到匹配结果", hint);
      return;
    }
    renderResults(episodes, payload);
    /* Only report the result count; never surface source names, URLs or errors. */
    showToast(`已找到 ${episodes.length} 条结果`, 3000);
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
  const requested = episodes.filter((episode) => episode && !isNetdiskEpisode(episode));
  if (!requested.length) {
    showToast("请先选择要下载的音频。");
    return;
  }
  const downloads = requested.filter((episode) => episode.download_allowed !== false);
  if (!downloads.length) {
    showToast("所选音频未开放下载权限，仅支持在线试听。", 4600);
    return;
  }
  if (downloads.length < requested.length) {
    showToast(`已跳过 ${requested.length - downloads.length} 条仅支持试听的音频。`, 4200);
  }
  const bitrate = getBitrate();
  const outputDir = getOutputDir();
  const overwrite = elements.overwriteToggle.checked;
  state.isDownloading = true;
  updateSelectionUI();

  let completed = 0;
  let skipped = 0;
  let failed = 0;
  for (const episode of downloads) {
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
  const netdiskFetchButton = event.target.closest(".netdisk-fetch, .inline-fetch");
  if (netdiskFetchButton) {
    event.preventDefault();
    fetchNetdiskLink(Number(netdiskFetchButton.dataset.index));
    return;
  }
  const copyButton = event.target.closest(".netdisk-copy");
  if (copyButton) {
    event.preventDefault();
    const url = copyButton.dataset.url || "";
    if (!url) return;
    copyText(url).then((ok) => {
      showToast(ok ? "网盘链接已复制" : "复制失败，请手动复制链接。", 2600);
    });
    return;
  }
  const netdiskCard = event.target.closest(".result-netdisk");
  if (netdiskCard) return;
  const auditionButton = event.target.closest(".audition-button, .wave-button, .audio-status-btn");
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

function handlePlaySelected() {
  const ordered = state.episodes.filter(
    (episode) => !isNetdiskEpisode(episode) && state.selected.has(Number(episode.index))
  );
  if (!ordered.length) {
    showToast("请先勾选要连播的曲目。");
    return;
  }
  startPlaylist(ordered);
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
  elements.quickChips.forEach((chip) => {
    chip.addEventListener("click", () => {
      elements.query.value = chip.dataset.query || chip.textContent.trim();
      setProvider("rss");
      if (typeof elements.searchForm.requestSubmit === "function") {
        elements.searchForm.requestSubmit();
      } else {
        elements.searchForm.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
      }
    });
  });
  elements.providerTabs.forEach((tab) => {
    tab.addEventListener("click", () => setProvider(tab.dataset.provider));
  });
  elements.sourceInputs.forEach((input) => {
    input.addEventListener("change", updateSourceUI);
  });
  elements.jamendoClientId.addEventListener("input", () => {
    try {
      const value = elements.jamendoClientId.value.trim();
      if (value) localStorage.setItem(JAMENDO_STORAGE_KEY, value);
      else localStorage.removeItem(JAMENDO_STORAGE_KEY);
    } catch {
      /* Ignore storage errors; the current input value is still sent with search. */
    }
    const jamendoInput = elements.sourceInputs.find((input) => input.value === "jamendo");
    if (jamendoInput && elements.jamendoClientId.value.trim() && !jamendoInput.checked) {
      jamendoInput.checked = true;
    }
    updateSourceUI();
  });
  elements.bitrateInputs.forEach((input) => {
    input.addEventListener("change", () => {
      if (input.checked) updateBitrateLabels();
    });
  });
  elements.resultsList.addEventListener("change", handleResultChange);
  elements.resultsList.addEventListener("click", handleResultClick);
  elements.resultsList.addEventListener(
    "error",
    (event) => {
      const target = event.target;
      if (target instanceof HTMLImageElement && target.classList.contains("result-cover-img")) {
        target.remove();
      }
    },
    true
  );
  elements.selectAll.addEventListener("change", () => {
    state.selected.clear();
    if (elements.selectAll.checked) {
      state.episodes.forEach((episode) => {
        if (!isNetdiskEpisode(episode)) state.selected.add(Number(episode.index));
      });
    }
    updateSelectionUI();
  });
  elements.downloadSelectedBtn.addEventListener("click", () => {
    const chosen = state.episodes.filter(
      (episode) => !isNetdiskEpisode(episode) && state.selected.has(Number(episode.index))
    );
    downloadBatch(chosen);
  });
  elements.playSelectedBtn.addEventListener("click", handlePlaySelected);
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
  elements.auditionPrev.addEventListener("click", () => moveInPlaylist(-1));
  elements.auditionNext.addEventListener("click", () => moveInPlaylist(1));
  elements.auditionDownload.addEventListener("click", () => {
    if (state.audition.episode) downloadBatch([state.audition.episode]);
  });
  elements.auditionMute.addEventListener("click", () => {
    elements.auditionAudio.muted = !elements.auditionAudio.muted;
    applyMuteState();
  });
  elements.auditionAudio.addEventListener("volumechange", applyMuteState);
  elements.auditionAudio.addEventListener("play", () => {
    updateAuditionButtons();
    startLyricLoop();
  });
  elements.auditionAudio.addEventListener("pause", () => {
    updateAuditionButtons();
    stopLyricLoop();
  });
  elements.auditionAudio.addEventListener("ended", handleAuditionEnded);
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
}

async function loadConfig() {
  try {
    const config = await apiFetch("/api/config");
    state.config = { ...state.config, ...config };
    if (config.version) elements.versionTag.textContent = `v${config.version}`;
    if (config.default_output) elements.outputDir.value = config.default_output;
    if (config.jamendo_configured) {
      const jamendoInput = elements.sourceInputs.find((input) => input.value === "jamendo");
      if (jamendoInput && !jamendoInput.checked) jamendoInput.checked = true;
      updateSourceUI();
    } else {
      updateSourceStatuses();
    }
  } catch (error) {
    showToast("未读取到服务配置，仍可继续使用默认设置。");
  }
}

async function init() {
  bindEvents();
  setView("search");
  setProvider("rss");
  elements.sourceInputs.forEach((input) => {
    input.checked = state.sources.has(input.value);
  });
  try {
    const savedJamendoId = localStorage.getItem(JAMENDO_STORAGE_KEY);
    if (savedJamendoId) elements.jamendoClientId.value = savedJamendoId;
  } catch {
    /* Ignore storage errors. */
  }
  updateSourceUI();
  updateBitrateLabels();
  updateSelectionUI();
  await loadConfig();
}

init();