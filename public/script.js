const player = document.getElementById("player");
const powerBtn = document.getElementById("power-btn");
const categoryBar = document.getElementById("category-bar");
const channelList = document.getElementById("channel-list");
const nowPlaying = document.getElementById("now-playing");
const srAnnouncer = document.getElementById("sr-announcer");
const scheduleList = document.getElementById("schedule-list");

let channels = [];
let currentChannel = null;
let activeTrackIndex = -1;
let activeCategory = "All";
let isPoweredOn = false;
let clockOffsetMs = 0;
let consecutiveErrors = 0;

let tuneAbortController = null;
let staticStopTimerId = null;
let retryTimerId = null;
let gapBridgeTimerId = null;
let announceTimerId = null;

const MAX_RETRIES = 3;
const MIN_REMAINING_PLAY_SEC = 0.5;
const MIN_GAIN_FLOOR = 0.0001;

// --- Security & Normalization Helpers ---

function isSafeArchiveUrl(rawUrl) {
    if (typeof rawUrl !== "string" || !rawUrl) return false;
    try {
        const parsed = new URL(rawUrl);
        return (
            parsed.protocol === "https:" &&
            (parsed.hostname === "archive.org" || parsed.hostname.endsWith(".archive.org"))
        );
    } catch {
        return false;
    }
}

function normalizeManifest(rawChannels) {
    if (!Array.isArray(rawChannels)) return [];

    const normalized = [];
    for (const rawCh of rawChannels) {
        if (!rawCh || typeof rawCh !== "object") continue;
        const id = String(rawCh.id || "").trim();
        const name = String(rawCh.name || "").trim();
        if (!id || !name || !Array.isArray(rawCh.tracks)) continue;

        const validTracks = rawCh.tracks
            .filter(t => (
                t &&
                typeof t === "object" &&
                Number.isFinite(Number(t.duration)) &&
                Number(t.duration) > 0 &&
                isSafeArchiveUrl(t.url)
            ))
            .map(t => ({
                title: String(t.title || "Untitled").trim() || "Untitled",
                creator: String(t.creator || "Unknown").trim() || "Unknown",
                url: t.url,
                source: isSafeArchiveUrl(t.source) ? t.source : "",
                duration: Number(t.duration),
            }));

        const totalDuration = validTracks.reduce((sum, t) => sum + t.duration, 0);
        if (!validTracks.length || totalDuration <= 0) continue;

        normalized.push({
            id,
            name,
            category: String(rawCh.category || "General").trim() || "General",
            totalDuration,
            tracks: validTracks,
        });
    }
    return normalized;
}

// --- Screen-Reader Polite Announcements ---

function announcePolite(message, delayMs = 200) {
    if (!srAnnouncer) return;
    if (announceTimerId !== null) {
        clearTimeout(announceTimerId);
    }
    announceTimerId = setTimeout(() => {
        announceTimerId = null;
        srAnnouncer.textContent = message;
    }, delayMs);
}

function setStatusMessage(message, announceDelayMs = 200) {
    nowPlaying.replaceChildren(document.createTextNode(message));
    announcePolite(message, announceDelayMs);
}

// --- Web Audio API Tuning Static ---

let audioCtx = null;
let noiseBuffer = null;
let activeStatic = null;

function initAudioContext() {
    if (!audioCtx) {
        const AudioContextClass = window.AudioContext || window.webkitAudioContext;
        audioCtx = new AudioContextClass();

        // Generate a 2-second loopable white-noise buffer once
        const bufferSize = audioCtx.sampleRate * 2;
        noiseBuffer = audioCtx.createBuffer(1, bufferSize, audioCtx.sampleRate);
        const data = noiseBuffer.getChannelData(0);
        for (let i = 0; i < bufferSize; i++) {
            data[i] = Math.random() * 2 - 1;
        }
    }
    if (audioCtx.state === "suspended") {
        audioCtx.resume();
    }
}

function startStatic(volume = 0.08) {
    initAudioContext();
    stopStatic(0.02); // Clean up any existing burst

    const safeVolume = Math.max(Number(volume) || 0, MIN_GAIN_FLOOR);

    const source = audioCtx.createBufferSource();
    source.buffer = noiseBuffer;
    source.loop = true;

    // Bandpass filter shapes raw white noise into radio-band static
    const filter = audioCtx.createBiquadFilter();
    filter.type = "bandpass";
    filter.frequency.value = 1400; // Center frequency (Hz)
    filter.Q.value = 0.7;

    const gain = audioCtx.createGain();
    gain.gain.setValueAtTime(MIN_GAIN_FLOOR, audioCtx.currentTime);
    gain.gain.exponentialRampToValueAtTime(safeVolume, audioCtx.currentTime + 0.05);

    source.connect(filter).connect(gain).connect(audioCtx.destination);
    source.start();

    activeStatic = { source, gain };
}

function stopStatic(fadeSec = 0.15) {
    if (!activeStatic || !audioCtx) return;
    const { source, gain } = activeStatic;
    activeStatic = null;

    const now = audioCtx.currentTime;
    gain.gain.cancelScheduledValues(now);
    gain.gain.setValueAtTime(Math.max(gain.gain.value, MIN_GAIN_FLOOR), now);
    gain.gain.exponentialRampToValueAtTime(MIN_GAIN_FLOOR, now + fadeSec);
    source.stop(now + fadeSec + 0.02);
}

// --- Playback Lifecycle & Sync Helpers ---

function cancelPendingPlaybackWork() {
    if (tuneAbortController) {
        tuneAbortController.abort();
        tuneAbortController = null;
    }
    if (staticStopTimerId !== null) {
        clearTimeout(staticStopTimerId);
        staticStopTimerId = null;
    }
    if (retryTimerId !== null) {
        clearTimeout(retryTimerId);
        retryTimerId = null;
    }
    if (gapBridgeTimerId !== null) {
        clearTimeout(gapBridgeTimerId);
        gapBridgeTimerId = null;
    }
}

function clearMediaElement() {
    player.pause();
    if (player.hasAttribute("src")) {
        player.removeAttribute("src");
        player.load();
    }
}

function stopPlayback(statusMessage = null) {
    cancelPendingPlaybackWork();
    activeTrackIndex = -1;
    stopStatic(0.05);
    clearMediaElement();
    if (statusMessage !== null) {
        setStatusMessage(statusMessage);
    }
}

// Deterministic sync using server-adjusted time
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

function formatClock(ms) {
    return new Date(ms).toLocaleTimeString([], {
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
    });
}

function formatTrackLabel(track) {
    return track.creator && track.creator !== "Unknown"
        ? `${track.title} — ${track.creator}`
        : track.title;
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

function renderNowPlayingTrack(channel, statusLabel, track, announceDelayMs = 200) {
    const fullText = `[${channel.name}] ${statusLabel}: ${formatTrackLabel(track)}`;
    const textEl = document.createElement("span");
    textEl.textContent = fullText;

    const nodes = [textEl];
    const sourceLink = createSourceLink(track);
    if (sourceLink) {
        nodes.push(sourceLink);
    }

    nowPlaying.replaceChildren(...nodes);
    announcePolite(fullText, announceDelayMs);
}

// Calculate and render the next 3 tracks with exact local start times
function renderSchedule(channel) {
    scheduleList.replaceChildren();
    const sync = getSyncState(channel);
    if (!sync) return;

    const { index, track, offset, nowMs } = sync;
    const count = Math.min(3, channel.tracks.length - 1);

    if (count <= 0) {
        const li = document.createElement("li");
        li.textContent = "Continuous single-track loop.";
        scheduleList.appendChild(li);
        return;
    }

    let nextStartMs = nowMs + (track.duration - offset) * 1000;

    for (let step = 1; step <= count; step++) {
        const nextTrack = channel.tracks[(index + step) % channel.tracks.length];
        const li = document.createElement("li");

        const timeEl = document.createElement("time");
        timeEl.dateTime = new Date(nextStartMs).toISOString();
        timeEl.textContent = formatClock(nextStartMs);

        const titleEl = document.createElement("span");
        titleEl.textContent = formatTrackLabel(nextTrack);

        li.append(timeEl, titleEl);

        const sourceLink = createSourceLink(nextTrack);
        if (sourceLink) {
            li.appendChild(sourceLink);
        }

        scheduleList.appendChild(li);
        nextStartMs += nextTrack.duration * 1000;
    }
}

/**
 * Bridges any short gap when an MP3 finishes decoding slightly earlier than
 * Archive.org's metadata length, preventing 1-second replay/static loops.
 */
function bridgeUntilNextTrack(channel, sync) {
    cancelPendingPlaybackWork();
    clearMediaElement();

    const remainingSec = Math.max(0, sync.track.duration - sync.offset);
    const waitMs = Math.ceil(remainingSec * 1000) + 60;
    const nextTrack = channel.tracks[(sync.index + 1) % channel.tracks.length];

    startStatic(0.035);
    setStatusMessage(
        `[${channel.name}] Standing by for ${formatTrackLabel(nextTrack)}...`,
        300
    );

    gapBridgeTimerId = setTimeout(() => {
        gapBridgeTimerId = null;
        if (isPoweredOn && currentChannel?.id === channel.id) {
            tuneTo(channel);
        }
    }, waitMs);
}

function tuneTo(channel) {
    cancelPendingPlaybackWork();
    currentChannel = channel;
    updateButtons();
    renderSchedule(channel);

    if (!isPoweredOn) {
        setStatusMessage(`[${channel.name}] Ready — press "Tune In" to listen.`);
        return;
    }

    const initialSync = getSyncState(channel);
    if (!initialSync) {
        stopPlayback(`[${channel.name}] Schedule unavailable.`);
        return;
    }

    activeTrackIndex = initialSync.index;
    // Delay screen-reader announcement slightly so fast loads only announce "Now Playing"
    renderNowPlayingTrack(channel, "Loading", initialSync.track, 450);

    // Start tuning static while the new stream buffers
    startStatic();

    tuneAbortController = new AbortController();
    const { signal } = tuneAbortController;

    player.src = initialSync.track.url;
    player.load();

    player.addEventListener(
        "loadedmetadata",
        () => {
            if (signal.aborted || !isPoweredOn || currentChannel?.id !== channel.id) {
                return;
            }
            tuneAbortController = null;
            consecutiveErrors = 0;

            // Recompute wall-clock sync after network/Range buffering completes
            const freshSync = getSyncState(channel);
            if (!freshSync) return;

            // If the schedule crossed into the next track while buffering, retune cleanly
            if (freshSync.index !== initialSync.index) {
                tuneTo(channel);
                return;
            }

            const mediaDuration = player.duration;
            if (
                Number.isFinite(mediaDuration) &&
                mediaDuration > 0 &&
                freshSync.offset >= mediaDuration - MIN_REMAINING_PLAY_SEC
            ) {
                // Decoded MP3 is shorter than metadata length at current wall-clock offset
                bridgeUntilNextTrack(channel, freshSync);
                return;
            }

            player.currentTime = Math.max(0, freshSync.offset);
            renderSchedule(channel);

            player.play()
                .then(() => {
                    if (signal.aborted || !isPoweredOn) return;
                    // Keep static for ~180ms so fast-cached switches still feel tactile
                    staticStopTimerId = setTimeout(() => {
                        staticStopTimerId = null;
                        stopStatic(0.15);
                    }, 180);
                    renderNowPlayingTrack(channel, "Now Playing", freshSync.track, 120);
                })
                .catch(err => {
                    if (signal.aborted) return;
                    stopStatic(0.05);
                    console.warn("Playback blocked:", err);
                    setStatusMessage("Playback blocked by browser — click Tune In again.");
                });
        },
        { once: true, signal }
    );
}

// Re-sync and refresh schedule when a track finishes
player.addEventListener("ended", () => {
    if (!currentChannel || !isPoweredOn) return;

    const endedIndex = activeTrackIndex;
    const sync = getSyncState(currentChannel);
    if (!sync) return;

    const remainingSec = sync.track.duration - sync.offset;
    const endedEarlyInSameSlot =
        sync.index === endedIndex &&
        (currentChannel.tracks.length > 1 || sync.offset > sync.track.duration * 0.5) &&
        remainingSec > 0.05;

    if (endedEarlyInSameSlot) {
        bridgeUntilNextTrack(currentChannel, sync);
        return;
    }

    tuneTo(currentChannel);
});

// Capped backoff on Archive.org stream errors
player.addEventListener("error", () => {
    if (!isPoweredOn || !currentChannel || !player.hasAttribute("src")) return;

    cancelPendingPlaybackWork();
    consecutiveErrors += 1;

    if (consecutiveErrors > MAX_RETRIES) {
        stopPlayback(`[${currentChannel.name}] Stream unavailable. Try another channel.`);
        return;
    }

    const retryChannel = currentChannel;
    const delayMs = consecutiveErrors * 3000;
    setStatusMessage(
        `[${retryChannel.name}] Signal lost — re-acquiring (${consecutiveErrors}/${MAX_RETRIES})...`
    );

    retryTimerId = setTimeout(() => {
        retryTimerId = null;
        if (isPoweredOn && currentChannel?.id === retryChannel.id) {
            tuneTo(retryChannel);
        }
    }, delayMs);
});

powerBtn.addEventListener("click", () => {
    if (!channels.length) return;

    isPoweredOn = !isPoweredOn;
    powerBtn.setAttribute("aria-pressed", String(isPoweredOn));
    powerBtn.textContent = isPoweredOn ? "Power Off (Live)" : "Tune In (Audio Off)";

    if (isPoweredOn && currentChannel) {
        consecutiveErrors = 0;
        tuneTo(currentChannel);
    } else {
        stopPlayback("Radio powered off.");
    }
});

function setSingleSelectCurrent(btn, isCurrent) {
    if (isCurrent) {
        btn.setAttribute("aria-current", "true");
    } else {
        btn.removeAttribute("aria-current");
    }
}

function renderCategoryBar() {
    categoryBar.replaceChildren();
    const categories = ["All", ...new Set(channels.map(ch => ch.category))];

    categories.forEach(cat => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.textContent = cat;
        setSingleSelectCurrent(btn, cat === activeCategory);
        btn.addEventListener("click", () => {
            if (activeCategory === cat) return;
            activeCategory = cat;
            renderCategoryBar();
            renderChannelGroups();
        });
        categoryBar.appendChild(btn);
    });
}

function renderChannelGroups() {
    channelList.replaceChildren();
    const grouped = new Map();

    channels.forEach(ch => {
        if (activeCategory !== "All" && ch.category !== activeCategory) return;
        if (!grouped.has(ch.category)) grouped.set(ch.category, []);
        grouped.get(ch.category).push(ch);
    });

    grouped.forEach((groupChannels, catName) => {
        const section = document.createElement("section");
        section.className = "category-group";

        const heading = document.createElement("h2");
        heading.textContent = catName;

        const dial = document.createElement("div");
        dial.className = "dial";

        groupChannels.forEach(ch => {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.textContent = ch.name;
            btn.dataset.id = ch.id;
            btn.addEventListener("click", () => {
                consecutiveErrors = 0;
                tuneTo(ch);
            });
            dial.appendChild(btn);
        });

        section.append(heading, dial);
        channelList.appendChild(section);
    });

    updateButtons();
}

function updateButtons() {
    document.querySelectorAll("#channel-list button").forEach(btn => {
        setSingleSelectCurrent(btn, btn.dataset.id === currentChannel?.id);
    });
}

async function init() {
    try {
        const res = await fetch("channels.json", { cache: "no-store" });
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
        currentChannel = channels[0];
        renderCategoryBar();
        renderChannelGroups();
        renderSchedule(currentChannel);
    } catch (err) {
        console.error("Failed to load channels.json:", err);
        powerBtn.disabled = true;
        setStatusMessage("Station guide unavailable — please refresh later.");
    }
}

init();
