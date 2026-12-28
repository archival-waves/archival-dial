(() => {
"use strict";

const deckA = document.getElementById("deck-a");
const deckB = document.getElementById("deck-b");
const decks = [deckA, deckB];
const playStopBtn = document.getElementById("play-stop-btn");
const playStopIcon = document.getElementById("play-stop-icon");
const playStopLabel = document.getElementById("play-stop-label");
const prevStationBtn = document.getElementById("prev-station-btn");
const nextStationBtn = document.getElementById("next-station-btn");
const playerBar = document.getElementById("player-bar");
const playerProgress = document.getElementById("player-progress");
const playerProgressFill = document.getElementById("player-progress-fill");
const playerStatusText = document.getElementById("player-status-text");
const playerTrackInfo = document.getElementById("player-track-info");
const playerTime = document.getElementById("player-time");
const muteBtn = document.getElementById("mute-btn");
const volumeBox = document.getElementById("volume-box");
const volumeSlider = document.getElementById("volume-slider");
const volumeReadout = document.getElementById("volume-readout");
const volSegments = Array.from(document.querySelectorAll("#vol-segments .vol-seg"));

const themeBtn = document.getElementById("theme-btn");
const themeCurrentLabel = document.getElementById("theme-current-label");
const themeMenu = document.getElementById("theme-menu");
const themeRadios = Array.from(document.querySelectorAll('input[name="theme-mode"]'));

const mainContent = document.getElementById("main-content");
const bandsRegion = document.getElementById("bands-region");
const categoryBar = document.getElementById("category-bar");
const channelGroups = document.getElementById("channel-groups");
const programGuide = document.getElementById("program-guide");

const guideStationTitle = document.getElementById("guide-station-title");
const guideStationPromo = document.getElementById("guide-station-promo");
const shareStationBtn = document.getElementById("share-station-btn");
const aboutBtn = document.getElementById("about-btn");
const aboutDrawer = document.getElementById("about-drawer");
const aboutCloseBtn = document.getElementById("about-close-btn");
const playbackStateLabel = document.getElementById("playback-state-label");
const activeTrackTitle = document.getElementById("active-track-title");
const activeTrackMeta = document.getElementById("active-track-meta");
const upNextDetails = document.getElementById("up-next-details");
const scheduleList = document.getElementById("schedule-list");
const recentlyAiredCount = document.getElementById("recently-aired-count");
const recentlyAiredList = document.getElementById("recently-aired-list");
const srAnnouncer = document.getElementById("sr-announcer");

const STORAGE_KEYS = {
    theme: "archivalDial.theme",
    volume: "archivalDial.volume",
    muted: "archivalDial.muted",
};

const LEGACY_STORAGE_KEYS = {
    "archivalDial.theme": "archiveDial.theme",
    "archivalDial.volume": "archiveDial.volume",
    "archivalDial.muted": "archiveDial.muted",
};

const DEFAULT_DOCUMENT_TITLE = "Archival Dial — 24/7 Virtual Radio";
const THEME_COLORS = {
    dark: "#111111",
    light: "#f6f6f3",
};
const themeColorMeta = document.querySelector
    ? document.querySelector('meta[name="theme-color"]')
    : null;

const MAX_RETRIES = 3;
const MAX_FAILED_SLOTS = 3;
const MIN_REMAINING_PLAY_SEC = 0.5;
const PRELOAD_LEAD_SEC = 18;
const SILENT_ROUNDING_GAP_MAX_SEC = 2.0;
const STALL_STATIC_DELAY_MS = 900;
const WAKE_RESYNC_DRIFT_SEC = 5;
const MIN_GAIN_FLOOR = 0.0001;
const UP_NEXT_MAX_ROWS = 6;
const RECENTLY_AIRED_MAX = 10;
const BASE_STATIC_GAIN = 0.08;
const BRIDGE_STATIC_GAIN = 0.035;

let activeDeck = deckA;
let standbyDeck = deckB;
let standbyDeckUnlocked = false;
let hasPlayedInSession = false;
let preloadState = null;

let channels = [];
let currentChannel = null;
let activeTrackIndex = -1;
let displayedGuideTrackIndex = -1;
let activeBandFilter = "All";
let isPlaying = false;
let isTuningOrBridging = false;
let isWaitingOnDeadNode = false;
let clockOffsetMs = 0;
let consecutiveErrors = 0;
let consecutiveFailedSlots = 0;
const recentlyAired = [];

let volumePercent = 75;
let isMuted = false;
let themePreference = "dark";

let tuneAbortController = null;
let staticStopTimerId = null;
let stallStaticTimerId = null;
let audioSuspendTimerId = null;
let retryTimerId = null;
let gapBridgeTimerId = null;
let announceTimerId = null;
let shareResetTimerId = null;
let liveTickerId = null;
let userToggledUpNext = false;

const cardRefsById = new Map();

// --- Local Storage Helpers ---

function readStorage(key) {
    try {
        const val = window.localStorage.getItem(key);
        if (val !== null) return val;
        const legacyKey = LEGACY_STORAGE_KEYS[key];
        return legacyKey ? window.localStorage.getItem(legacyKey) : null;
    } catch {
        return null;
    }
}

function writeStorage(key, value) {
    try {
        window.localStorage.setItem(key, value);
    } catch {
        // Ignore private-browsing quota restrictions
    }
}

// --- Theme Management (Dark / Light / System) ---

const systemLightQuery = window.matchMedia("(prefers-color-scheme: light)");
const reducedMotionQuery = typeof window.matchMedia === "function"
    ? window.matchMedia("(prefers-reduced-motion: reduce)")
    : null;

function formatThemeLabel(mode) {
    if (mode === "light") return "Light";
    if (mode === "system") return "System";
    return "Dark";
}

function resolveEffectiveTheme(mode) {
    if (mode === "system") {
        return systemLightQuery.matches ? "light" : "dark";
    }
    return mode === "light" ? "light" : "dark";
}

function applyTheme(mode, persist = true) {
    const normalized = mode === "light" || mode === "system" ? mode : "dark";
    themePreference = normalized;

    const effective = resolveEffectiveTheme(normalized);
    document.documentElement.dataset.theme = effective;
    if (themeColorMeta) {
        themeColorMeta.setAttribute("content", THEME_COLORS[effective] || THEME_COLORS.dark);
    }
    themeCurrentLabel.textContent = formatThemeLabel(normalized);

    themeRadios.forEach(radio => {
        radio.checked = radio.value === normalized;
    });

    if (persist) {
        writeStorage(STORAGE_KEYS.theme, normalized);
    }
}

function focusCheckedThemeRadio() {
    const target = themeRadios.find(radio => radio.checked) || themeRadios[0];
    if (target) {
        target.focus();
    }
}

function initTheme() {
    const useLegacyPopover = typeof HTMLElement.prototype.showPopover !== "function";
    const setLegacyThemeMenuOpen = open => {
        themeMenu.hidden = !open;
        themeBtn.setAttribute("aria-expanded", String(open));
        if (open) {
            focusCheckedThemeRadio();
        }
    };

    const saved = readStorage(STORAGE_KEYS.theme);
    applyTheme(saved || "dark", false);

    systemLightQuery.addEventListener("change", () => {
        if (themePreference === "system") {
            applyTheme("system", false);
        }
    });

    themeMenu.addEventListener("toggle", e => {
        if (e.newState === "open") {
            window.requestAnimationFrame(() => {
                focusCheckedThemeRadio();
            });
        }
    });

    themeRadios.forEach(radio => {
        radio.addEventListener("change", () => {
            if (radio.checked) {
                applyTheme(radio.value, true);
            }
        });
        radio.addEventListener("click", e => {
            // Close popover cleanly on pointer click while preserving arrow-key browsing
            if (e.detail > 0) {
                if (!useLegacyPopover && typeof themeMenu.hidePopover === "function") {
                    try {
                        themeMenu.hidePopover();
                    } catch {
                        // Already closed
                    }
                } else {
                    setLegacyThemeMenuOpen(false);
                }
            }
        });
    });

    // Fallback for browsers without native Popover API
    if (useLegacyPopover) {
        setLegacyThemeMenuOpen(false);
        themeBtn.addEventListener("click", () => {
            setLegacyThemeMenuOpen(themeMenu.hidden);
        });
        themeMenu.addEventListener("keydown", e => {
            if (e.key === "Escape" && !themeMenu.hidden) {
                e.preventDefault();
                setLegacyThemeMenuOpen(false);
                themeBtn.focus();
            }
        });
        document.addEventListener("click", e => {
            if (
                !themeMenu.hidden &&
                e.target &&
                !themeMenu.contains(e.target) &&
                !themeBtn.contains(e.target)
            ) {
                setLegacyThemeMenuOpen(false);
            }
        });
    }
}

// --- Volume & Mute Management ---

function applyDeckVolume(deck) {
    if (!deck) return;
    deck.muted = isMuted;
    deck.volume = isMuted ? 0 : volumePercent / 100;
}

function applyVolumeState(persist = true) {
    const clamped = Math.max(0, Math.min(100, Math.round(volumePercent / 5) * 5));
    volumePercent = clamped;
    volumeSlider.value = String(clamped);
    volumeReadout.textContent = `${clamped}%`;

    const filledCount = Math.round(clamped / 10);
    volSegments.forEach((seg, idx) => {
        seg.dataset.filled = idx < filledCount ? "true" : "false";
    });

    muteBtn.setAttribute("aria-pressed", String(isMuted));
    if (isMuted) {
        volumeBox.dataset.muted = "true";
    } else {
        delete volumeBox.dataset.muted;
    }

    decks.forEach(applyDeckVolume);
    syncActiveStaticGain();

    if (persist) {
        writeStorage(STORAGE_KEYS.volume, String(clamped));
        writeStorage(STORAGE_KEYS.muted, String(isMuted));
    }
}

function initVolumeControls() {
    const rawSavedVol = readStorage(STORAGE_KEYS.volume);
    if (rawSavedVol !== null && rawSavedVol.trim() !== "") {
        const savedVol = Number(rawSavedVol);
        if (Number.isFinite(savedVol) && savedVol >= 0 && savedVol <= 100) {
            volumePercent = savedVol;
        }
    }
    isMuted = readStorage(STORAGE_KEYS.muted) === "true";
    applyVolumeState(false);

    volumeSlider.addEventListener("input", () => {
        const nextVol = Number(volumeSlider.value);
        if (Number.isFinite(nextVol)) {
            volumePercent = nextVol;
            if (volumePercent > 0 && isMuted) {
                isMuted = false;
            }
            applyVolumeState(true);
        }
    });

    muteBtn.addEventListener("click", () => {
        isMuted = !isMuted;
        if (!isMuted && volumePercent === 0) {
            volumePercent = 20;
        }
        applyVolumeState(true);
    });
}

// --- Responsive Layout & Up Next Drawer Sync ---

const mobileLayoutQuery = window.matchMedia("(max-width: 899px)");

function syncMainRegionOrder() {
    if (!mainContent || !programGuide || !bandsRegion) return;
    const activeEl = document.activeElement;
    const preserveFocus = Boolean(activeEl && programGuide.contains(activeEl));

    if (mobileLayoutQuery.matches) {
        if (mainContent.firstElementChild !== programGuide) {
            mainContent.insertBefore(programGuide, bandsRegion);
            if (preserveFocus && typeof activeEl.focus === "function") {
                activeEl.focus({ preventScroll: true });
            }
        }
    } else if (mainContent.lastElementChild !== programGuide) {
        mainContent.appendChild(programGuide);
        if (preserveFocus && typeof activeEl.focus === "function") {
            activeEl.focus({ preventScroll: true });
        }
    }
}

function syncResponsiveUpNext() {
    if (userToggledUpNext) return;
    upNextDetails.open = !mobileLayoutQuery.matches;
}

function initResponsiveDrawer() {
    syncMainRegionOrder();
    syncResponsiveUpNext();
    upNextDetails.querySelector("summary")?.addEventListener("click", () => {
        userToggledUpNext = true;
    });
    mobileLayoutQuery.addEventListener("change", () => {
        syncMainRegionOrder();
        syncResponsiveUpNext();
    });
}

// --- Security & Manifest Normalization ---

function hasUnsafePathSegments(pathStr) {
    if (typeof pathStr !== "string" || pathStr.includes("\\") || pathStr.includes("\0")) {
        return true;
    }
    const segments = pathStr.split("/").filter(Boolean);
    return segments.includes("..") || segments.includes(".");
}

function hasRawOrEncodedTraversal(pathStr) {
    if (hasUnsafePathSegments(pathStr)) return true;
    const unquotedOnce = decodeURIComponent(pathStr);
    if (hasUnsafePathSegments(unquotedOnce)) return true;
    try {
        const unquotedTwice = decodeURIComponent(unquotedOnce);
        if (hasUnsafePathSegments(unquotedTwice)) return true;
    } catch {
        // Single-encoded literal '%' inside decoded text is non-traversing
    }
    return false;
}

function isSafeArchiveUrl(rawUrl, requiredPathPrefix = "") {
    if (typeof rawUrl !== "string" || !rawUrl) return false;
    if (rawUrl.includes("\\") || rawUrl.includes("\0")) return false;
    try {
        const rawPathMatch = rawUrl.match(/^[a-zA-Z][a-zA-Z0-9+.-]*:\/\/[^/?#]*(\/[^?#]*)?/);
        const rawPath = (rawPathMatch && rawPathMatch[1]) || "/";
        if (hasRawOrEncodedTraversal(rawPath)) return false;

        const parsed = new URL(rawUrl);
        if (parsed.protocol !== "https:") return false;
        if (parsed.username !== "" || parsed.password !== "") return false;
        if (parsed.hostname !== "archive.org" && !parsed.hostname.endsWith(".archive.org")) {
            return false;
        }

        if (hasRawOrEncodedTraversal(parsed.pathname)) return false;
        const unquotedPathname = decodeURIComponent(parsed.pathname);

        if (requiredPathPrefix) {
            for (const candidate of [rawPath, parsed.pathname, unquotedPathname]) {
                if (
                    !candidate.startsWith(requiredPathPrefix) ||
                    candidate.length <= requiredPathPrefix.length
                ) {
                    return false;
                }
            }
        }
        return true;
    } catch {
        return false;
    }
}

function extractIdentifierFromSource(sourceUrl) {
    if (!isSafeArchiveUrl(sourceUrl, "/details/")) return "";
    try {
        const parts = new URL(sourceUrl).pathname.split("/").filter(Boolean);
        const detailsIdx = parts.indexOf("details");
        return detailsIdx >= 0 && parts[detailsIdx + 1]
            ? decodeURIComponent(parts[detailsIdx + 1])
            : "";
    } catch {
        return "";
    }
}

function stripLeadingChannelCode(name) {
    return name.replace(/^CH\s+\d+\s*[—–-]\s*/i, "").trim();
}

function normalizeManifest(rawChannels) {
    if (!Array.isArray(rawChannels)) return [];

    const normalized = [];
    for (let idx = 0; idx < rawChannels.length; idx++) {
        const rawCh = rawChannels[idx];
        if (!rawCh || typeof rawCh !== "object") continue;

        const id = String(rawCh.id || "").trim();
        const rawName = String(rawCh.name || "").trim();
        if (!id || !rawName || !Array.isArray(rawCh.tracks)) continue;

        const code = String(rawCh.code || `CH ${String(idx + 1).padStart(2, "0")}`).trim();
        const name = stripLeadingChannelCode(rawName) || rawName;
        const category = String(rawCh.category || "General").trim() || "General";
        const shortCategory = String(rawCh.shortCategory || category).trim() || category;
        const tagline = String(rawCh.tagline || "").trim();
        const description = String(rawCh.description || tagline || "").trim();
        const playbackMode = rawCh.playbackMode === "sequential" ? "sequential" : "shuffled";

        const validTracks = rawCh.tracks
            .filter(t => (
                t &&
                typeof t === "object" &&
                Number.isFinite(Number(t.duration)) &&
                Number(t.duration) > 0 &&
                isSafeArchiveUrl(t.url, "/download/")
            ))
            .map(t => {
                const source = isSafeArchiveUrl(t.source, "/details/") ? t.source : "";
                const identifier = String(t.identifier || "").trim() || extractIdentifierFromSource(source);
                return {
                    title: String(t.title || "Untitled").trim() || "Untitled",
                    creator: String(t.creator || "Unknown").trim() || "Unknown",
                    identifier,
                    url: t.url,
                    source,
                    duration: Number(t.duration),
                };
            });

        const totalDuration = validTracks.reduce((sum, t) => sum + t.duration, 0);
        if (!validTracks.length || totalDuration <= 0) continue;

        normalized.push({
            id,
            code,
            name,
            category,
            shortCategory,
            tagline,
            description,
            playbackMode,
            totalDuration,
            tracks: validTracks,
        });
    }
    return normalized;
}

// --- Screen-Reader Announcements (ariaNotify + Progressive Fallback) ---

function notifyScreenReader(message, delayMs = 200) {
    if (!message) return;
    if (announceTimerId !== null) {
        clearTimeout(announceTimerId);
    }
    announceTimerId = setTimeout(() => {
        announceTimerId = null;
        if (typeof document.ariaNotify === "function") {
            try {
                document.ariaNotify(message, { priority: "normal" });
                return;
            } catch {
                // Fall back to aria-live region below
            }
        }
        if (srAnnouncer) {
            srAnnouncer.textContent = "";
            window.requestAnimationFrame(() => {
                srAnnouncer.textContent = message;
            });
        }
    }, delayMs);
}

// --- Web Audio API Tuning Static ---

let audioCtx = null;
let noiseBuffer = null;
let activeStatic = null;

function effectiveStaticGain(baseGain) {
    if (isMuted || volumePercent <= 0) {
        return MIN_GAIN_FLOOR;
    }
    return Math.max(baseGain * (volumePercent / 100), MIN_GAIN_FLOOR);
}

function clearAudioSuspendTimer() {
    if (audioSuspendTimerId !== null) {
        clearTimeout(audioSuspendTimerId);
        audioSuspendTimerId = null;
    }
}

function scheduleIdleAudioSuspend(delayMs = 120) {
    clearAudioSuspendTimer();
    audioSuspendTimerId = setTimeout(() => {
        audioSuspendTimerId = null;
        if (!isPlaying && !activeStatic && audioCtx && audioCtx.state === "running") {
            if (typeof audioCtx.suspend === "function") {
                audioCtx.suspend().catch(() => {});
            }
        }
    }, delayMs);
}

function initAudioContext() {
    clearAudioSuspendTimer();
    if (!audioCtx) {
        const AudioContextClass = window.AudioContext || window.webkitAudioContext;
        if (!AudioContextClass) return;
        audioCtx = new AudioContextClass();

        const bufferSize = audioCtx.sampleRate * 2;
        noiseBuffer = audioCtx.createBuffer(1, bufferSize, audioCtx.sampleRate);
        const data = noiseBuffer.getChannelData(0);
        for (let i = 0; i < bufferSize; i++) {
            data[i] = Math.random() * 2 - 1;
        }
    }
    if (audioCtx.state === "suspended") {
        audioCtx.resume().catch(() => {});
    }
}

function startStatic(baseGain = BASE_STATIC_GAIN) {
    initAudioContext();
    if (!audioCtx || !noiseBuffer) return;
    stopStatic(0.02);

    const targetGain = effectiveStaticGain(baseGain);

    const source = audioCtx.createBufferSource();
    source.buffer = noiseBuffer;
    source.loop = true;

    const filter = audioCtx.createBiquadFilter();
    filter.type = "bandpass";
    filter.frequency.value = 1400;
    filter.Q.value = 0.7;

    const gain = audioCtx.createGain();
    gain.gain.setValueAtTime(MIN_GAIN_FLOOR, audioCtx.currentTime);
    gain.gain.exponentialRampToValueAtTime(targetGain, audioCtx.currentTime + 0.05);

    source.connect(filter).connect(gain).connect(audioCtx.destination);
    source.start();

    activeStatic = { source, gain, baseGain };
}

function syncActiveStaticGain() {
    if (!activeStatic || !audioCtx) return;
    const now = audioCtx.currentTime;
    const targetGain = effectiveStaticGain(activeStatic.baseGain);
    activeStatic.gain.gain.cancelScheduledValues(now);
    activeStatic.gain.gain.setValueAtTime(Math.max(activeStatic.gain.gain.value, MIN_GAIN_FLOOR), now);
    activeStatic.gain.gain.exponentialRampToValueAtTime(targetGain, now + 0.04);
}

function stopStatic(fadeSec = 0.15) {
    if (!activeStatic || !audioCtx) return;
    const { source, gain } = activeStatic;
    activeStatic = null;

    const now = audioCtx.currentTime;
    gain.gain.cancelScheduledValues(now);
    gain.gain.setValueAtTime(Math.max(gain.gain.value, MIN_GAIN_FLOOR), now);
    gain.gain.exponentialRampToValueAtTime(MIN_GAIN_FLOOR, now + fadeSec);
    try {
        source.stop(now + fadeSec + 0.02);
    } catch {
        // Ignore already-stopped nodes
    }
}

// --- Formatting Helpers ---

function getSyncState(channel) {
    const nowMs = Date.now() + clockOffsetMs;
    if (!channel || !channel.tracks.length || !(channel.totalDuration > 0)) {
        return null;
    }

    let cursor = ((nowMs / 1000) % channel.totalDuration + channel.totalDuration) % channel.totalDuration;

    for (let i = 0; i < channel.tracks.length; i++) {
        const track = channel.tracks[i];
        if (cursor < track.duration) {
            return { index: i, track, offset: cursor, nowMs };
        }
        cursor -= track.duration;
    }
    return { index: 0, track: channel.tracks[0], offset: 0, nowMs };
}

function formatClock24(ms, { includeSeconds = true } = {}) {
    const d = new Date(ms);
    const hh = String(d.getHours()).padStart(2, "0");
    const mm = String(d.getMinutes()).padStart(2, "0");
    if (!includeSeconds) {
        return `${hh}:${mm}`;
    }
    const ss = String(d.getSeconds()).padStart(2, "0");
    return `${hh}:${mm}:${ss}`;
}

function formatDuration(sec) {
    const total = Math.max(0, Math.floor(Number(sec) || 0));
    const hours = Math.floor(total / 3600);
    const mins = Math.floor((total % 3600) / 60);
    const secs = total % 60;

    if (hours > 0) {
        return `${hours}:${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
    }
    return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

function formatTrackLabel(track) {
    return track.creator && track.creator !== "Unknown"
        ? `${track.title} — ${track.creator}`
        : track.title;
}

function formatSpokenChannelCode(code) {
    return String(code || "").replace(/^CH\s+/i, "Channel ");
}

function createChannelCodeNode(code, className = "ch-code") {
    const span = document.createElement("span");
    if (className) {
        span.className = className;
    }
    const raw = String(code || "").trim();
    const match = raw.match(/^(CH)(\s+.+)$/i);
    if (!match) {
        span.textContent = raw;
        return span;
    }

    const visualAbbr = document.createElement("span");
    visualAbbr.setAttribute("aria-hidden", "true");
    visualAbbr.textContent = match[1];

    const srWord = document.createElement("span");
    srWord.className = "sr-only";
    srWord.textContent = "Channel";

    span.append(visualAbbr, srWord, document.createTextNode(match[2]));
    return span;
}

function formatQuotedPromo(description) {
    if (!description) return "";
    if (description.startsWith('"') && description.endsWith('"')) {
        return description;
    }
    return `"${description}"`;
}

function createSourceLink(track) {
    if (!track.source) return null;
    const link = document.createElement("a");
    link.href = track.source;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.className = "source-link";
    link.textContent = "[Archive]";
    link.setAttribute(
        "aria-label",
        `View ${track.title} on Internet Archive (opens in new tab)`
    );
    return link;
}

// --- Media Session API & Document Title Integration ---

function resolveAssetUrl(relativePath) {
    try {
        if (window.location && window.location.href) {
            return new URL(relativePath, window.location.href).href;
        }
    } catch {
        // Fall back to relative path in non-browser test environments
    }
    return relativePath;
}

function updateDocumentTitle() {
    if (isPlaying && currentChannel) {
        document.title = `\u25B6 ${currentChannel.code} ${currentChannel.name} — Archival Dial`;
    } else {
        document.title = DEFAULT_DOCUMENT_TITLE;
    }
}

function updateMediaSessionMetadata(channel, track) {
    updateDocumentTitle();

    if (!("mediaSession" in navigator) || typeof window.MediaMetadata !== "function") {
        return;
    }
    if (!channel || !track) {
        navigator.mediaSession.metadata = null;
        return;
    }

    const stationLabel = `${channel.code} — ${channel.name}`;
    const artistLabel = track.creator && track.creator !== "Unknown"
        ? track.creator
        : "Internet Archive";

    try {
        navigator.mediaSession.metadata = new window.MediaMetadata({
            title: track.title,
            artist: artistLabel,
            album: stationLabel,
            artwork: [
                { src: resolveAssetUrl("./icon-192.png"), sizes: "192x192", type: "image/png" },
                { src: resolveAssetUrl("./icon-512.png"), sizes: "512x512", type: "image/png" },
            ],
        });
    } catch {
        // Ignore non-fatal MediaMetadata errors on older browsers
    }
}

function updateMediaSessionPlaybackState() {
    if (!("mediaSession" in navigator)) return;
    try {
        if (isPlaying) {
            navigator.mediaSession.playbackState = "playing";
        } else if (hasPlayedInSession) {
            navigator.mediaSession.playbackState = "paused";
        } else {
            navigator.mediaSession.playbackState = "none";
        }
    } catch {
        // Ignore read-only / unsupported playbackState implementations
    }
}

function startPlaybackFromGesture(channel = currentChannel) {
    if (!channels.length || !channel) return;
    unlockDecksFromUserGesture();
    isPlaying = true;
    hasPlayedInSession = true;
    consecutiveErrors = 0;
    consecutiveFailedSlots = 0;
    updateTransportButton();
    tuneTo(channel);
}

function getVisibleChannels() {
    if (activeBandFilter === "All") return channels;
    const filtered = channels.filter(ch => ch.shortCategory === activeBandFilter);
    return filtered.length ? filtered : channels;
}

function scrollStationCardIntoView(channelId) {
    if (document.hidden || !channelId) return;
    const ref = cardRefsById.get(channelId);
    const card = ref && ref.article;
    if (!card || typeof card.scrollIntoView !== "function") return;
    const behavior = reducedMotionQuery && reducedMotionQuery.matches ? "auto" : "smooth";
    card.scrollIntoView({ block: "nearest", behavior });
}

function stepChannel(direction, { scrollIntoView = false } = {}) {
    const list = getVisibleChannels();
    if (!list.length) return;
    const currentIdx = currentChannel
        ? list.findIndex(ch => ch.id === currentChannel.id)
        : -1;
    let nextIdx;
    if (currentIdx < 0) {
        nextIdx = direction >= 0 ? 0 : list.length - 1;
    } else {
        nextIdx = ((currentIdx + direction) % list.length + list.length) % list.length;
    }
    const targetChannel = list[nextIdx];
    if (!targetChannel) return;

    startPlaybackFromGesture(targetChannel);
    if (scrollIntoView) {
        scrollStationCardIntoView(targetChannel.id);
    }
}

function initMediaSession() {
    if (!("mediaSession" in navigator) || typeof navigator.mediaSession.setActionHandler !== "function") {
        return;
    }

    const actions = [
        [
            "play",
            () => {
                if (!isPlaying) {
                    startPlaybackFromGesture(currentChannel);
                }
            },
        ],
        [
            "pause",
            () => {
                if (isPlaying) {
                    stopPlayback("Playback stopped.");
                }
            },
        ],
        [
            "stop",
            () => {
                if (isPlaying) {
                    stopPlayback("Playback stopped.");
                }
            },
        ],
        ["previoustrack", () => stepChannel(-1)],
        ["nexttrack", () => stepChannel(1)],
    ];

    for (const [action, handler] of actions) {
        try {
            navigator.mediaSession.setActionHandler(action, handler);
        } catch {
            // Unsupported action in this browser
        }
    }

    updateMediaSessionPlaybackState();
    updateDocumentTitle();
}

// --- Transport Button UI ---

function updateTransportButton() {
    if (isPlaying) {
        playStopBtn.dataset.playing = "true";
        playStopIcon.textContent = "\u25A0";
        playStopLabel.textContent = "Stop";
    } else {
        delete playStopBtn.dataset.playing;
        playStopIcon.textContent = "\u25B6";
        playStopLabel.textContent = "Play";
    }
    updateActiveStationCards();
    updatePlayerBar();
    updateMediaSessionPlaybackState();
    updateDocumentTitle();
}

function resetPlayerBarDisplay(message, valueText = "Tuner off") {
    if (playerTrackInfo) {
        delete playerTrackInfo.dataset.trackLine;
        playerTrackInfo.textContent = message;
    }
    if (playerTime) {
        playerTime.textContent = "--:-- / --:--";
    }
    if (playerProgress) {
        playerProgress.setAttribute("aria-valuenow", "0");
        playerProgress.setAttribute("aria-valuetext", valueText);
    }
    if (playerProgressFill) {
        playerProgressFill.setAttribute("width", "0");
    }
}

function updatePlayerBar() {
    if (playerBar) {
        if (isPlaying) {
            playerBar.dataset.playing = "true";
        } else {
            delete playerBar.dataset.playing;
        }
    }

    if (playerStatusText) {
        if (isPlaying && isTuningOrBridging) {
            playerStatusText.textContent = "Tuning";
        } else if (isPlaying) {
            playerStatusText.textContent = "On Air";
        } else {
            playerStatusText.textContent = "Tuner Off";
        }
    }

    if (!currentChannel) {
        resetPlayerBarDisplay("Select any station or press Play to tune in live.", "Tuner off");
        return;
    }

    const sync = getSyncState(currentChannel);
    if (!sync) {
        resetPlayerBarDisplay(`${currentChannel.code} \u00B7 Schedule unavailable`, "Schedule unavailable");
        return;
    }

    const trackLineKey = `${currentChannel.code} \u00B7 ${formatTrackLabel(sync.track)}`;
    if (playerTrackInfo && playerTrackInfo.dataset.trackLine !== trackLineKey) {
        playerTrackInfo.dataset.trackLine = trackLineKey;
        playerTrackInfo.replaceChildren(
            createChannelCodeNode(currentChannel.code, ""),
            document.createTextNode(` \u00B7 ${formatTrackLabel(sync.track)}`)
        );
    }

    const elapsedLabel = formatDuration(sync.offset);
    const totalLabel = formatDuration(sync.track.duration);
    const timeLabel = isPlaying
        ? `${elapsedLabel} / ${totalLabel}`
        : `--:-- / ${totalLabel}`;
    if (playerTime && playerTime.textContent !== timeLabel) {
        playerTime.textContent = timeLabel;
    }

    const ratio = isPlaying && sync.track.duration > 0
        ? Math.max(0, Math.min(1, sync.offset / sync.track.duration))
        : 0;
    const widthVal = String(Math.round(ratio * 1000));
    const pctVal = String(Math.round(ratio * 100));
    const valueText = isPlaying
        ? `${elapsedLabel} of ${totalLabel} (${pctVal}%)`
        : "Tuner off";

    if (playerProgressFill && playerProgressFill.getAttribute("width") !== widthVal) {
        playerProgressFill.setAttribute("width", widthVal);
    }
    if (playerProgress) {
        if (playerProgress.getAttribute("aria-valuenow") !== pctVal) {
            playerProgress.setAttribute("aria-valuenow", pctVal);
        }
        if (playerProgress.getAttribute("aria-valuetext") !== valueText) {
            playerProgress.setAttribute("aria-valuetext", valueText);
        }
    }
}

// --- Program Guide & Schedule Rendering ---

function getShareButtonAriaLabel(channel, copied = false) {
    if (!channel) return copied ? "Copied station link" : "Share station link";
    const action = copied ? "Copied" : "Share";
    return `${action} link for ${formatSpokenChannelCode(channel.code)} — ${channel.name}`;
}

function resetShareButtonState(channel = currentChannel) {
    if (shareResetTimerId !== null) {
        clearTimeout(shareResetTimerId);
        shareResetTimerId = null;
    }
    if (!shareStationBtn) return;
    delete shareStationBtn.dataset.copied;
    shareStationBtn.textContent = "Share";
    if (channel) {
        shareStationBtn.setAttribute("aria-label", getShareButtonAriaLabel(channel, false));
    }
}

function renderStationBanner(channel) {
    if (!channel) return;
    guideStationTitle.replaceChildren(
        createChannelCodeNode(channel.code, ""),
        document.createTextNode(` — ${channel.name}`)
    );
    guideStationPromo.textContent = formatQuotedPromo(channel.description);
    if (shareStationBtn) {
        resetShareButtonState(channel);
        shareStationBtn.disabled = false;
    }
}

async function copyTextToClipboard(text) {
    if (
        typeof navigator !== "undefined" &&
        navigator.clipboard &&
        typeof navigator.clipboard.writeText === "function"
    ) {
        await navigator.clipboard.writeText(text);
        return true;
    }

    const tempInput = document.createElement("textarea");
    tempInput.value = text;
    tempInput.setAttribute("readonly", "");
    tempInput.className = "sr-only";
    document.body.appendChild(tempInput);
    tempInput.select();
    let copied = false;
    try {
        copied = typeof document.execCommand === "function" && document.execCommand("copy");
    } finally {
        document.body.removeChild(tempInput);
    }
    return copied;
}

function initShareButton() {
    if (!shareStationBtn) return;
    shareStationBtn.addEventListener("click", async () => {
        if (!currentChannel) return;
        const shareUrl = resolveAssetUrl(`#${encodeURIComponent(currentChannel.id)}`);
        try {
            const copied = await copyTextToClipboard(shareUrl);
            if (!copied) throw new Error("Clipboard copy unavailable");
            resetShareButtonState(currentChannel);
            shareStationBtn.dataset.copied = "true";
            shareStationBtn.textContent = "Copied";
            shareStationBtn.setAttribute("aria-label", getShareButtonAriaLabel(currentChannel, true));
            notifyScreenReader(
                `Copied ${formatSpokenChannelCode(currentChannel.code)} ${currentChannel.name} link to clipboard.`,
                50
            );
            shareResetTimerId = window.setTimeout(() => {
                resetShareButtonState(currentChannel);
            }, 1800);
        } catch {
            notifyScreenReader("Unable to copy station link. Copy the URL from your address bar.", 50);
        }
    });
}

let aboutDrawerReturnFocusEl = null;

function restoreAboutDrawerFocus() {
    const target = aboutDrawerReturnFocusEl && typeof aboutDrawerReturnFocusEl.focus === "function"
        ? aboutDrawerReturnFocusEl
        : aboutBtn;
    aboutDrawerReturnFocusEl = null;
    if (target && typeof target.focus === "function") {
        target.focus();
    }
}

function openAboutDrawer({ updateHash = true } = {}) {
    if (!aboutDrawer) return;
    if (!aboutDrawer.open) {
        aboutDrawerReturnFocusEl =
            document.activeElement && document.activeElement !== document.body
                ? document.activeElement
                : aboutBtn;
        if (typeof aboutDrawer.showModal === "function") {
            aboutDrawer.showModal();
        } else {
            aboutDrawer.setAttribute("open", "");
        }
        if (aboutCloseBtn && typeof aboutCloseBtn.focus === "function") {
            aboutCloseBtn.focus();
        }
    }
    if (updateHash && window.location && window.location.hash !== "#about") {
        window.history.replaceState(null, "", "#about");
    }
}

function handleAboutDrawerClosed() {
    if (window.location && window.location.hash === "#about" && currentChannel) {
        syncChannelUrlHash(currentChannel);
    }
    restoreAboutDrawerFocus();
}

function closeAboutDrawer() {
    if (!aboutDrawer || !aboutDrawer.open) return;
    if (typeof aboutDrawer.close === "function") {
        aboutDrawer.close();
    } else {
        aboutDrawer.removeAttribute("open");
        handleAboutDrawerClosed();
    }
}

function initAboutDrawer() {
    if (!aboutDrawer) return;

    if (aboutBtn) {
        aboutBtn.addEventListener("click", () => {
            openAboutDrawer({ updateHash: true });
        });
    }

    if (aboutCloseBtn) {
        aboutCloseBtn.addEventListener("click", () => {
            closeAboutDrawer();
        });
    }

    const supportsClosedBy =
        typeof window.HTMLDialogElement === "function" &&
        "closedBy" in window.HTMLDialogElement.prototype;

    if (!supportsClosedBy) {
        aboutDrawer.addEventListener("click", e => {
            if (e.target !== aboutDrawer) return;
            const rect = aboutDrawer.getBoundingClientRect();
            const isInsideDialog =
                rect.top <= e.clientY &&
                e.clientY <= rect.top + rect.height &&
                rect.left <= e.clientX &&
                e.clientX <= rect.left + rect.width;
            if (!isInsideDialog) {
                closeAboutDrawer();
            }
        });
    }

    aboutDrawer.addEventListener("close", handleAboutDrawerClosed);
}

function renderActiveTrackDetails(track) {
    if (!track) {
        activeTrackTitle.textContent = "Schedule unavailable.";
        activeTrackMeta.replaceChildren();
        return;
    }

    activeTrackTitle.textContent = formatTrackLabel(track);

    const metaNodes = [];
    const idSpan = document.createElement("span");
    idSpan.className = "active-track-id";
    idSpan.textContent = track.identifier ? `ID: ${track.identifier}` : "Internet Archive Audio";
    metaNodes.push(idSpan);

    const sourceLink = createSourceLink(track);
    if (sourceLink) {
        metaNodes.push(sourceLink);
    }

    activeTrackMeta.replaceChildren(...metaNodes);
}

function setProgramGuideState(channel, stateLabelText, track, announceText = null, announceDelayMs = 200) {
    renderStationBanner(channel);
    playbackStateLabel.textContent = stateLabelText;
    if (isPlaying && !isTuningOrBridging) {
        playbackStateLabel.dataset.live = "true";
    } else {
        delete playbackStateLabel.dataset.live;
    }
    renderActiveTrackDetails(track);
    updatePlayerBar();
    updateMediaSessionMetadata(channel, track);

    if (announceText) {
        notifyScreenReader(announceText, announceDelayMs);
    }
}

function renderSchedule(channel) {
    scheduleList.replaceChildren();
    const sync = getSyncState(channel);
    if (!sync) return;

    const { index, track, offset, nowMs } = sync;
    displayedGuideTrackIndex = index;
    const count = Math.min(UP_NEXT_MAX_ROWS, channel.tracks.length - 1);

    if (count <= 0) {
        const li = document.createElement("li");
        li.className = "schedule-empty";
        li.textContent = "Continuous single-track broadcast loop.";
        scheduleList.appendChild(li);
        return;
    }

    let nextStartMs = nowMs + (track.duration - offset) * 1000;

    for (let step = 1; step <= count; step++) {
        const nextTrack = channel.tracks[(index + step) % channel.tracks.length];
        const li = document.createElement("li");

        const idxEl = document.createElement("span");
        idxEl.className = "sched-idx";
        idxEl.textContent = String(step).padStart(2, "0");

        const timeEl = document.createElement("time");
        timeEl.dateTime = new Date(nextStartMs).toISOString();
        timeEl.textContent = formatClock24(nextStartMs);

        const trackWrap = document.createElement("span");
        trackWrap.className = "sched-track";
        trackWrap.textContent = formatTrackLabel(nextTrack);

        const durSpan = document.createElement("span");
        durSpan.className = "sched-dur";
        durSpan.textContent = `[${formatDuration(nextTrack.duration)}]`;

        li.append(idxEl, timeEl, trackWrap, durSpan);

        const sourceLink = createSourceLink(nextTrack);
        if (sourceLink) {
            li.appendChild(sourceLink);
        }

        scheduleList.appendChild(li);
        nextStartMs += nextTrack.duration * 1000;
    }
}

function renderRecentlyAired() {
    if (recentlyAiredCount) {
        recentlyAiredCount.textContent = `(${recentlyAired.length})`;
    }
    if (!recentlyAiredList) return;

    recentlyAiredList.replaceChildren();
    if (!recentlyAired.length) {
        const emptyLi = document.createElement("li");
        emptyLi.className = "history-empty";
        emptyLi.textContent = "Tracks you listen to will appear here.";
        recentlyAiredList.appendChild(emptyLi);
        return;
    }

    for (const entry of recentlyAired) {
        const li = document.createElement("li");

        const timeEl = document.createElement("time");
        timeEl.dateTime = new Date(entry.timestampMs).toISOString();
        timeEl.textContent = formatClock24(entry.timestampMs, { includeSeconds: false });

        const stationEl = document.createElement("span");
        stationEl.className = "history-station";
        stationEl.appendChild(createChannelCodeNode(entry.channelCode, ""));

        const stationNameSr = document.createElement("span");
        stationNameSr.className = "sr-only";
        stationNameSr.textContent = ` — ${entry.channelName}`;
        stationEl.appendChild(stationNameSr);

        const trackEl = document.createElement("span");
        trackEl.className = "history-track";
        trackEl.textContent = formatTrackLabel(entry.track);

        li.append(timeEl, stationEl, trackEl);

        const sourceLink = createSourceLink(entry.track);
        if (sourceLink) {
            li.appendChild(sourceLink);
        }

        recentlyAiredList.appendChild(li);
    }
}

function recordRecentlyAired(channel, track, timestampMs = Date.now() + clockOffsetMs) {
    if (!channel || !track) return;

    const latest = recentlyAired[0];
    if (
        latest &&
        latest.channelId === channel.id &&
        latest.track.url === track.url &&
        latest.track.title === track.title
    ) {
        return;
    }

    recentlyAired.unshift({
        timestampMs,
        channelId: channel.id,
        channelCode: channel.code,
        channelName: channel.name,
        track,
    });

    if (recentlyAired.length > RECENTLY_AIRED_MAX) {
        recentlyAired.length = RECENTLY_AIRED_MAX;
    }

    renderRecentlyAired();
}

// --- Dual-Deck Playback Lifecycle & Wall-Clock Sync ---

function unlockDecksFromUserGesture() {
    initAudioContext();
    if (standbyDeckUnlocked || !standbyDeck) return;
    standbyDeckUnlocked = true;

    if (!standbyDeck.hasAttribute("src")) {
        standbyDeck.muted = true;
        try {
            const unlockPromise = standbyDeck.play();
            if (unlockPromise && typeof unlockPromise.catch === "function") {
                unlockPromise.catch(() => {});
            }
            standbyDeck.pause();
        } catch {
            // Ignore synchronous DOM exceptions on empty deck unlock
        }
        applyDeckVolume(standbyDeck);
    }
}

function resetDeck(deck) {
    if (!deck) return;
    deck.pause();
    deck.preload = "none";
    if (deck.hasAttribute("src")) {
        deck.removeAttribute("src");
        deck.load();
    }
}

function clearStandbyPreload() {
    if (preloadState?.abortController) {
        preloadState.abortController.abort();
    }
    preloadState = null;
    resetDeck(standbyDeck);
}

function isStandbyUsableFor(channelId, trackIndex) {
    return Boolean(
        preloadState &&
        preloadState.channelId === channelId &&
        preloadState.trackIndex === trackIndex &&
        !preloadState.failed &&
        standbyDeck &&
        !standbyDeck.error &&
        standbyDeck.hasAttribute("src")
    );
}

function ensureStandbyPreload(channel, trackIndex) {
    if (!channel || !standbyDeck || trackIndex < 0 || trackIndex >= channel.tracks.length) {
        return;
    }
    if (
        preloadState &&
        preloadState.channelId === channel.id &&
        preloadState.trackIndex === trackIndex
    ) {
        return;
    }

    clearStandbyPreload();

    const nextTrack = channel.tracks[trackIndex];
    if (!nextTrack) return;

    const abortController = new AbortController();
    const state = {
        channelId: channel.id,
        trackIndex,
        track: nextTrack,
        ready: false,
        failed: false,
        abortController,
    };
    preloadState = state;

    applyDeckVolume(standbyDeck);
    standbyDeck.autoplay = false;
    standbyDeck.preload = "auto";
    standbyDeck.src = nextTrack.url;
    standbyDeck.load();

    standbyDeck.addEventListener(
        "loadedmetadata",
        () => {
            if (abortController.signal.aborted || preloadState !== state) return;
            state.ready = true;
        },
        { once: true, signal: abortController.signal }
    );
}

function maybePreloadNextTrack() {
    if (!isPlaying || isTuningOrBridging || !currentChannel || activeTrackIndex < 0 || !activeDeck) {
        return;
    }

    const sync = getSyncState(currentChannel);
    if (!sync) return;

    const slotRemaining = sync.index === activeTrackIndex
        ? Math.max(0, sync.track.duration - sync.offset)
        : 0;
    const mediaDuration = activeDeck.duration;
    const mediaRemaining = Number.isFinite(mediaDuration) && mediaDuration > 0
        ? Math.max(0, mediaDuration - activeDeck.currentTime)
        : Infinity;

    const effectiveRemaining = Math.min(slotRemaining, mediaRemaining);
    if (effectiveRemaining <= PRELOAD_LEAD_SEC) {
        const nextIndex = (activeTrackIndex + 1) % currentChannel.tracks.length;
        ensureStandbyPreload(currentChannel, nextIndex);
    }
}

function clearStallStaticTimer() {
    if (stallStaticTimerId !== null) {
        clearTimeout(stallStaticTimerId);
        stallStaticTimerId = null;
    }
}

function armStallStaticTimer(channel, track) {
    clearStallStaticTimer();
    stallStaticTimerId = setTimeout(() => {
        stallStaticTimerId = null;
        if (!isPlaying || !isTuningOrBridging || currentChannel?.id !== channel.id) {
            return;
        }
        startStatic(BRIDGE_STATIC_GAIN);
        setProgramGuideState(channel, "Buffering Next Program...", track, null);
    }, STALL_STATIC_DELAY_MS);
}

function cancelPendingPlaybackWork() {
    if (tuneAbortController) {
        tuneAbortController.abort();
        tuneAbortController = null;
    }
    if (staticStopTimerId !== null) {
        clearTimeout(staticStopTimerId);
        staticStopTimerId = null;
    }
    clearStallStaticTimer();
    if (retryTimerId !== null) {
        clearTimeout(retryTimerId);
        retryTimerId = null;
    }
    if (gapBridgeTimerId !== null) {
        clearTimeout(gapBridgeTimerId);
        gapBridgeTimerId = null;
    }
    isTuningOrBridging = false;
    isWaitingOnDeadNode = false;
}

function clearAllMediaDecks() {
    clearStandbyPreload();
    resetDeck(activeDeck);
    resetDeck(standbyDeck);
}

function stopPlayback(announceMessage = null) {
    cancelPendingPlaybackWork();
    isPlaying = false;
    activeTrackIndex = -1;
    consecutiveErrors = 0;
    consecutiveFailedSlots = 0;
    stopStatic(0.05);
    scheduleIdleAudioSuspend(120);
    clearAllMediaDecks();
    updateTransportButton();

    if (currentChannel) {
        const sync = getSyncState(currentChannel);
        setProgramGuideState(
            currentChannel,
            "Airing Now \u2022 Tuner Off",
            sync ? sync.track : null,
            announceMessage
        );
        renderSchedule(currentChannel);
    } else if (announceMessage) {
        notifyScreenReader(announceMessage, 150);
    }
}

function syncChannelUrlHash(channel) {
    if (!channel) return;
    const targetHash = `#${channel.id}`;
    if (window.location.hash !== targetHash) {
        window.history.replaceState(null, "", targetHash);
    }
}

function bridgeUntilNextTrack(
    channel,
    sync,
    {
        silent = false,
        preserveStandby = false,
        stateLabel = null,
        announceText = null,
        isDeadNodeWait = false,
    } = {}
) {
    cancelPendingPlaybackWork();
    resetDeck(activeDeck);
    if (!preserveStandby) {
        clearStandbyPreload();
    }
    isTuningOrBridging = true;
    isWaitingOnDeadNode = Boolean(isDeadNodeWait);

    const remainingSec = Math.max(0, sync.track.duration - sync.offset);
    const waitMs = Math.ceil(remainingSec * 1000) + 40;
    const nextIndex = (sync.index + 1) % channel.tracks.length;
    const nextTrack = channel.tracks[nextIndex];

    if (preserveStandby && remainingSec <= PRELOAD_LEAD_SEC) {
        ensureStandbyPreload(channel, nextIndex);
    }

    if (silent) {
        stopStatic(0.05);
        if (stateLabel) {
            setProgramGuideState(channel, stateLabel, nextTrack, announceText, 300);
        }
    } else {
        startStatic(BRIDGE_STATIC_GAIN);
        setProgramGuideState(
            channel,
            stateLabel || "Standing By For Next Program...",
            nextTrack,
            announceText || `${formatSpokenChannelCode(channel.code)} ${channel.name}. Standing by for ${formatTrackLabel(nextTrack)}.`,
            300
        );
    }

    gapBridgeTimerId = setTimeout(() => {
        gapBridgeTimerId = null;
        isTuningOrBridging = false;
        isWaitingOnDeadNode = false;
        if (isPlaying && currentChannel?.id === channel.id) {
            tuneTo(channel, { updateHash: false, withTuningStatic: false });
        }
    }, waitMs);
}

function isNearOrPastMediaEnd(deck, offset) {
    if (!deck) return false;
    const mediaDuration = deck.duration;
    return (
        Number.isFinite(mediaDuration) &&
        mediaDuration > 0 &&
        offset >= mediaDuration - MIN_REMAINING_PLAY_SEC
    );
}

function startActiveDeckFromMetadata(channel, initialSync, { withTuningStatic = true } = {}) {
    consecutiveErrors = 0;

    const freshSync = getSyncState(channel);
    if (!freshSync) return;

    if (freshSync.index !== initialSync.index) {
        tuneTo(channel, { updateHash: false, withTuningStatic });
        return;
    }

    if (isNearOrPastMediaEnd(activeDeck, freshSync.offset)) {
        clearStallStaticTimer();
        bridgeUntilNextTrack(channel, freshSync, { silent: false, preserveStandby: true });
        return;
    }

    const targetOffset = Math.max(0, freshSync.offset);
    if (targetOffset > 0.25 || activeDeck.currentTime > 0.25) {
        try {
            activeDeck.currentTime = targetOffset;
        } catch {
            // Stream seek range may settle shortly after play starts
        }
    }
    renderSchedule(channel);

    tuneAbortController = new AbortController();
    const { signal } = tuneAbortController;
    const playingDeck = activeDeck;

    playingDeck.play()
        .then(() => {
            if (signal.aborted || !isPlaying || playingDeck !== activeDeck) return;
            tuneAbortController = null;
            clearStallStaticTimer();
            isTuningOrBridging = false;
            isWaitingOnDeadNode = false;
            consecutiveFailedSlots = 0;

            if (activeStatic) {
                const fadeDelayMs = withTuningStatic ? 180 : 40;
                staticStopTimerId = setTimeout(() => {
                    staticStopTimerId = null;
                    stopStatic(0.15);
                }, fadeDelayMs);
            }

            recordRecentlyAired(channel, freshSync.track, freshSync.nowMs);
            setProgramGuideState(
                channel,
                "Now Playing",
                freshSync.track,
                `${formatSpokenChannelCode(channel.code)} ${channel.name}. Now playing: ${formatTrackLabel(freshSync.track)}.`,
                120
            );
            maybePreloadNextTrack();
        })
        .catch(err => {
            if (signal.aborted || playingDeck !== activeDeck) return;
            tuneAbortController = null;
            clearStallStaticTimer();
            console.warn("Playback blocked:", err);
            stopPlayback("Playback blocked by browser — press Play again.");
        });
}

function awaitActiveDeckMetadata(channel, initialSync, { withTuningStatic = true } = {}) {
    tuneAbortController = new AbortController();
    const { signal } = tuneAbortController;
    const targetDeck = activeDeck;

    targetDeck.addEventListener(
        "loadedmetadata",
        () => {
            if (
                signal.aborted ||
                !isPlaying ||
                targetDeck !== activeDeck ||
                currentChannel?.id !== channel.id
            ) {
                return;
            }
            tuneAbortController = null;
            startActiveDeckFromMetadata(channel, initialSync, { withTuningStatic });
        },
        { once: true, signal }
    );
}

function promoteStandbyDeck(channel, sync) {
    cancelPendingPlaybackWork();
    stopStatic(0.05);

    if (preloadState?.abortController) {
        preloadState.abortController.abort();
    }
    preloadState = null;

    const previousActiveDeck = activeDeck;
    activeDeck = standbyDeck;
    standbyDeck = previousActiveDeck;
    resetDeck(standbyDeck);

    isTuningOrBridging = true;
    activeTrackIndex = sync.index;
    hasPlayedInSession = true;
    applyDeckVolume(activeDeck);
    updateTransportButton();

    if (activeDeck.readyState >= 1) {
        startActiveDeckFromMetadata(channel, sync, { withTuningStatic: false });
    } else {
        armStallStaticTimer(channel, sync.track);
        awaitActiveDeckMetadata(channel, sync, { withTuningStatic: false });
    }
}

function tuneTo(channel, { updateHash = true, withTuningStatic = true } = {}) {
    cancelPendingPlaybackWork();
    if (preloadState && preloadState.channelId !== channel.id) {
        clearStandbyPreload();
    }

    currentChannel = channel;
    if (updateHash) {
        syncChannelUrlHash(channel);
    }
    updateActiveStationCards();
    renderSchedule(channel);

    const initialSync = getSyncState(channel);
    if (!initialSync) {
        stopPlayback(`${formatSpokenChannelCode(channel.code)} ${channel.name} schedule unavailable.`);
        playbackStateLabel.textContent = "Schedule Unavailable";
        return;
    }

    if (!isPlaying) {
        clearStandbyPreload();
        setProgramGuideState(
            channel,
            "Airing Now \u2022 Tuner Off",
            initialSync.track,
            `${formatSpokenChannelCode(channel.code)} ${channel.name}. Airing now: ${formatTrackLabel(initialSync.track)}. Press Play to listen.`,
            150
        );
        return;
    }

    // Use prebuffered standby deck for seamless same-channel track transitions
    if (!withTuningStatic && isStandbyUsableFor(channel.id, initialSync.index)) {
        promoteStandbyDeck(channel, initialSync);
        return;
    }

    clearStandbyPreload();
    resetDeck(standbyDeck);

    isTuningOrBridging = true;
    activeTrackIndex = initialSync.index;
    hasPlayedInSession = true;
    applyDeckVolume(activeDeck);
    updateTransportButton();

    if (withTuningStatic) {
        setProgramGuideState(
            channel,
            "Tuning Stream...",
            initialSync.track,
            `${formatSpokenChannelCode(channel.code)} ${channel.name}. Tuning stream: ${formatTrackLabel(initialSync.track)}.`,
            450
        );
        startStatic(BASE_STATIC_GAIN);
    } else {
        stopStatic(0.05);
        armStallStaticTimer(channel, initialSync.track);
    }

    activeDeck.preload = "auto";
    activeDeck.src = initialSync.track.url;
    activeDeck.load();

    awaitActiveDeckMetadata(channel, initialSync, { withTuningStatic });
}

function handleActiveDeckEnded() {
    if (!currentChannel || !isPlaying) return;

    const endedIndex = activeTrackIndex;
    const sync = getSyncState(currentChannel);
    if (!sync) return;

    const remainingSec = sync.track.duration - sync.offset;
    const endedEarlyInSameSlot =
        sync.index === endedIndex &&
        (currentChannel.tracks.length > 1 || sync.offset > sync.track.duration * 0.5) &&
        remainingSec > 0.05;

    if (endedEarlyInSameSlot) {
        const silent = remainingSec <= SILENT_ROUNDING_GAP_MAX_SEC;
        bridgeUntilNextTrack(currentChannel, sync, { silent, preserveStandby: true });
        return;
    }

    tuneTo(currentChannel, { updateHash: false, withTuningStatic: false });
}

function handleActiveDeckError() {
    if (!isPlaying || !currentChannel || !activeDeck.hasAttribute("src")) return;

    cancelPendingPlaybackWork();
    clearStandbyPreload();
    consecutiveErrors += 1;

    if (consecutiveErrors > MAX_RETRIES) {
        const failedChannel = currentChannel;
        const spokenFailedCode = formatSpokenChannelCode(failedChannel.code);
        consecutiveFailedSlots += 1;

        if (consecutiveFailedSlots >= MAX_FAILED_SLOTS || failedChannel.tracks.length <= 1) {
            stopPlayback(`${spokenFailedCode} ${failedChannel.name} stream unavailable. Select another station.`);
            playbackStateLabel.textContent = "Stream Unavailable — Try Another Station";
            return;
        }

        consecutiveErrors = 0;
        const sync = getSyncState(failedChannel);
        if (!sync) {
            stopPlayback(`${spokenFailedCode} ${failedChannel.name} schedule unavailable.`);
            playbackStateLabel.textContent = "Schedule Unavailable";
            return;
        }

        bridgeUntilNextTrack(failedChannel, sync, {
            silent: true,
            preserveStandby: true,
            stateLabel: "Signal Unavailable — Standing By For Next Program...",
            announceText: `${spokenFailedCode} stream unavailable. Standing by for next program.`,
            isDeadNodeWait: true,
        });
        return;
    }

    const retryChannel = currentChannel;
    const spokenRetryCode = formatSpokenChannelCode(retryChannel.code);
    const delayMs = consecutiveErrors * 3000;
    const sync = getSyncState(retryChannel);
    isTuningOrBridging = true;
    startStatic(BRIDGE_STATIC_GAIN);

    setProgramGuideState(
        retryChannel,
        `Signal Lost — Re-Acquiring (${consecutiveErrors}/${MAX_RETRIES})...`,
        sync ? sync.track : null,
        `${spokenRetryCode} signal lost. Re-acquiring attempt ${consecutiveErrors} of ${MAX_RETRIES}.`,
        200
    );

    retryTimerId = setTimeout(() => {
        retryTimerId = null;
        if (isPlaying && currentChannel?.id === retryChannel.id) {
            tuneTo(retryChannel, { updateHash: false, withTuningStatic: true });
        }
    }, delayMs);
}

decks.forEach(deck => {
    if (!deck) return;

    deck.addEventListener("timeupdate", () => {
        if (deck === activeDeck) {
            maybePreloadNextTrack();
        }
    });

    deck.addEventListener("ended", () => {
        if (deck === activeDeck) {
            handleActiveDeckEnded();
        }
    });

    deck.addEventListener("error", () => {
        if (!deck.hasAttribute("src")) return;

        if (deck === standbyDeck) {
            if (preloadState) {
                preloadState.failed = true;
                if (preloadState.abortController) {
                    preloadState.abortController.abort();
                }
            }
            resetDeck(standbyDeck);
            return;
        }

        if (deck === activeDeck) {
            handleActiveDeckError();
        }
    });
});

playStopBtn.addEventListener("click", () => {
    if (!channels.length || !currentChannel) return;

    if (isPlaying) {
        stopPlayback("Playback stopped.");
    } else {
        startPlaybackFromGesture(currentChannel);
    }
});

if (prevStationBtn) {
    prevStationBtn.addEventListener("click", () => {
        stepChannel(-1, { scrollIntoView: true });
    });
}

if (nextStationBtn) {
    nextStationBtn.addEventListener("click", () => {
        stepChannel(1, { scrollIntoView: true });
    });
}

// --- Dial Rendering & Active Track Progress Updates ---

function setSingleSelectCurrent(btn, isCurrent) {
    if (isCurrent) {
        btn.setAttribute("aria-current", "true");
    } else {
        btn.removeAttribute("aria-current");
    }
}

function updateCategoryBarButtons() {
    categoryBar.querySelectorAll("button").forEach(btn => {
        setSingleSelectCurrent(btn, btn.dataset.filter === activeBandFilter);
    });
}

function renderCategoryBar() {
    categoryBar.replaceChildren();
    const countsByBand = new Map();
    const shortCategories = [];
    for (const ch of channels) {
        if (!countsByBand.has(ch.shortCategory)) {
            countsByBand.set(ch.shortCategory, 0);
            shortCategories.push(ch.shortCategory);
        }
        countsByBand.set(ch.shortCategory, countsByBand.get(ch.shortCategory) + 1);
    }

    const filters = ["All", ...shortCategories];
    filters.forEach(filterLabel => {
        const count = filterLabel === "All"
            ? channels.length
            : (countsByBand.get(filterLabel) || 0);
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "bracket-btn";
        btn.dataset.filter = filterLabel;
        btn.textContent = `${filterLabel} (${count})`;
        setSingleSelectCurrent(btn, filterLabel === activeBandFilter);
        btn.addEventListener("click", () => {
            if (activeBandFilter === filterLabel) return;
            activeBandFilter = filterLabel;
            updateCategoryBarButtons();
            renderChannelGroups();

            const countWord = count === 1 ? "station" : "stations";
            const announcement = filterLabel === "All"
                ? `Showing all ${count} ${countWord}.`
                : `Showing ${count} ${countWord} in ${filterLabel}.`;
            notifyScreenReader(announcement, 100);
        });
        categoryBar.appendChild(btn);
    });
}

function createStationCard(channel) {
    const article = document.createElement("article");
    article.className = "station-card";
    article.dataset.id = channel.id;

    const headingRow = document.createElement("div");
    headingRow.className = "station-heading-row";

    const heading = document.createElement("h4");
    heading.className = "station-heading";

    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "station-btn";
    btn.dataset.id = channel.id;

    const codeSpan = createChannelCodeNode(channel.code, "ch-code");

    const onAirSr = document.createElement("span");
    onAirSr.className = "sr-only station-on-air-sr";

    btn.append(codeSpan, document.createTextNode(` — ${channel.name}`), onAirSr);
    btn.addEventListener("click", () => {
        const alreadyActiveAndPlaying = isPlaying && currentChannel?.id === channel.id && !isTuningOrBridging;
        if (alreadyActiveAndPlaying) {
            return;
        }
        startPlaybackFromGesture(channel);
    });
    heading.appendChild(btn);

    const onAirBadge = document.createElement("span");
    onAirBadge.className = "station-on-air-badge";
    onAirBadge.setAttribute("aria-hidden", "true");
    onAirBadge.textContent = "\u25CF On Air";

    headingRow.append(heading, onAirBadge);

    const tagline = document.createElement("p");
    tagline.className = "station-tagline";
    tagline.textContent = channel.tagline;

    article.append(headingRow, tagline);

    cardRefsById.set(channel.id, {
        channel,
        article,
        btn,
        onAirSr,
    });

    return article;
}

function refreshAllLivePreviews() {
    updatePlayerBar();

    if (!currentChannel) return;
    const sync = getSyncState(currentChannel);
    if (!sync) return;

    // Keep Program Guide current when audio is stopped or a track boundary crosses
    if (sync.index !== displayedGuideTrackIndex) {
        renderSchedule(currentChannel);
        if (!isPlaying) {
            renderActiveTrackDetails(sync.track);
            updateMediaSessionMetadata(currentChannel, sync.track);
        }
    }
}

function renderChannelGroups() {
    channelGroups.replaceChildren();
    cardRefsById.clear();

    const grouped = new Map();
    channels.forEach(ch => {
        if (activeBandFilter !== "All" && ch.shortCategory !== activeBandFilter) return;
        if (!grouped.has(ch.category)) grouped.set(ch.category, []);
        grouped.get(ch.category).push(ch);
    });

    grouped.forEach((groupChannels, catName) => {
        const groupDiv = document.createElement("div");
        groupDiv.className = "category-group";

        const heading = document.createElement("h3");
        heading.textContent = catName;

        const dial = document.createElement("div");
        dial.className = "dial";

        groupChannels.forEach(ch => {
            dial.appendChild(createStationCard(ch));
        });

        groupDiv.append(heading, dial);
        channelGroups.appendChild(groupDiv);
    });

    updateActiveStationCards();
}

function updateActiveStationCards() {
    cardRefsById.forEach(ref => {
        const isActive = ref.channel.id === currentChannel?.id;
        const isOnAir = isActive && isPlaying;
        if (isActive) {
            ref.article.dataset.active = "true";
        } else {
            delete ref.article.dataset.active;
        }
        if (isOnAir) {
            ref.article.dataset.playing = "true";
        } else {
            delete ref.article.dataset.playing;
        }
        if (ref.onAirSr) {
            ref.onAirSr.textContent = isOnAir ? ", On Air" : "";
        }
        setSingleSelectCurrent(ref.btn, isActive);
    });
}

function resolveChannelFromHash() {
    const rawHash = window.location.hash.replace(/^#/, "").trim();
    if (!rawHash) return null;
    try {
        const decoded = decodeURIComponent(rawHash);
        return channels.find(ch => ch.id === decoded) || null;
    } catch {
        return null;
    }
}

window.addEventListener("hashchange", () => {
    const rawHash = window.location.hash.replace(/^#/, "").trim().toLowerCase();
    if (rawHash === "about") {
        openAboutDrawer({ updateHash: false });
        return;
    }
    if (aboutDrawer && aboutDrawer.open) {
        closeAboutDrawer();
    }
    if (!channels.length) return;
    const target = resolveChannelFromHash();
    if (target && target.id !== currentChannel?.id) {
        consecutiveErrors = 0;
        consecutiveFailedSlots = 0;
        tuneTo(target, { updateHash: false });
    }
});

function checkLivePlaybackDrift(reason = "wake") {
    if (!isPlaying || !currentChannel) return;

    if (reason === "online" && (isWaitingOnDeadNode || retryTimerId !== null)) {
        consecutiveErrors = 0;
        tuneTo(currentChannel, { updateHash: false, withTuningStatic: false });
        return;
    }

    if (isTuningOrBridging && gapBridgeTimerId !== null) {
        const bridgeSync = getSyncState(currentChannel);
        if (bridgeSync && bridgeSync.index !== activeTrackIndex) {
            tuneTo(currentChannel, { updateHash: false, withTuningStatic: false });
        }
        return;
    }

    if (isTuningOrBridging || !activeDeck) return;

    const sync = getSyncState(currentChannel);
    if (!sync) return;

    const trackChanged = sync.index !== activeTrackIndex;
    const driftSec = Math.abs((activeDeck.currentTime || 0) - sync.offset);
    const isStalledPaused = Boolean(activeDeck.paused && !activeDeck.ended);

    if (!trackChanged && driftSec <= WAKE_RESYNC_DRIFT_SEC && !isStalledPaused) {
        return;
    }

    if (!trackChanged && !isStalledPaused && activeDeck.readyState >= 1 && !activeDeck.error) {
        if (isNearOrPastMediaEnd(activeDeck, sync.offset)) {
            bridgeUntilNextTrack(currentChannel, sync, { silent: false, preserveStandby: true });
            return;
        }
        try {
            activeDeck.currentTime = Math.max(0, sync.offset);
            renderSchedule(currentChannel);
            maybePreloadNextTrack();
            return;
        } catch {
            // Fall through to full re-tune if direct seek fails
        }
    }

    tuneTo(currentChannel, { updateHash: false, withTuningStatic: false });
}

function stopLivePreviewTicker() {
    if (liveTickerId !== null) {
        clearInterval(liveTickerId);
        liveTickerId = null;
    }
}

function startLivePreviewTicker() {
    if (!channels.length || document.hidden || liveTickerId !== null) {
        return;
    }
    liveTickerId = window.setInterval(refreshAllLivePreviews, 1000);
}

document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
        stopLivePreviewTicker();
    } else if (channels.length > 0) {
        refreshAllLivePreviews();
        startLivePreviewTicker();
        checkLivePlaybackDrift("visibilitychange");
    }
});

window.addEventListener("pageshow", () => {
    if (channels.length > 0) {
        refreshAllLivePreviews();
        startLivePreviewTicker();
        checkLivePlaybackDrift("pageshow");
    }
});

window.addEventListener("online", () => {
    if (channels.length > 0) {
        refreshAllLivePreviews();
        checkLivePlaybackDrift("online");
    }
});

// --- Initialization ---

async function init() {
    initTheme();
    initVolumeControls();
    initResponsiveDrawer();
    initShareButton();
    initAboutDrawer();
    initMediaSession();
    updateTransportButton();

    const shouldOpenAbout =
        window.location && window.location.hash.replace(/^#/, "").trim().toLowerCase() === "about";

    try {
        const fetchOptions = { cache: "no-cache" };
        if (typeof AbortSignal !== "undefined" && typeof AbortSignal.timeout === "function") {
            fetchOptions.signal = AbortSignal.timeout(15000);
        }
        const res = await fetch("channels.json", fetchOptions);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);

        const serverDate = res.headers.get("Date");
        const parsedServerMs = serverDate ? new Date(serverDate).getTime() : NaN;
        if (Number.isFinite(parsedServerMs)) {
            clockOffsetMs = parsedServerMs - Date.now();
        }

        const data = await res.json();
        const validChannels = normalizeManifest(data);
        if (!validChannels.length) {
            throw new Error("Manifest is empty or malformed.");
        }

        channels = validChannels;
        currentChannel = resolveChannelFromHash() || channels[0];
        if (shouldOpenAbout) {
            openAboutDrawer({ updateHash: false });
        } else {
            syncChannelUrlHash(currentChannel);
        }

        renderCategoryBar();
        renderChannelGroups();

        const initialSync = getSyncState(currentChannel);
        setProgramGuideState(
            currentChannel,
            "Airing Now \u2022 Tuner Off",
            initialSync ? initialSync.track : null,
            null
        );
        renderSchedule(currentChannel);
        updatePlayerBar();

        stopLivePreviewTicker();
        startLivePreviewTicker();
    } catch (err) {
        console.error("Failed to load channels.json:", err);
        playStopBtn.disabled = true;
        if (prevStationBtn) prevStationBtn.disabled = true;
        if (nextStationBtn) nextStationBtn.disabled = true;
        guideStationTitle.textContent = "Station Guide Unavailable";
        guideStationPromo.textContent = "Unable to load broadcast manifest. Please refresh shortly.";
        playbackStateLabel.textContent = "Offline";
        activeTrackTitle.textContent = "Station guide unavailable — please refresh later.";
        notifyScreenReader("Station guide unavailable — please refresh later.", 200);
    }
}

init();
})();
