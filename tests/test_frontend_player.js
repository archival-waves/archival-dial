// Portable zero-dependency frontend player test suite (runs under Node.js or WebKit JSC)

const isNode = typeof process !== "undefined" && Boolean(process.versions && process.versions.node);
const logLine = (...args) => {
  if (typeof print === "function" && !isNode) {
    print(args.join(" "));
  } else {
    console.log(...args);
  }
};
const failAndExit = err => {
  logLine("FRONTEND TEST FAILURE:", err && err.stack ? err.stack : String(err));
  if (isNode) {
    process.exit(1);
  } else if (typeof quit === "function") {
    quit(1);
  }
  throw err;
};

let scriptPath = "public/script.js";
if (isNode) {
  const path = require("node:path");
  scriptPath = path.resolve(__dirname, "..", "public", "script.js");
} else if (typeof arguments !== "undefined" && arguments[0]) {
  scriptPath = arguments[0];
}

function assertEqual(actual, expected, msg = "") {
  if (actual !== expected) {
    throw new Error(
      `Assertion failed (${msg}): expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`
    );
  }
}

function assertTrue(cond, msg = "") {
  if (!cond) {
    throw new Error(`Assertion failed (${msg}): expected truthy, got ${JSON.stringify(cond)}`);
  }
}

// Controlled timer queue for deterministic timer verification
let timerSeq = 1;
const timers = new Map();
globalThis.setTimeout = (fn, ms = 0) => {
  const id = timerSeq++;
  timers.set(id, { fn, ms });
  return id;
};
globalThis.clearTimeout = id => {
  timers.delete(id);
};
globalThis.setInterval = () => timerSeq++;
globalThis.clearInterval = () => {};

function flushTimersUpTo(maxMs) {
  for (const [id, entry] of [...timers.entries()]) {
    if (entry.ms <= maxMs) {
      timers.delete(id);
      entry.fn();
    }
  }
}

if (typeof globalThis.AbortController === "undefined") {
  class FakeAbortSignal {
    constructor() {
      this.aborted = false;
      this._cbs = [];
    }
    addEventListener(type, fn) {
      if (type === "abort" && !this.aborted) this._cbs.push(fn);
    }
  }
  globalThis.AbortController = class FakeAbortController {
    constructor() {
      this.signal = new FakeAbortSignal();
    }
    abort() {
      if (this.signal.aborted) return;
      this.signal.aborted = true;
      for (const fn of this.signal._cbs) fn();
      this.signal._cbs = [];
    }
  };
  globalThis.AbortSignal = { timeout: () => new FakeAbortSignal() };
}

if (typeof globalThis.URL === "undefined") {
  globalThis.URL = class PolyfillURL {
    constructor(raw) {
      const m = String(raw).match(/^([a-zA-Z][a-zA-Z0-9+.-]*:)\/\/(?:([^:@/?#]+)(?::([^@/?#]*))?@)?([^/?#:]+)(\/[^?#]*)?/);
      if (!m) throw new TypeError("Invalid URL");
      this.protocol = m[1].toLowerCase();
      this.username = m[2] || "";
      this.password = m[3] || "";
      this.hostname = m[4].toLowerCase();
      const rawSegments = (m[5] || "/").split("/");
      const resolved = [];
      for (const seg of rawSegments) {
        const low = seg.toLowerCase();
        if (seg === "" || low === "." || low === "%2e") continue;
        if (low === ".." || low === "%2e%2e" || low === ".%2e" || low === "%2e.") resolved.pop();
        else resolved.push(seg);
      }
      const trailingSlash = (m[5] || "/").endsWith("/") ? "/" : "";
      this.pathname = "/" + resolved.join("/") + (resolved.length && trailingSlash ? "/" : "");
    }
  };
}

if (!isNode) {
  globalThis.console = {
    log: (...a) => logLine(...a),
    warn: (...a) => logLine("WARN:", ...a),
    error: (...a) => logLine("ERR:", ...a),
  };
}

class FakeEventTarget {
  constructor() {
    this._listeners = new Map();
  }
  addEventListener(type, fn, opts = {}) {
    if (opts && opts.signal) {
      if (opts.signal.aborted) return;
      opts.signal.addEventListener("abort", () => this.removeEventListener(type, fn), { once: true });
    }
    if (!this._listeners.has(type)) this._listeners.set(type, []);
    this._listeners.get(type).push({ fn, once: Boolean(opts && opts.once) });
  }
  removeEventListener(type, fn) {
    const arr = this._listeners.get(type);
    if (!arr) return;
    this._listeners.set(type, arr.filter(e => e.fn !== fn));
  }
  dispatchEvent(type, event = {}) {
    const arr = [...(this._listeners.get(type) || [])];
    for (const entry of arr) {
      if (entry.once) this.removeEventListener(type, entry.fn);
      entry.fn(event);
    }
  }
}

class FakeElement extends FakeEventTarget {
  constructor(tagName = "div", id = "") {
    super();
    this.tagName = tagName.toUpperCase();
    this.id = id;
    this.dataset = {};
    this.attributes = new Map();
    this.children = [];
    this.textContent = "";
    this.className = "";
    this.value = "";
    this.checked = false;
    this.disabled = false;
    this.open = true;
    this.hidden = false;
    this.parentNode = null;
    this.scrollIntoViewCalls = [];
  }
  setAttribute(k, v) { this.attributes.set(k, String(v)); }
  getAttribute(k) { return this.attributes.has(k) ? this.attributes.get(k) : null; }
  hasAttribute(k) { return this.attributes.has(k); }
  removeAttribute(k) { this.attributes.delete(k); }
  appendChild(child) {
    if (child.parentNode) child.parentNode.children = child.parentNode.children.filter(c => c !== child);
    child.parentNode = this;
    this.children.push(child);
    return child;
  }
  append(...nodes) {
    for (const n of nodes) {
      if (typeof n === "string") {
        const t = new FakeElement("#text");
        t.textContent = n;
        this.appendChild(t);
      } else if (n) {
        this.appendChild(n);
      }
    }
  }
  replaceChildren(...nodes) {
    this.children = [];
    this.append(...nodes);
  }
  insertBefore(node, ref) {
    if (node.parentNode) node.parentNode.children = node.parentNode.children.filter(c => c !== node);
    node.parentNode = this;
    const idx = this.children.indexOf(ref);
    if (idx >= 0) this.children.splice(idx, 0, node);
    else this.children.push(node);
    return node;
  }
  get firstElementChild() { return this.children[0] || null; }
  get lastElementChild() { return this.children[this.children.length - 1] || null; }
  contains(el) { return el === this || this.children.some(c => c.contains && c.contains(el)); }
  querySelector() { return new FakeElement("summary"); }
  querySelectorAll() { return this.children.filter(c => c.tagName === "BUTTON"); }
  focus() {}
  scrollIntoView(opts) {
    this.scrollIntoViewCalls.push(opts);
  }
}

class FakeAudioElement extends FakeElement {
  constructor(id) {
    super("audio", id);
    this.preload = "none";
    this.autoplay = false;
    this.muted = false;
    this.volume = 1;
    this.currentTime = 0;
    this.duration = NaN;
    this.readyState = 0;
    this.paused = true;
    this.error = null;
    this.playCalls = 0;
  }
  get src() { return this.getAttribute("src") || ""; }
  set src(val) {
    this.setAttribute("src", val);
    this.readyState = 0;
    this.currentTime = 0;
  }
  load() {
    if (!this.hasAttribute("src")) {
      this.readyState = 0;
      this.duration = NaN;
      this.currentTime = 0;
    }
  }
  play() {
    this.playCalls += 1;
    if (!this.hasAttribute("src")) {
      this.paused = true;
      return Promise.reject(new Error("NotSupportedError"));
    }
    this.paused = false;
    return Promise.resolve();
  }
  pause() { this.paused = true; }
}

let staticStartCalls = 0;
let lastAudioCtx = null;
class FakeAudioContext {
  constructor() {
    this.sampleRate = 8000;
    this.currentTime = 0;
    this.state = "running";
    this.destination = {};
    this.suspendCalls = 0;
    lastAudioCtx = this;
  }
  resume() {
    this.state = "running";
    return Promise.resolve();
  }
  suspend() {
    this.suspendCalls += 1;
    this.state = "suspended";
    return Promise.resolve();
  }
  createBuffer(_, len) { return { getChannelData: () => new Float32Array(len) }; }
  createBufferSource() {
    return {
      connect: () => ({ connect: () => ({ connect: () => {} }) }),
      start: () => { staticStartCalls += 1; },
      stop: () => {},
    };
  }
  createBiquadFilter() { return { frequency: {}, Q: {}, connect: () => ({ connect: () => {} }) }; }
  createGain() {
    return {
      gain: { value: 0.05, setValueAtTime() {}, exponentialRampToValueAtTime() {}, cancelScheduledValues() {} },
      connect: () => {},
    };
  }
}

const elementsById = new Map();
function reg(id, el) {
  el.id = id;
  elementsById.set(id, el);
  return el;
}

const mockDeckA = reg("deck-a", new FakeAudioElement("deck-a"));
const mockDeckB = reg("deck-b", new FakeAudioElement("deck-b"));
reg("play-stop-btn", new FakeElement("button"));
reg("play-stop-icon", new FakeElement("span"));
reg("play-stop-label", new FakeElement("span"));
const mockPrevStationBtn = reg("prev-station-btn", new FakeElement("button"));
const mockNextStationBtn = reg("next-station-btn", new FakeElement("button"));
const mockPlayerBar = reg("player-bar", new FakeElement("section"));
const mockPlayerProgress = reg("player-progress", new FakeElement("div"));
const mockPlayerProgressFill = reg("player-progress-fill", new FakeElement("rect"));
const mockPlayerStatusText = reg("player-status-text", new FakeElement("span"));
const mockPlayerTrackInfo = reg("player-track-info", new FakeElement("span"));
const mockPlayerTime = reg("player-time", new FakeElement("span"));
reg("mute-btn", new FakeElement("button"));
reg("volume-box", new FakeElement("div"));
reg("volume-slider", new FakeElement("input"));
reg("volume-readout", new FakeElement("output"));
const mockThemeBtn = reg("theme-btn", new FakeElement("button"));
reg("theme-current-label", new FakeElement("span"));
const mockThemeMenu = reg("theme-menu", new FakeElement("div"));
const boxMain = reg("main-content", new FakeElement("main"));
const boxBands = reg("bands-region", new FakeElement("div"));
const mockCategoryBar = reg("category-bar", new FakeElement("div"));
reg("channel-groups", new FakeElement("div"));
const boxGuide = reg("program-guide", new FakeElement("section"));
boxMain.append(boxBands, reg("channel-list", new FakeElement("section")), boxGuide);
reg("guide-station-title", new FakeElement("h3"));
reg("guide-station-promo", new FakeElement("p"));
const mockShareBtn = reg("share-station-btn", new FakeElement("button"));
reg("playback-state-label", new FakeElement("h4"));
reg("active-track-title", new FakeElement("div"));
reg("active-track-meta", new FakeElement("div"));
reg("up-next-details", new FakeElement("details"));
reg("schedule-list", new FakeElement("ol"));
const mockHistoryCount = reg("recently-aired-count", new FakeElement("span"));
const mockHistoryList = reg("recently-aired-list", new FakeElement("ol"));
const mockSrAnnouncer = reg("sr-announcer", new FakeElement("div"));

const volSegs = Array.from({ length: 10 }, () => new FakeElement("span"));
const mockThemeRadios = ["dark", "light", "system"].map(v => {
  const r = new FakeElement("input");
  r.value = v;
  r.checked = v === "dark";
  mockThemeMenu.appendChild(r);
  return r;
});

const RealDate = Date;
let fakeNowMs = 1_000_050_000;
function FakeDate(...args) {
  return args.length ? new RealDate(...args) : new RealDate(fakeNowMs);
}
FakeDate.now = () => fakeNowMs;
globalThis.Date = FakeDate;

// Include unsafe/tampered tracks in raw manifest to verify client-side security filtering!
const manifest = [
  {
    id: "ch_one",
    code: "CH 01",
    name: "Front Row Live",
    category: "Live Stages",
    shortCategory: "Live",
    tagline: "Live shows",
    description: "Live promo",
    playbackMode: "sequential",
    tracks: [
      {
        title: "Song Alpha",
        creator: "Band One",
        identifier: "item_1",
        url: "https://archive.org/download/item_1/01%20-%20alpha%20%28live%29.mp3",
        source: "https://archive.org/details/item_1",
        duration: 100,
      },
      {
        title: "Song Beta",
        creator: "Band One",
        identifier: "item_1",
        url: "https://archive.org/download/item_1/beta.mp3",
        source: "https://archive.org/details/item_1",
        duration: 100,
      },
      {
        title: "Encoded Traversal Attack",
        creator: "Attacker",
        identifier: "bad_1",
        url: "https://archive.org/download/item_1/%2e%2e/details/secret.mp3",
        source: "https://archive.org/details/item_1",
        duration: 100,
      },
      {
        title: "Double Encoded Traversal Attack",
        creator: "Attacker",
        identifier: "bad_2",
        url: "https://archive.org/download/item_1/%252e%252e/secret.mp3",
        source: "https://archive.org/details/item_1",
        duration: 100,
      },
      {
        title: "Raw DotDot Traversal Attack",
        creator: "Attacker",
        identifier: "bad_3",
        url: "https://archive.org/download/item_1/../download/other.mp3",
        source: "https://archive.org/details/item_1",
        duration: 100,
      },
    ],
  },
  {
    id: "ch_two",
    code: "CH 02",
    name: "Noir Mystery",
    category: "Old Time Radio",
    shortCategory: "OTR",
    tagline: "Noir shows",
    description: "Noir promo",
    playbackMode: "shuffled",
    tracks: [
      {
        title: "Mystery Episode 1",
        creator: "Unknown",
        identifier: "item_2",
        url: "https://archive.org/download/item_2/ep1.mp3",
        source: "https://archive.org/details/item_2",
        duration: 200,
      },
    ],
  },
];

const mediaSessionHandlers = new Map();
const mediaSession = {
  metadata: null,
  playbackState: "none",
  setActionHandler(action, fn) { mediaSessionHandlers.set(action, fn); },
};
class FakeMediaMetadata {
  constructor(init) { Object.assign(this, init); }
}
globalThis.MediaMetadata = FakeMediaMetadata;
// Intentionally omit showPopover to exercise accessible legacy fallback popover logic too!
globalThis.HTMLElement = { prototype: {} };

const storageMap = new Map([["archiveDial.volume", "65"]]);
const docTarget = new FakeEventTarget();
const winTarget = new FakeEventTarget();

let lastCopiedText = "";
Object.defineProperty(globalThis, "navigator", {
  value: {
    mediaSession,
    clipboard: {
      writeText: text => {
        lastCopiedText = String(text);
        return Promise.resolve();
      },
    },
  },
  configurable: true,
  writable: true,
});

globalThis.document = {
  hidden: false,
  activeElement: null,
  documentElement: { dataset: {} },
  getElementById: id => elementsById.get(id) || null,
  querySelectorAll: sel => {
    if (sel.includes("vol-seg")) return volSegs;
    if (sel.includes("theme-mode")) return mockThemeRadios;
    return [];
  },
  createElement: tag => new FakeElement(tag),
  createElementNS: (_, tag) => new FakeElement(tag),
  createTextNode: txt => { const e = new FakeElement("#text"); e.textContent = txt; return e; },
  addEventListener: (...a) => docTarget.addEventListener(...a),
};

globalThis.fetch = () => Promise.resolve({
  ok: true,
  status: 200,
  headers: { get: () => null },
  json: () => Promise.resolve(manifest),
});

globalThis.window = globalThis;
globalThis.window.AudioContext = FakeAudioContext;
globalThis.window.localStorage = {
  getItem: k => (storageMap.has(k) ? storageMap.get(k) : null),
  setItem: (k, v) => { storageMap.set(k, String(v)); },
};
globalThis.window.location = { hash: "" };
globalThis.window.history = { replaceState: (_s, _t, h) => { globalThis.window.location.hash = h; } };
globalThis.window.matchMedia = () => ({ matches: false, addEventListener() {} });
globalThis.window.requestAnimationFrame = fn => fn();
globalThis.window.addEventListener = (...a) => winTarget.addEventListener(...a);

if (isNode) {
  const fs = require("node:fs");
  const vm = require("node:vm");
  vm.runInThisContext(fs.readFileSync(scriptPath, "utf8"), { filename: scriptPath });
} else {
  load(scriptPath);
}

const settleMicrotasks = async (ticks = 6) => {
  for (let i = 0; i < ticks; i++) {
    await Promise.resolve();
  }
};

(async () => {
  await settleMicrotasks(8);

  // 1. Strict IIFE isolation & legacy localStorage fallback
  assertEqual(typeof globalThis.tuneTo, "undefined", "IIFE prevents leaking globals");
  assertEqual(typeof globalThis.channels, "undefined", "IIFE prevents leaking state");
  assertEqual(elementsById.get("volume-readout").textContent, "65%", "migrated legacy archiveDial.volume");

  // 2. Security filtering stripped all 3 traversal tracks (leaving 200s total loop, not 500s)
  // At fakeNowMs = 1_000_050_000 (1000050s): 1000050 % 200 = 50s (Song Alpha); if 500s, 1000050 % 500 = 50s,
  // check schedule list length = 1 upcoming row (Song Beta only, traversal tracks rejected!)
  assertEqual(elementsById.get("schedule-list").children.length, 1, "all 3 traversal tracks rejected");

  // 2b. Sticky bottom player bar stays at 0% until playback starts, with spoken Channel codes
  assertEqual(mockPlayerStatusText.textContent, "Tuner Off", "player bar starts in Tuner Off state");
  assertEqual(mockPlayerProgress.getAttribute("aria-valuenow"), "0", "progress bar is empty (0%) while stopped");
  assertEqual(mockPlayerProgress.getAttribute("aria-valuetext"), "Tuner off", "progress bar aria-valuetext says Tuner off while stopped");
  assertEqual(mockPlayerProgressFill.getAttribute("width"), "0", "SVG progress fill width is 0 while stopped");
  assertEqual(mockPlayerTime.textContent, "--:-- / 01:40", "player bar shows --:-- / total duration while stopped");

  // 2c. Share button keeps accessible name aligned with visible Share/Copied label (WCAG 2.5.3)
  assertEqual(mockShareBtn.textContent, "Share", "share button initially displays Share");
  assertTrue(
    (mockShareBtn.getAttribute("aria-label") || "").startsWith("Share link for Channel 01"),
    "share button aria-label starts with Share and uses spoken Channel code"
  );
  mockShareBtn.dispatchEvent("click");
  await settleMicrotasks(4);
  assertEqual(mockShareBtn.textContent, "Copied", "share button displays Copied after click");
  assertTrue(
    (mockShareBtn.getAttribute("aria-label") || "").startsWith("Copied link for Channel 01"),
    "share button aria-label updates to Copied when visible text changes"
  );
  assertTrue(lastCopiedText.includes("#ch_one"), "share button copied station deep-link");
  flushTimersUpTo(2000);
  assertEqual(mockShareBtn.textContent, "Share", "share button resets visible text to Share");
  assertTrue(
    (mockShareBtn.getAttribute("aria-label") || "").startsWith("Share link for Channel 01"),
    "share button resets aria-label back to Share"
  );
  assertTrue(mockPlayerTrackInfo.dataset.trackLine.includes("CH 01"), "player bar tracks active channel code");
  assertTrue(mockPlayerTrackInfo.dataset.trackLine.includes("Song Alpha"), "player bar tracks active song title");
  const playerCodeNode = mockPlayerTrackInfo.children[0];
  assertTrue(
    playerCodeNode && playerCodeNode.children.some(c => c.getAttribute("aria-hidden") === "true" && c.textContent === "CH"),
    "CH abbreviation is aria-hidden for screen readers"
  );
  assertTrue(
    playerCodeNode && playerCodeNode.children.some(c => c.className === "sr-only" && c.textContent === "Channel"),
    "sr-only Channel label is provided for screen readers"
  );

  // 3. Legacy theme menu fallback manages aria-expanded & outside-click dismissal
  assertEqual(mockThemeBtn.getAttribute("aria-expanded"), "false", "initial aria-expanded false");
  mockThemeBtn.dispatchEvent("click");
  assertEqual(mockThemeMenu.hidden, false, "theme menu opens");
  assertEqual(mockThemeBtn.getAttribute("aria-expanded"), "true", "aria-expanded true when open");
  docTarget.dispatchEvent("click", { target: elementsById.get("guide-station-title") });
  assertEqual(mockThemeMenu.hidden, true, "outside click dismisses legacy theme menu");
  assertEqual(mockThemeBtn.getAttribute("aria-expanded"), "false", "aria-expanded reset on outside click");

  // 4. Band filter announces matching station count to screen readers
  const otrFilterBtn = mockCategoryBar.children.find(b => b.dataset.filter === "OTR");
  assertTrue(Boolean(otrFilterBtn), "OTR band filter button rendered");
  otrFilterBtn.dispatchEvent("click");
  flushTimersUpTo(250);
  assertEqual(mockSrAnnouncer.textContent, "Showing 1 station in OTR.", "band filter announces station count");

  // 5. Dual-deck autoplay unlock, cellular preload=none guard, and seamless 0-static swap
  elementsById.get("play-stop-btn").dispatchEvent("click");
  assertEqual(mockDeckB.playCalls, 1, "standby deck unlocked on user gesture");
  assertEqual(mockDeckB.preload, "none", "standby preload=none outside 18s window");
  mockDeckA.duration = 100;
  mockDeckA.readyState = 4;
  mockDeckA.dispatchEvent("loadedmetadata");
  await settleMicrotasks(4);
  assertEqual(mockDeckA.currentTime, 50, "seeks to 50s live offset");
  assertEqual(mediaSession.playbackState, "playing", "MediaSession playing");
  assertEqual(mockPlayerProgress.getAttribute("aria-valuenow"), "50", "progress bar jumps to 50% once playing");
  assertEqual(mockPlayerProgress.getAttribute("aria-valuetext"), "00:50 of 01:40 (50%)", "progress bar aria-valuetext reports elapsed, total, and percent");
  assertEqual(mockPlayerProgressFill.getAttribute("width"), "500", "SVG progress fill width is 500/1000 once playing");
  assertEqual(mockPlayerTime.textContent, "00:50 / 01:40", "player bar shows live elapsed/total once playing");

  fakeNowMs = 1_000_085_000;
  mockDeckA.currentTime = 85;
  mockDeckA.dispatchEvent("timeupdate");
  assertEqual(mockDeckB.preload, "auto", "standby switches to preload=auto inside 18s window");
  assertEqual(mockDeckB.src, "https://archive.org/download/item_1/beta.mp3", "standby preloads Song Beta");
  mockDeckB.duration = 100;
  mockDeckB.readyState = 4;
  mockDeckB.dispatchEvent("loadedmetadata");

  const staticBeforeSwap = staticStartCalls;
  fakeNowMs = 1_000_100_050;
  mockDeckA.dispatchEvent("ended");
  await settleMicrotasks(4);
  assertEqual(staticStartCalls, staticBeforeSwap, "same-channel swap plays ZERO static");
  assertEqual(mockDeckB.paused, false, "deckB actively playing");
  assertEqual(mockDeckA.preload, "none", "finished deckA reset to preload=none");
  assertEqual(mediaSession.metadata.title, "Song Beta", "MediaSession metadata updated");

  // 6. Recently Aired session history logged Song Alpha & Song Beta (newest first)
  assertEqual(mockHistoryCount.textContent, "(2)", "Recently Aired count is (2)");
  assertEqual(mockHistoryList.children.length, 2, "Recently Aired list has 2 rows");
  assertTrue(
    mockHistoryList.children[0].children.some(c => c.textContent && c.textContent.includes("Song Beta")),
    "Newest Recently Aired row is Song Beta"
  );
  assertTrue(
    mockHistoryList.children[1].children.some(c => c.textContent && c.textContent.includes("Song Alpha")),
    "Second Recently Aired row is Song Alpha"
  );
  assertTrue(
    mockHistoryList.children[0].children.some(
      c => c.className === "history-station" && c.children.some(sr => sr.className === "sr-only" && sr.textContent.includes("Front Row Live"))
    ),
    "Recently Aired station badge includes sr-only full station name"
  );

  // 7. Sleep/wake wall-clock re-sync on visibilitychange (>5s drift) and pageshow (track rollover)
  fakeNowMs = 1_000_125_000; // 25s into Song Beta, while deckB is still at 0s (>5s drift)
  mockDeckB.currentTime = 2;
  docTarget.dispatchEvent("visibilitychange");
  assertEqual(mockDeckB.currentTime, 25, "visibilitychange snaps drifted deckB to 25s live offset");

  // Simulate device waking after track rolled over back to Song Alpha (1000210s % 200 = 10s)
  fakeNowMs = 1_000_210_000;
  winTarget.dispatchEvent("pageshow");
  assertEqual(mockDeckB.src, "https://archive.org/download/item_1/01%20-%20alpha%20%28live%29.mp3", "pageshow re-tunes to rolled-over Song Alpha");
  mockDeckB.duration = 100;
  mockDeckB.readyState = 4;
  mockDeckB.dispatchEvent("loadedmetadata");
  await settleMicrotasks(4);
  assertEqual(mockDeckB.currentTime, 10, "pageshow re-synced to 10s into Song Alpha");

  // 8. Unattended dead-node recovery bridges to next slot instead of halting, and online retries immediately
  for (let attempt = 1; attempt <= 4; attempt++) {
    mockDeckB.dispatchEvent("error");
    if (attempt === 1) {
      flushTimersUpTo(250);
      assertTrue(
        mockSrAnnouncer.textContent.startsWith("Channel 01 signal lost."),
        "error retry announces spoken Channel code instead of raw CH"
      );
    }
    if (attempt <= 3) {
      flushTimersUpTo(attempt * 3000 + 50);
    }
  }
  flushTimersUpTo(350);
  assertTrue(
    mockSrAnnouncer.textContent.startsWith("Channel 01 stream unavailable."),
    "unattended standby announces spoken Channel code instead of raw CH"
  );
  assertEqual(
    elementsById.get("playback-state-label").textContent,
    "Signal Unavailable — Standing By For Next Program...",
    "exhausted retries on multi-track channel enters unattended standby"
  );
  assertEqual(mediaSession.playbackState, "playing", "stays live in standby instead of permanently stopping");

  // Online event immediately retries without waiting for full slot duration
  winTarget.dispatchEvent("online");
  mockDeckB.duration = 100;
  mockDeckB.readyState = 4;
  mockDeckB.dispatchEvent("loadedmetadata");
  await settleMicrotasks(4);
  assertEqual(elementsById.get("playback-state-label").textContent, "Now Playing", "online event recovers playback");

  // Wake rollover while an active gap-bridge timer is waiting cancels stale bridge and snaps to next track
  mockDeckB.dispatchEvent("ended"); // Song Alpha ends early at 10s, bridging ~90s until Song Beta
  fakeNowMs = 1_000_315_000; // Device wakes up 15s into Song Beta (1000315 % 200 = 115s -> Song Beta @ 15s)
  docTarget.dispatchEvent("visibilitychange");
  assertEqual(mockDeckB.src, "https://archive.org/download/item_1/beta.mp3", "wake during bridge rolls over to Song Beta");
  mockDeckB.duration = 100;
  mockDeckB.readyState = 4;
  mockDeckB.dispatchEvent("loadedmetadata");
  await settleMicrotasks(4);
  assertEqual(mockDeckB.currentTime, 15, "wake rollover seeks to 15s into Song Beta");

  // 9. Filtered-band wrapping, scrollIntoView on dock Prev/Next, Media Session & AudioContext.suspend() on Stop
  const findAllByClass = (node, cls, out = []) => {
    if (!node) return out;
    if (node.className && node.className.split(" ").includes(cls)) out.push(node);
    for (const c of node.children || []) findAllByClass(c, cls, out);
    return out;
  };

  // While OTR filter is active (only #ch_two visible), Next jumps into #ch_two and stays within OTR
  mockNextStationBtn.dispatchEvent("click");
  assertEqual(globalThis.window.location.hash, "#ch_two", "Next button enters visible OTR band (#ch_two)");
  const chTwoCardOtr = findAllByClass(elementsById.get("channel-groups"), "station-card")
    .find(card => card.dataset.id === "ch_two");
  assertTrue(Boolean(chTwoCardOtr), "ch_two station card rendered under OTR filter");
  assertEqual(chTwoCardOtr.scrollIntoViewCalls.length, 1, "Next button scrolls newly active card into view");
  assertEqual(chTwoCardOtr.scrollIntoViewCalls[0].block, "nearest", "scrollIntoView uses block: nearest");
  assertEqual(chTwoCardOtr.scrollIntoViewCalls[0].behavior, "smooth", "scrollIntoView uses smooth when reduced-motion is off");

  mockPrevStationBtn.dispatchEvent("click");
  assertEqual(globalThis.window.location.hash, "#ch_two", "Prev button wraps within filtered OTR band");

  // Reset filter to All and verify full-dial stepping + scrollIntoView
  const allFilterBtn = mockCategoryBar.children.find(b => b.dataset.filter === "All");
  assertTrue(Boolean(allFilterBtn), "All band filter button rendered");
  allFilterBtn.dispatchEvent("click");

  mockPrevStationBtn.dispatchEvent("click");
  assertEqual(globalThis.window.location.hash, "#ch_one", "Prev button surfed back to #ch_one under All filter");
  const chOneCard = findAllByClass(elementsById.get("channel-groups"), "station-card")
    .find(card => card.dataset.id === "ch_one");
  assertTrue(Boolean(chOneCard), "ch_one station card rendered under All filter");
  assertEqual(chOneCard.scrollIntoViewCalls.length, 1, "Prev button scrolls ch_one card into view");

  mediaSessionHandlers.get("nexttrack")();
  assertEqual(globalThis.window.location.hash, "#ch_two", "MediaSession nexttrack surfed to #ch_two");
  const chTwoCardAll = findAllByClass(elementsById.get("channel-groups"), "station-card")
    .find(card => card.dataset.id === "ch_two");
  assertEqual(chTwoCardAll.scrollIntoViewCalls.length, 0, "MediaSession step does not hijack page scroll");
  assertEqual(mockPlayerBar.dataset.playing, "true", "player bar marks playing state");
  const activeOnAirSr = findAllByClass(elementsById.get("channel-groups"), "station-on-air-sr");
  assertTrue(
    activeOnAirSr.some(el => el.textContent === ", On Air"),
    "active playing channel card exposes On Air to screen readers"
  );
  mediaSessionHandlers.get("pause")();
  flushTimersUpTo(250);
  assertEqual(mediaSession.playbackState, "paused", "MediaSession paused");
  assertEqual(mockPlayerStatusText.textContent, "Tuner Off", "player bar resets to Tuner Off on stop");
  assertTrue(
    findAllByClass(elementsById.get("channel-groups"), "station-on-air-sr").every(el => el.textContent === ""),
    "stopped channel cards clear screen-reader On Air status"
  );
  assertTrue(lastAudioCtx && lastAudioCtx.suspendCalls >= 1, "AudioContext suspended when stopped");
  assertEqual(lastAudioCtx.state, "suspended", "AudioContext state is suspended");

  logLine("FRONTEND PLAYER TEST SUITE PASSED");
})().catch(failAndExit);
