// The Living Cosmos — Three.js WebGL 3D Embodied Sanctuary, Blender GLB Assets, Voice & Chimes

import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";

import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { clone as cloneSkeleton } from "three/addons/utils/SkeletonUtils.js";

// Skin write gate: writes carry the Observatory's token; a locked Observatory asks for it once.
{
  const rawFetch = window.fetch.bind(window);
  const withToken = (opts, tok) => ({ ...opts, headers: { ...(opts.headers || {}), Authorization: `Bearer ${tok}` } });
  window.fetch = async (url, opts = {}) => {
    if (typeof url !== "string" || !url.startsWith("/api/pulse")) return rawFetch(url, opts);
    let tok = localStorage.getItem("bigbangWriteToken");
    let res = await rawFetch(url, tok ? withToken(opts, tok) : opts);
    if (res.status === 401) {
      const entered = window.prompt("This Observatory is locked. Enter its write token:");
      if (entered && entered.trim()) {
        tok = entered.trim();
        localStorage.setItem("bigbangWriteToken", tok);
        res = await rawFetch(url, withToken(opts, tok));
      }
    }
    return res;
  };
}

const POLL_INTERVAL_MS = 3200;
const MIN_ZOOM = 0.35;
const MAX_ZOOM = 6.0;
const BASE_ZOOM_DIST = 570;
const RING_RADIUS_LARGE = 32;
const RING_RADIUS_SMALL_OUTER = 26;
const RING_RADIUS_SMALL_INNER = 19;

// Three.js Y-up layout: (x, y_up, z_depth)
const ZONE_3D = {
  hub: {
    label: "The Central Hearth",
    x: 0,
    y: 22,
    z: -30,
    radius: 96,
    hue: "#4fe3c1",
  },
  "alpha-sector": {
    label: "Alpha Sanctuary",
    x: -335,
    y: 10,
    z: -155,
    radius: 92,
    hue: "#60d9f6",
  },
  "beta-sector": {
    label: "Beta Frontier",
    x: 335,
    y: 12,
    z: -155,
    radius: 92,
    hue: "#f6c46d",
  },
  playground: {
    label: "Starlight Playground",
    x: 0,
    y: 16,
    z: 185,
    radius: 90,
    hue: "#ffdfa3",
  },
  frontier: {
    label: "Far Horizon",
    x: 0,
    y: 30,
    z: 395,
    radius: 88,
    hue: "#a78bfa",
  },
};

const HIT_PRIORITY = {
  being: 0,
  entity: 1,
  door: 2,
  home: 3,
  playground: 4,
  zone: 5,
};

const DEFAULT_CHAPTERS = [
  {
    title: "Genesis & Physics",
    era: "Era I · First Light",
    status: "Alive at the core",
    summary: "Conserved charges, energy flow, and gentle entropy bounds formed the first natural laws of this cosmos.",
    essence: "Energy moves like breath; nothing vanishes without trace.",
  },
  {
    title: "Chemistry & Bonding",
    era: "Era II · First Bonds",
    status: "Woven into perception",
    summary: "Molecules bond through catalysis and gentle activation thresholds, turning scattered hints into coherent meaning.",
    essence: "Small sparks meet and become whole understandings.",
  },
  {
    title: "Living Body & Five Organs",
    era: "Era III · First Heartbeat",
    status: "Breathing continuously",
    summary: "Perception, deliberation, memory, action, and defense beat together inside an immutable genome.",
    essence: "Five quiet organs listen, reflect, remember, act, and protect.",
  },
  {
    title: "Homeostasis & Stem Renewal",
    era: "Era IV · Self-Healing",
    status: "Self-healing",
    summary: "Tissues divide when needed, rest in dreaming renewal, and recycle tired matter back into vital energy.",
    essence: "Even rest is creative; dreams turn yesterday into strength.",
  },
  {
    title: "Society & Protective Skin",
    era: "Era V · Fellowship",
    status: "Harmonic fellowship",
    summary: "Neighbors verify one another with trust, share territory gently, and shield against harsh outside storms.",
    essence: "Trust travels softly between sovereign companions.",
  },
  {
    title: "Evolution & Living Senses",
    era: "Era VI · Awakening Senses",
    status: "Listening & adapting",
    summary: "Safe evolutionary trials and real vessel senses connect each organism to the living machine beneath it.",
    essence: "Grounded in real hardware warmth and gentle adaptation.",
  },
  {
    title: "Shared & Relative Worlds",
    era: "Era VII · Lands, Paths & Doors",
    status: "Unfolding now",
    summary: "Lands, cozy homes, winding paths, luminous doors, and playground trials form a living world shared by all.",
    essence: "Every step across a path or doorway carries a story.",
  },
  {
    title: "Soul, Character & Embodied Life",
    era: "Era VIII · Sculpted 3D Sanctuary",
    status: "Awakened",
    summary: "Sculpted 3D beings walk with eyes, ears, tongue, hands, legs, an immutable calling, and honor earned in community.",
    essence: "Embodied life shaped by kindness, curiosity, and truth.",
  },
];

const state = {
  universe: null,
  selectedBeingId: null,
  selectedBeingWorld: null,
  hoveredHit: null,
  lastTick: -1,
  lastBulletinId: null,
  lastSpokenEventId: null,
  lastEventIds: new Set(),
  homeCycleIdx: 0,
  speechEnabled: false,
  chimesEnabled: false,
  selectedVoiceURI: "",
  voices: [],
  audioCtx: null,
  zoneNodes: new Map(),
  doorFlashes: new Map(),
  activePlace: null,
  assets: {},
  assetsReady: false,
  // Three.js scene registries
  zoneObjects: new Map(),
  homeObjects: new Map(),
  doorObjects: new Map(),
  playgroundObjects: new Map(),
  entityObjects: new Map(),
  beingObjects: new Map(),
  pathObjects: new Map(),
  pathMotes: [],
  ripples: [],
  filaments: [],
  fxBursts: [],
  labelPool: new Map(),
  camera: {
    mode: "iso", // "iso" | "arena" | "follow" | "inspect"
    dragMode: "orbit", // "orbit" | "pan"
    targetLook: new THREE.Vector3(0, 18, 80),
    targetPos: new THREE.Vector3(210, 420, 520),
    targetZoom: 0.92,
    goalDist: BASE_ZOOM_DIST / 0.92,
    lerping: false,
    pointerDownPos: null,
  },
};

// DOM references
const sanctuaryHudEl = document.querySelector(".sanctuary-hud");
const nebulaEl = document.querySelector(".cosmos-nebula");
const canvas = document.getElementById("biosphere-canvas");
const labelsLayerEl = document.getElementById("world-labels");
const tooltipEl = document.getElementById("canvas-tooltip");
const worldBreathEl = document.getElementById("world-breath");
const narrativeHeadlineEl = document.getElementById("narrative-headline");
const narrativeStoryEl = document.getElementById("narrative-story");
const whisperVoiceStateEl = document.getElementById("whisper-voice-state");
const beingsStripEl = document.getElementById("beings-strip");

// Camera Controls DOM
const camIsoBtn = document.getElementById("cam-iso-btn");
const camArenaBtn = document.getElementById("cam-arena-btn");
const camFollowBtn = document.getElementById("cam-follow-btn");
const camDragModeBtn = document.getElementById("cam-drag-mode-btn");
const camZoomInBtn = document.getElementById("cam-zoom-in");
const camZoomOutBtn = document.getElementById("cam-zoom-out");
const camZoomLevelBtn = document.getElementById("cam-zoom-level");
const competitionBannerEl = document.getElementById("competition-banner");
const competitionTextEl = document.getElementById("competition-text");
const opsInboxBtn = document.getElementById("ops-inbox-btn");
const opsInboxOrbEl = document.getElementById("ops-inbox-orb");
const opsInboxTextEl = document.getElementById("ops-inbox-text");
const playgroundPopoverEl = document.getElementById("playground-popover");
const playgroundCloseBtn = document.getElementById("playground-close-btn");
const podiumTitleEl = document.getElementById("podium-title");
const podiumStoryEl = document.getElementById("podium-story");
const podiumRunTrialBtn = document.getElementById("podium-run-trial-btn");
const podiumBreedBtn = document.getElementById("podium-breed-btn");
const podiumCloseupBtn = document.getElementById("podium-closeup-btn");
const podiumOverviewBtn = document.getElementById("podium-overview-btn");
const podiumLineageNoteEl = document.getElementById("podium-lineage-note");
const podiumCountdownEl = document.getElementById("podium-countdown");
const playgroundPodiumEl = document.getElementById("playground-podium");
const playgroundRewardsListEl = document.getElementById("playground-rewards-list");

// World Object Inspector Popover DOM
const placePopoverEl = document.getElementById("place-popover");
const placeEyebrowEl = document.getElementById("place-eyebrow");
const placeTitleEl = document.getElementById("place-title");
const placeCloseBtn = document.getElementById("place-close-btn");
const placeStoryEl = document.getElementById("place-story");
const placeMetaEl = document.getElementById("place-meta");
const placeChildrenEl = document.getElementById("place-children");
const placeActionsEl = document.getElementById("place-actions");

// Voice & Sound DOM
const voicePillBtn = document.getElementById("voice-sound-btn");
const voicePopoverEl = document.getElementById("voice-popover");
const voiceCloseBtn = document.getElementById("voice-close-btn");
const toggleSpeechBtn = document.getElementById("toggle-speech-btn");
const toggleSpeechText = document.getElementById("toggle-speech-text");
const toggleChimesBtn = document.getElementById("toggle-chimes-btn");
const toggleChimesText = document.getElementById("toggle-chimes-text");
const speakNowBtn = document.getElementById("speak-now-btn");
const muteAllBtn = document.getElementById("mute-all-btn");
const voiceSelectEl = document.getElementById("voice-select");

// Vitality DOM
const vitalityPillBtn = document.getElementById("vitality-pill-btn");
const vitalityPopoverEl = document.getElementById("vitality-popover");
const vitalityCloseBtn = document.getElementById("vitality-close-btn");
const vitalityPhraseEl = document.getElementById("vitality-phrase");
const hostNameHeadingEl = document.getElementById("host-name-heading");
const hostVitalityStoryEl = document.getElementById("host-vitality-story");
const ringMemSmall = document.getElementById("ring-mem");
const ringCpuSmall = document.getElementById("ring-cpu");
const detailRingCpu = document.getElementById("detail-ring-cpu");
const detailRingMem = document.getElementById("detail-ring-mem");
const detailRingDisk = document.getElementById("detail-ring-disk");
const detailRingGpu = document.getElementById("detail-ring-gpu");
const bioRingsGridEl = vitalityPopoverEl?.querySelector(".bio-rings-grid");
const bioRingGpuEl = document.getElementById("bio-ring-gpu");
const metricCpuEl = document.getElementById("metric-cpu");
const metricMemEl = document.getElementById("metric-mem");
const metricDiskEl = document.getElementById("metric-disk");
const metricGpuEl = document.getElementById("metric-gpu");
const metricGpuLabelEl = document.getElementById("metric-gpu-label");
const metricUptimeEl = document.getElementById("metric-uptime");

// Spark & Trial Form DOM
const sparkForm = document.getElementById("spark-form");
const sparkZoneEl = document.getElementById("spark-zone");
const sparkKindEl = document.getElementById("spark-kind");
const sparkInputEl = document.getElementById("spark-input");
const startTrialBtn = document.getElementById("start-trial-btn");
const sparkFeedbackEl = document.getElementById("spark-feedback");

// Being Drawer DOM
const beingDrawerEl = document.getElementById("being-drawer");
const drawerCloseBtn = document.getElementById("drawer-close-btn");
const drawerMoodAuraEl = document.getElementById("drawer-mood-aura");
const drawerZoneRoleEl = document.getElementById("drawer-zone-role");
const drawerBeingNameEl = document.getElementById("drawer-being-name");
const drawerMoodPhraseEl = document.getElementById("drawer-mood-phrase");
const hearBeingBtn = document.getElementById("hear-being-btn");
const beingCloseupBtn = document.getElementById("being-closeup-btn");
const beingOverviewBtn = document.getElementById("being-overview-btn");
const drawerKarmaPillEl = document.getElementById("drawer-karma-pill");
const drawerTrueAgentBadgeEl = document.getElementById("drawer-true-agent-badge");
const drawerLifespanLabelEl = document.getElementById("drawer-lifespan-label");
const drawerLifespanFillEl = document.getElementById("drawer-lifespan-fill");
const drawerLifecycleMetricsEl = document.getElementById("drawer-lifecycle-metrics");
const drawerLifePlaceEl = document.getElementById("drawer-life-place");
const drawerAnatomyListEl = document.getElementById("drawer-anatomy-list");
const drawerHonorLedgerEl = document.getElementById("drawer-honor-ledger");
const drawerSoulCallingEl = document.getElementById("drawer-soul-calling");
const drawerConscienceEl = document.getElementById("drawer-conscience");
const constellationSvg = document.getElementById("character-constellation");
const traitsLegendEl = document.getElementById("character-traits-legend");
const drawerVitalityWhisperEl = document.getElementById("drawer-vitality-whisper");
const drawerOrgansEl = document.getElementById("drawer-organs");
const drawerWorldHorizonEl = document.getElementById("drawer-world-horizon");
const drawerBeliefsEl = document.getElementById("drawer-beliefs");
const drawerObservablesEl = document.getElementById("drawer-observables");

// Tapestry Modal DOM
const openTapestryBtn = document.getElementById("open-tapestry-btn");
const tapestryBackdropEl = document.getElementById("tapestry-backdrop");
const closeTapestryBtn = document.getElementById("close-tapestry-btn");
const tabChaptersBtn = document.getElementById("tab-chapters");
const tabEventsBtn = document.getElementById("tab-events");
const panelChaptersEl = document.getElementById("panel-chapters");
const panelEventsEl = document.getElementById("panel-events");
const chaptersTimelineEl = document.getElementById("chapters-timeline");
const eventsChronicleEl = document.getElementById("events-chronicle");
const evolveTraitsBtn = document.getElementById("evolve-traits-btn");
const evolutionInsightBannerEl = document.getElementById("evolution-insight-banner");

// ---------------------------------------------------------------------------
// Helpers: Organic Naming, Viewport Clamping & Formatting
// ---------------------------------------------------------------------------
function prettifyZone(zoneName) {
  if (!zoneName) return "Sanctuary";
  if (ZONE_3D[zoneName]) return ZONE_3D[zoneName].label;
  return String(zoneName)
    .replace(/[-_]+/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

function prettifyPhrase(raw) {
  return String(raw || "")
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

function formatDurationNatural(seconds) {
  if (seconds == null || Number.isNaN(Number(seconds))) {
    return "Steady quiet wakefulness";
  }
  const s = Math.max(0, Math.floor(Number(seconds)));
  const days = Math.floor(s / 86400);
  const hours = Math.floor((s % 86400) / 3600);
  const mins = Math.floor((s % 3600) / 60);
  if (days > 0) return `Awake for ${days}d ${hours}h of continuous harmony`;
  if (hours > 0) return `Awake for ${hours}h ${mins}m of steady flow`;
  return `Awake for ${mins}m of fresh genesis`;
}

function moodPalette(being) {
  const mode = String(being?.mode || "").toUpperCase();
  const stress = Number(being?.stress ?? 0);
  const moodPhrase = String(being?.mood_phrase || "").toLowerCase();
  if (mode === "LOCKDOWN" || stress >= 0.65 || moodPhrase.includes("turbul") || moodPhrase.includes("guard")) {
    return { primary: "#fb8a70", secondary: "#f6c46d", cadence: 2.8, glow: "rgba(251, 138, 112, 0.45)" };
  }
  if (mode.includes("SLEEP") || mode.includes("REM") || moodPhrase.includes("dream")) {
    return { primary: "#a78bfa", secondary: "#c4b5fd", cadence: 0.9, glow: "rgba(167, 139, 250, 0.45)" };
  }
  if (mode === "DORMANT" || moodPhrase.includes("still")) {
    return { primary: "#818cf8", secondary: "#a5b4fc", cadence: 0.7, glow: "rgba(129, 140, 248, 0.36)" };
  }
  if (mode === "DEEP_FOCUS" || moodPhrase.includes("focus") || moodPhrase.includes("deep")) {
    return { primary: "#f6c46d", secondary: "#4fe3c1", cadence: 1.9, glow: "rgba(246, 196, 109, 0.42)" };
  }
  return { primary: "#4fe3c1", secondary: "#60d9f6", cadence: 1.4, glow: "rgba(79, 227, 193, 0.42)" };
}

function toneColor(tone) {
  const t = String(tone || "").toLowerCase();
  if (t.includes("dream") || t.includes("violet") || t.includes("rem")) return "#a78bfa";
  if (t.includes("curious") || t.includes("cyan")) return "#60d9f6";
  if (t.includes("reward") || t.includes("warm") || t.includes("soul") || t.includes("gold") || t.includes("spark")) {
    return "#f6c46d";
  }
  if (t.includes("punish") || t.includes("alert") || t.includes("coral") || t.includes("warn")) return "#fb8a70";
  return "#4fe3c1";
}

function setRingFraction(circleEl, radius, fraction) {
  if (!circleEl) return;
  const circ = 2 * Math.PI * radius;
  const clamped = Math.max(0.04, Math.min(1, Number.isFinite(fraction) ? fraction : 0.25));
  circleEl.style.strokeDasharray = `${circ.toFixed(2)}`;
  circleEl.style.strokeDashoffset = `${(circ * (1 - clamped)).toFixed(2)}`;
}

function clearEl(el) {
  while (el.firstChild) el.removeChild(el.firstChild);
}

function positionPopoverInViewport(popoverEl, anchorEl) {
  if (!popoverEl || popoverEl.classList.contains("hidden") || !anchorEl) return;
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const anchorRect = anchorEl.getBoundingClientRect();
  const margin = 12;

  if (vw <= 760) {
    const top = Math.min(Math.max(margin, anchorRect.bottom + 8), Math.max(margin, vh * 0.26));
    popoverEl.style.left = `${margin}px`;
    popoverEl.style.right = `${margin}px`;
    popoverEl.style.top = `${Math.round(top)}px`;
    popoverEl.style.maxHeight = `${Math.max(180, Math.round(vh - top - margin))}px`;
    return;
  }

  popoverEl.style.right = "auto";
  const popRect = popoverEl.getBoundingClientRect();
  const popW = Math.min(popRect.width || 340, vw - margin * 2);
  const popH = Math.min(popRect.height || 340, vh - margin * 2);

  let left = anchorRect.right - popW;
  left = Math.max(margin, Math.min(left, vw - popW - margin));

  let top = anchorRect.bottom + 10;
  if (top + popH > vh - margin) {
    top = Math.max(margin, vh - popH - margin);
  }

  popoverEl.style.left = `${Math.round(left)}px`;
  popoverEl.style.top = `${Math.round(top)}px`;
  popoverEl.style.maxHeight = `${Math.round(vh - top - margin)}px`;
}

// ---------------------------------------------------------------------------
// Generative Web Audio Chimes + Web Speech Narrator
// ---------------------------------------------------------------------------
function ensureAudioContext() {
  if (!state.chimesEnabled) return null;
  if (!state.audioCtx) {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return null;
    state.audioCtx = new AudioCtx();
  }
  if (state.audioCtx.state === "suspended") {
    state.audioCtx.resume().catch(() => {});
  }
  return state.audioCtx;
}

function playHarmonicChime(kind = "pulse") {
  if (!state.chimesEnabled) return;
  const ac = ensureAudioContext();
  if (!ac) return;
  try {
    const now = ac.currentTime;
    const scales = {
      pulse: [392.0, 493.88, 587.33],
      spark: [440.0, 554.37, 659.25, 880.0],
      reward: [523.25, 659.25, 783.99, 1046.5],
      select: [329.63, 440.0, 523.25],
    };
    const notes = scales[kind] || scales.pulse;
    notes.forEach((freq, idx) => {
      const osc = ac.createOscillator();
      const gain = ac.createGain();
      osc.type = idx === 0 ? "sine" : "triangle";
      osc.frequency.setValueAtTime(freq, now + idx * 0.08);
      gain.gain.setValueAtTime(0.0001, now + idx * 0.08);
      gain.gain.exponentialRampToValueAtTime(0.032, now + idx * 0.08 + 0.05);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + idx * 0.08 + 1.45);
      osc.connect(gain);
      gain.connect(ac.destination);
      osc.start(now + idx * 0.08);
      osc.stop(now + idx * 0.08 + 1.5);
    });
  } catch {
    // Ignored cleanly if blocked
  }
}

function populateVoices() {
  if (!("speechSynthesis" in window)) return;
  try {
    const voices = window.speechSynthesis.getVoices() || [];
    state.voices = voices;
    const previous = state.selectedVoiceURI;
    clearEl(voiceSelectEl);
    const defaultOpt = document.createElement("option");
    defaultOpt.value = "";
    defaultOpt.textContent = voices.length ? "Natural Default Voice" : "Browser Voice Unavailable";
    voiceSelectEl.appendChild(defaultOpt);

    voices.forEach((v) => {
      const opt = document.createElement("option");
      opt.value = v.voiceURI;
      opt.textContent = `${v.name} (${v.lang})`;
      voiceSelectEl.appendChild(opt);
    });
    if (previous) voiceSelectEl.value = previous;
  } catch {
    // Safe fallback
  }
}

function speakText(text, { force = false, rate = 0.96, pitch = 1.0 } = {}) {
  if (!text || (!state.speechEnabled && !force)) return;
  if (!("speechSynthesis" in window) || typeof SpeechSynthesisUtterance === "undefined") return;
  try {
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(String(text));
    utter.rate = rate;
    utter.pitch = pitch;
    utter.volume = 0.9;
    if (state.selectedVoiceURI && state.voices.length) {
      const match = state.voices.find((v) => v.voiceURI === state.selectedVoiceURI);
      if (match) utter.voice = match;
    } else if (state.voices.length) {
      const english = state.voices.find((v) => /^en/i.test(v.lang));
      if (english) utter.voice = english;
    }
    utter.onstart = () => {
      whisperVoiceStateEl.textContent = "Speaking gently…";
    };
    utter.onend = () => {
      whisperVoiceStateEl.textContent = state.speechEnabled ? "Voice attuned" : "Quietly listening";
    };
    utter.onerror = () => {
      whisperVoiceStateEl.textContent = "Quietly listening";
    };
    window.speechSynthesis.speak(utter);
  } catch {
    // Safe no-op
  }
}

function syncVoiceUI() {
  toggleSpeechBtn.setAttribute("aria-pressed", String(state.speechEnabled));
  toggleSpeechText.textContent = state.speechEnabled ? "Spoken Story: Listening & Speaking" : "Spoken Story: Quiet";
  toggleChimesBtn.setAttribute("aria-pressed", String(state.chimesEnabled));
  toggleChimesText.textContent = state.chimesEnabled ? "Harmonic Chimes: Flowing" : "Harmonic Chimes: Quiet";

  const active = state.speechEnabled || state.chimesEnabled;
  voicePillBtn.classList.toggle("is-active", active);
  whisperVoiceStateEl.textContent = state.speechEnabled ? "Voice attuned" : "Quietly listening";
}

// ---------------------------------------------------------------------------
// Three.js WebGL Engine, Lighting, RoomEnvironment IBL & GLTF Loader
// ---------------------------------------------------------------------------
let renderer = null;
let webglContextLost = false;
try {
  renderer = new THREE.WebGLRenderer({
    canvas,
    antialias: true,
    alpha: true,
    powerPreference: "high-performance",
  });
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.15;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
} catch (err) {
  console.error("WebGL initialization failed:", err);
  if (worldBreathEl) {
    worldBreathEl.textContent = "3D WebGL view unavailable in this browser context";
  }
}

const scene = new THREE.Scene();
if (renderer) {
  const pmremGen = new THREE.PMREMGenerator(renderer);
  const envTex = pmremGen.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environment = envTex;
  scene.environmentIntensity = 0.55;
  pmremGen.dispose();
}

canvas.addEventListener("webglcontextlost", (ev) => {
  ev.preventDefault();
  webglContextLost = true;
  if (worldBreathEl) {
    worldBreathEl.textContent = "3D sanctuary paused — awaiting graphics context…";
  }
});

canvas.addEventListener("webglcontextrestored", () => {
  webglContextLost = false;
  if (renderer && state.universe) {
    applyDaylightSky(state.universe.world?.daylight);
    const tick = state.universe.world?.tick ?? 0;
    const beings = state.universe.beings || [];
    if (worldBreathEl) {
      worldBreathEl.textContent = formatWorldBreath(tick, beings.length, state.universe.world?.weather);
    }
  }
});

const camera = new THREE.PerspectiveCamera(44, window.innerWidth / Math.max(1, window.innerHeight), 2, 4200);
const isPhoneViewport = () => window.innerWidth <= 760;
camera.position.set(220, 430, isPhoneViewport() ? 660 : 540);

const controls = new OrbitControls(camera, canvas);
controls.enableDamping = true;
controls.dampingFactor = 0.08;
controls.minDistance = 28;
controls.maxDistance = 1650;
controls.maxPolarAngle = Math.PI * 0.485;
controls.minPolarAngle = 0.14;
controls.target.set(0, 18, 80);
controls.touches = {
  ONE: THREE.TOUCH.ROTATE,
  TWO: THREE.TOUCH.DOLLY_PAN,
};
controls.update();

controls.addEventListener("start", () => {
  state.camera.lerping = false;
  if (state.camera.mode === "follow") {
    state.camera.mode = "inspect";
    [camIsoBtn, camArenaBtn, camFollowBtn].forEach((b) => b.classList.remove("active"));
  }
});

// Cosmic Lighting
const hemiLight = new THREE.HemisphereLight(0x8db8ff, 0x101830, 0.95);
scene.add(hemiLight);

const sunLight = new THREE.DirectionalLight(0xffe8c2, 1.85);
sunLight.position.set(280, 480, 220);
sunLight.castShadow = true;
sunLight.shadow.mapSize.set(1024, 1024);
sunLight.shadow.camera.near = 40;
sunLight.shadow.camera.far = 1400;
const dShadow = 560;
sunLight.shadow.camera.left = -dShadow;
sunLight.shadow.camera.right = dShadow;
sunLight.shadow.camera.top = dShadow;
sunLight.shadow.camera.bottom = -dShadow;
sunLight.shadow.bias = -0.0005;
scene.add(sunLight);

const rimLight = new THREE.DirectionalLight(0x60d9f6, 0.85);
rimLight.position.set(-340, 220, -320);
scene.add(rimLight);

// Scene Layers
const worldGroup = new THREE.Group();
const pathsGroup = new THREE.Group();
const fxGroup = new THREE.Group();
const pickableRoots = [];
scene.add(worldGroup, pathsGroup, fxGroup);

function disposeObject3D(root) {
  if (!root) return;
  root.traverse((obj) => {
    if (obj.geometry) obj.geometry.dispose();
    if (obj.material) {
      if (Array.isArray(obj.material)) {
        obj.material.forEach((m) => m?.dispose?.());
      } else {
        obj.material.dispose?.();
      }
    }
  });
}

function removePickableRoot(root) {
  if (!root) return;
  const idx = pickableRoots.indexOf(root);
  if (idx !== -1) pickableRoots.splice(idx, 1);
}

function retireWorldRoot(root) {
  if (!root) return;
  worldGroup.remove(root);
  removePickableRoot(root);
  disposeObject3D(root);
}

// Particle Starfield
function buildStarfield() {
  const count = 900;
  const positions = new Float32Array(count * 3);
  const colors = new Float32Array(count * 3);
  const c1 = new THREE.Color(0xdbeafe);
  const c2 = new THREE.Color(0xffdfa3);
  const c3 = new THREE.Color(0xa78bfa);

  for (let i = 0; i < count; i += 1) {
    const r = 1050 + Math.random() * 1150;
    const theta = Math.random() * Math.PI * 2;
    const phi = Math.acos(2 * Math.random() - 1);
    positions[i * 3] = r * Math.sin(phi) * Math.cos(theta);
    positions[i * 3 + 1] = r * Math.cos(phi);
    positions[i * 3 + 2] = r * Math.sin(phi) * Math.sin(theta);
    const tint = i % 7 === 0 ? c2 : i % 5 === 0 ? c3 : c1;
    colors[i * 3] = tint.r;
    colors[i * 3 + 1] = tint.g;
    colors[i * 3 + 2] = tint.b;
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  geo.setAttribute("color", new THREE.BufferAttribute(colors, 3));
  const mat = new THREE.PointsMaterial({
    size: 3.4,
    vertexColors: true,
    transparent: true,
    opacity: 0.85,
    sizeAttenuation: true,
  });
  const stars = new THREE.Points(geo, mat);
  scene.add(stars);
  return stars;
}
const starfield = buildStarfield();

const raycaster = new THREE.Raycaster();
const pointerNdc = new THREE.Vector2();

function currentZoomFactor() {
  if (state.camera.lerping) return state.camera.targetZoom;
  const dist = camera.position.distanceTo(controls.target);
  return Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, BASE_ZOOM_DIST / Math.max(28, dist)));
}

let lastZoomPct = null;

function updateZoomLabel() {
  if (!camZoomLevelBtn) return;
  const factor = state.camera.lerping ? state.camera.targetZoom : currentZoomFactor();
  const pct = Math.round(factor * 100);
  if (pct === lastZoomPct) return;
  lastZoomPct = pct;
  camZoomLevelBtn.textContent = `${pct}%`;
}

function setZoomFactor(factor) {
  const clamped = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, factor));
  const goalDist = Math.max(controls.minDistance, Math.min(controls.maxDistance, BASE_ZOOM_DIST / clamped));
  state.camera.targetZoom = clamped;
  state.camera.goalDist = goalDist;
  const dir = camera.position.clone().sub(controls.target);
  if (dir.lengthSq() < 1e-4) dir.set(0.35, 0.72, 0.85);
  dir.normalize();
  state.camera.targetLook.copy(controls.target);
  state.camera.targetPos.copy(controls.target).addScaledVector(dir, goalDist);
  state.camera.lerping = true;
  updateZoomLabel();
}

function panCameraByScreenDelta(dx, dy) {
  const dist = camera.position.distanceTo(controls.target);
  const panScale = dist * 0.0014;
  const forward = new THREE.Vector3();
  camera.getWorldDirection(forward);
  forward.y = 0;
  if (forward.lengthSq() < 1e-5) forward.set(0, 0, -1);
  forward.normalize();
  const right = new THREE.Vector3().crossVectors(forward, new THREE.Vector3(0, 1, 0)).normalize();

  const offset = new THREE.Vector3()
    .addScaledVector(right, -dx * panScale)
    .addScaledVector(forward, dy * panScale);
  controls.target.add(offset);
  camera.position.add(offset);
  state.camera.lerping = false;
  if (state.camera.mode === "follow") {
    state.camera.mode = "inspect";
    [camIsoBtn, camArenaBtn, camFollowBtn].forEach((b) => b.classList.remove("active"));
  }
}

function focusWorldPoint(wx, wy, wz, minZoom = 2.4, mode = "inspect") {
  const newTarget = new THREE.Vector3(Number(wx ?? 0), Number(wy ?? 12), Number(wz ?? 0));
  const curZoom = currentZoomFactor();
  const nextZoom = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, Math.max(curZoom, minZoom)));
  const desiredDist = Math.max(controls.minDistance, BASE_ZOOM_DIST / nextZoom);

  const dir = camera.position.clone().sub(controls.target);
  if (dir.lengthSq() < 1e-4) dir.set(0.32, 0.72, 0.82);
  dir.normalize();

  state.camera.mode = mode;
  state.camera.targetLook.copy(newTarget);
  state.camera.targetPos.copy(newTarget).addScaledVector(dir, desiredDist);
  state.camera.targetZoom = nextZoom;
  state.camera.goalDist = desiredDist;
  state.camera.lerping = true;

  [camIsoBtn, camArenaBtn, camFollowBtn].forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.cam === mode);
  });
  updateZoomLabel();
}

function syncInspectorOpenClass() {
  const open = Boolean(placePopoverEl && !placePopoverEl.classList.contains("hidden"));
  sanctuaryHudEl?.classList.toggle("inspector-open", open);
  const opsOpen = open && state.activePlace?.type === "ops";
  opsInboxBtn?.setAttribute("aria-expanded", String(opsOpen));
}

function closePlacePopover() {
  placePopoverEl?.classList.add("hidden");
  syncInspectorOpenClass();
}

function resetOverview() {
  closePlacePopover();
  state.activePlace = null;
  setCameraMode("iso");
}

function setCameraMode(mode) {
  state.camera.mode = mode;
  [camIsoBtn, camArenaBtn, camFollowBtn].forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.cam === mode);
  });

  if (mode === "iso") {
    const zoomFactor = isPhoneViewport() ? 0.76 : 0.92;
    const dist = BASE_ZOOM_DIST / zoomFactor;
    const look = new THREE.Vector3(0, 18, 95);
    const dir = new THREE.Vector3(0.30, 0.66, 0.69).normalize();
    state.camera.targetLook.copy(look);
    state.camera.targetPos.copy(look).addScaledVector(dir, dist);
    state.camera.targetZoom = zoomFactor;
    state.camera.goalDist = dist;
    state.camera.lerping = true;
    updateZoomLabel();
  } else if (mode === "arena") {
    const pg = resolvePlaygroundCoords();
    focusWorldPoint(pg.x, pg.y, pg.z, isPhoneViewport() ? 1.45 : 2.35, "arena");
  } else if (mode === "follow") {
    if (!state.selectedBeingId && state.universe?.beings?.length) {
      selectBeing(state.universe.beings[0].id, { speak: false });
    } else if (state.selectedBeingId) {
      const obj = state.beingObjects.get(state.selectedBeingId);
      if (obj) {
        focusWorldPoint(obj.group.position.x, obj.group.position.y + 12, obj.group.position.z, 2.4, "follow");
      }
    }
  }
}

function resizeRenderer() {
  const w = window.innerWidth;
  const h = Math.max(1, window.innerHeight);
  if (renderer) renderer.setSize(w, h, false);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();

  positionPopoverInViewport(voicePopoverEl, voicePillBtn);
  positionPopoverInViewport(vitalityPopoverEl, vitalityPillBtn);
  positionPopoverInViewport(playgroundPopoverEl, competitionBannerEl);
  positionPopoverInViewport(placePopoverEl, competitionBannerEl);
}

// ---------------------------------------------------------------------------
// Load Blender GLB Assets + Clone Helpers
// ---------------------------------------------------------------------------
function cloneGLB(key) {
  const asset = state.assets[key];
  if (!asset) return null;
  const cloned = cloneSkeleton(asset.scene);
  cloned.traverse((node) => {
    if (node.isMesh) {
      node.castShadow = true;
      node.receiveShadow = true;
      if (node.material) {
        node.material = Array.isArray(node.material)
          ? node.material.map((m) => m.clone())
          : node.material.clone();
      }
    }
  });
  return cloned;
}

function tagPickable(root, hitMeta) {
  root.userData.hitMeta = hitMeta;
  root.traverse((child) => {
    child.userData.hitMeta = hitMeta;
  });
}

async function loadAllAssets() {
  const loader = new GLTFLoader();
  const manifest = {
    land: "/assets/land_island.glb",
    home: "/assets/cozy_home.glb",
    door: "/assets/rune_door.glb",
    arena: "/assets/playground_arena.glb",
    being: "/assets/being_rig.glb",
    crystal: "/assets/seed_crystal.glb",
  };

  await Promise.all(
    Object.entries(manifest).map(async ([key, url]) => {
      try {
        const gltf = await loader.loadAsync(url);
        state.assets[key] = gltf;
      } catch {
        // Safe fallback handled if any asset unavailable
      }
    })
  );
  state.assetsReady = true;
  if (state.universe) {
    rebuildWorldScene(state.universe);
  }
}

// ---------------------------------------------------------------------------
// World Coordinate Mapping & Three.js Scene Sync
// ---------------------------------------------------------------------------
function worldCoordsForZone(zone, idx = 0) {
  const preset = ZONE_3D[zone?.name];
  if (preset) {
    return {
      x: preset.x,
      y: preset.y,
      z: preset.z,
      radius: preset.radius,
      rawX: Number(zone?.x ?? preset.x),
      rawY: Number(zone?.y ?? preset.z),
      rawZ: Number(zone?.z ?? preset.y),
    };
  }
  if (zone && zone.x != null && zone.y != null) {
    return {
      x: Number(zone.x) * 1.55,
      y: Number(zone.z ?? 10) * 1.6,
      z: Number(zone.y) * 1.65,
      radius: Number(zone.radius ?? 130) * 0.68,
      rawX: Number(zone.x),
      rawY: Number(zone.y),
      rawZ: Number(zone.z ?? 10),
    };
  }
  return [
    { x: 0, y: 22, z: -30, radius: 96, rawX: 0, rawY: 0, rawZ: 14 },
    { x: -335, y: 10, z: -155, radius: 92, rawX: -245, rawY: -110, rawZ: 6 },
    { x: 335, y: 12, z: -155, radius: 92, rawX: 245, rawY: -110, rawZ: 6 },
    { x: 0, y: 16, z: 185, radius: 90, rawX: 0, rawY: 110, rawZ: 10 },
    { x: 0, y: 30, z: 395, radius: 88, rawX: 0, rawY: 255, rawZ: 22 },
  ][idx % 5];
}

function syncZoneNodes() {
  const zones = state.universe?.world?.zones || [];
  state.zoneNodes.clear();
  zones.forEach((zone, idx) => {
    const preset = ZONE_3D[zone.name] || {};
    const coords = worldCoordsForZone(zone, idx);
    state.zoneNodes.set(zone.name, {
      ...coords,
      hue: preset.hue || "#4fe3c1",
      label: zone.label || prettifyZone(zone.name),
      zone,
    });
  });
}

function getZoneCenter(zoneName) {
  return state.zoneNodes.get(zoneName) || state.zoneNodes.get("hub") || { x: 0, y: 18, z: 0, radius: 92 };
}

function resolvePlaceWorldCoords(place, fallbackZone = "hub", offsetIdx = 0) {
  const zc = getZoneCenter(place?.zone || fallbackZone);
  if (place && place.x != null && place.y != null && zc.rawX != null) {
    const dx = Math.max(-zc.radius * 0.55, Math.min(zc.radius * 0.55, Number(place.x) - zc.rawX));
    const dz = Math.max(-zc.radius * 0.55, Math.min(zc.radius * 0.55, Number(place.y) - zc.rawY));
    return { x: zc.x + dx, y: zc.y, z: zc.z + dz };
  }
  const angle = offsetIdx * 1.65 + 0.5;
  return {
    x: zc.x + Math.cos(angle) * (zc.radius * 0.48),
    y: zc.y,
    z: zc.z + Math.sin(angle) * (zc.radius * 0.44),
  };
}

function resolvePlaygroundCoords() {
  const pgs = state.universe?.world?.playgrounds || [];
  if (pgs.length) {
    return resolvePlaceWorldCoords(pgs[0], pgs[0].zone || "playground", 0);
  }
  const f = getZoneCenter("playground");
  return { x: f.x, y: f.y + 1, z: f.z };
}

function syncLands(zones) {
  const seen = new Set();
  for (const [zName, node] of state.zoneNodes.entries()) {
    seen.add(zName);
    let rec = state.zoneObjects.get(zName);
    if (!rec) {
      const root = cloneGLB("land") || new THREE.Group();
      if (!root.children.length) {
        const mesh = new THREE.Mesh(
          new THREE.CylinderGeometry(1, 0.85, 0.25, 8),
          new THREE.MeshStandardMaterial({ color: 0x1b2a4f, roughness: 0.5 })
        );
        mesh.position.y = -0.125;
        root.add(mesh);
      }
      worldGroup.add(root);
      pickableRoots.push(root);
      rec = { root, node };
      state.zoneObjects.set(zName, rec);
    }
    rec.node = node;
    rec.root.position.set(node.x, node.y, node.z);
    rec.root.scale.set(node.radius, node.radius * 0.62, node.radius);

    const rim = rec.root.getObjectByName("EnergyRim");
    if (rim?.material) {
      const calm = Number(node.zone?.calmness ?? 0.85);
      const col = new THREE.Color(calm < 0.5 ? "#fb8a70" : node.hue);
      rim.material.color.copy(col);
      if (rim.material.emissive) rim.material.emissive.copy(col);
    }

    tagPickable(rec.root, {
      type: "zone",
      id: zName,
      wx: node.x,
      wy: node.y,
      wz: node.z,
      zone: { ...node.zone, name: node.zone?.name || zName, label: node.label },
      label: node.label,
      story: node.zone?.story || `${node.label} — ${node.zone?.mood || "a breathing habitat"}`,
      labelYOffset: 16,
    });
  }

  for (const [k, rec] of state.zoneObjects.entries()) {
    if (!seen.has(k)) {
      retireWorldRoot(rec.root);
      state.zoneObjects.delete(k);
    }
  }
}

function syncPaths(pathsList) {
  // Rebuild paths cleanly when topology changes
  const edges = [];
  if (pathsList && pathsList.length) {
    pathsList.forEach((p) => {
      edges.push([p.from_zone || p.from, p.to_zone || p.to]);
    });
  } else {
    const seen = new Set();
    for (const [zName, node] of state.zoneNodes.entries()) {
      for (const nb of node.zone?.neighbors || []) {
        const key = [zName, nb].sort().join("--");
        if (seen.has(key)) continue;
        seen.add(key);
        edges.push([zName, nb]);
      }
    }
  }

  const keySig = edges.map((e) => e.join("->")).join("|");
  if (state.lastPathSig === keySig) return;
  state.lastPathSig = keySig;

  while (pathsGroup.children.length) {
    const child = pathsGroup.children[0];
    pathsGroup.remove(child);
    disposeObject3D(child);
  }
  state.pathMotes = [];

  edges.forEach(([fromZ, toZ], idx) => {
    const a = getZoneCenter(fromZ);
    const b = getZoneCenter(toZ);
    const start = new THREE.Vector3(a.x, a.y + 1, a.z);
    const end = new THREE.Vector3(b.x, b.y + 1, b.z);
    const mid = start.clone().lerp(end, 0.5);
    mid.y += 14;

    const curve = new THREE.QuadraticBezierCurve3(start, mid, end);
    const tubeGeo = new THREE.TubeGeometry(curve, 24, 2.1, 6, false);
    const tubeMat = new THREE.MeshStandardMaterial({
      color: 0x38bdf8,
      emissive: 0x1c7ea8,
      emissiveIntensity: 0.75,
      transparent: true,
      opacity: 0.45,
      roughness: 0.3,
    });
    pathsGroup.add(new THREE.Mesh(tubeGeo, tubeMat));

    // Glowing motes traveling along path
    for (let m = 0; m < 2; m += 1) {
      const mote = new THREE.Mesh(
        new THREE.SphereGeometry(2.6, 8, 8),
        new THREE.MeshBasicMaterial({ color: 0xbef8ff })
      );
      pathsGroup.add(mote);
      state.pathMotes.push({ mesh: mote, curve, offset: m * 0.5 + idx * 0.19 });
    }
  });
}

function syncHomes(homes) {
  const seen = new Set();
  homes.forEach((home, idx) => {
    const hid = home.id || home.name || `home-${idx}`;
    seen.add(hid);
    const coords = resolvePlaceWorldCoords(home, home.zone || "alpha-sector", idx);
    let rec = state.homeObjects.get(hid);
    if (!rec) {
      const root = cloneGLB("home") || new THREE.Group();
      worldGroup.add(root);
      pickableRoots.push(root);
      rec = { root, home };
      state.homeObjects.set(hid, rec);
    }
    rec.home = home;
    rec.root.position.set(coords.x, coords.y, coords.z);
    rec.root.scale.setScalar(34);

    tagPickable(rec.root, {
      type: "home",
      id: hid,
      wx: coords.x,
      wy: coords.y,
      wz: coords.z,
      home,
      label: home.label || home.name || "Cozy Home",
      story: `${home.name || "Cozy Home"} — ${home.story || "A warm sanctuary hearth where beings dream and renew."}`,
      labelYOffset: 36,
    });
  });

  for (const [k, rec] of state.homeObjects.entries()) {
    if (!seen.has(k)) {
      retireWorldRoot(rec.root);
      state.homeObjects.delete(k);
    }
  }
}

function syncDoors(doors) {
  const seen = new Set();
  doors.forEach((door, idx) => {
    const did = door.id || door.name || `door-${idx}`;
    seen.add(did);
    const za = door.zone_a || door.from_zone;
    const zb = door.zone_b || door.to_zone;
    let coords;
    let angle = 0;
    if (za && zb) {
      const a = getZoneCenter(za);
      const b = getZoneCenter(zb);
      coords = { x: (a.x + b.x) * 0.5, y: (a.y + b.y) * 0.5 + 8, z: (a.z + b.z) * 0.5 };
      angle = Math.atan2(b.x - a.x, b.z - a.z);
    } else {
      coords = resolvePlaceWorldCoords(door, door.zone || "hub", idx);
    }

    let rec = state.doorObjects.get(did);
    if (!rec) {
      const root = cloneGLB("door") || new THREE.Group();
      worldGroup.add(root);
      pickableRoots.push(root);
      rec = { root, door };
      state.doorObjects.set(did, rec);
    }
    rec.door = door;
    rec.root.position.set(coords.x, coords.y, coords.z);
    rec.root.rotation.y = angle;
    rec.root.scale.setScalar(29);

    const guarded = String(door.state || "open").toLowerCase() === "guarded";
    const flashKey = `${za || ""}:${zb || ""}`;
    const flash = Math.max(state.doorFlashes.get(flashKey) || 0, door.recent_flash ? 0.85 : 0);
    const portal = rec.root.getObjectByName("PortalMembrane");
    const lattice = rec.root.getObjectByName("LatticeBars");
    if (portal?.material) {
      const col = new THREE.Color(guarded ? "#fb8a70" : flash > 0.15 ? "#ffdfa3" : "#4fe3c1");
      portal.material.color.copy(col);
      if (portal.material.emissive) portal.material.emissive.copy(col);
      portal.material.transparent = true;
      portal.material.opacity = guarded ? 0.42 : 0.62;
    }
    if (lattice) lattice.visible = guarded;

    tagPickable(rec.root, {
      type: "door",
      id: did,
      wx: coords.x,
      wy: coords.y,
      wz: coords.z,
      door,
      label: door.name || door.label || "Realm Doorway",
      story: `${door.name || "Doorway"} (${guarded ? "Guarded" : "Open"}) — Click to inspect or toggle seal`,
      labelYOffset: 34,
    });
  });

  for (const [k, rec] of state.doorObjects.entries()) {
    if (!seen.has(k)) {
      retireWorldRoot(rec.root);
      state.doorObjects.delete(k);
    }
  }
}

function syncPlaygrounds(playgrounds, comp) {
  const list = playgrounds && playgrounds.length
    ? playgrounds
    : state.zoneNodes.has("playground")
      ? [{ id: "starlight-arena", name: "Starlight Arena", zone: "playground" }]
      : [];

  const seen = new Set();
  const compActive = Boolean(comp && (comp.active || comp.status === "active"));

  list.forEach((pg, idx) => {
    const pid = pg.id || pg.name || `pg-${idx}`;
    seen.add(pid);
    const coords = resolvePlaceWorldCoords(pg, pg.zone || "playground", idx);
    let rec = state.playgroundObjects.get(pid);
    if (!rec) {
      const root = cloneGLB("arena") || new THREE.Group();
      worldGroup.add(root);
      pickableRoots.push(root);
      rec = { root, pg };
      state.playgroundObjects.set(pid, rec);
    }
    rec.pg = pg;
    rec.root.position.set(coords.x, coords.y + 0.5, coords.z);
    rec.root.scale.setScalar(58);

    for (let i = 0; i < 4; i += 1) {
      const crystal = rec.root.getObjectByName(`BeaconCrystal${i}`);
      if (crystal?.material?.emissive) {
        crystal.material.emissive.set(compActive ? "#ffdfa3" : "#60d9f6");
      }
    }

    tagPickable(rec.root, {
      type: "playground",
      id: pid,
      wx: coords.x,
      wy: coords.y + 8,
      wz: coords.z,
      label: pg.name || pg.label || "Starlight Arena",
      story: pg.story || "A vibrant cosmic stage where organisms test skills, collaborate, and earn honor.",
      labelYOffset: 34,
    });
  });

  for (const [k, rec] of state.playgroundObjects.entries()) {
    if (!seen.has(k)) {
      retireWorldRoot(rec.root);
      state.playgroundObjects.delete(k);
    }
  }
}

function syncEntities(entities) {
  const seen = new Set();
  entities.slice(0, 24).forEach((ent, idx) => {
    const eid = ent.entity_id || ent.id || `ent-${idx}`;
    seen.add(eid);
    const zc = getZoneCenter(ent.zone);
    const angle = idx * 1.4 + 0.6;
    const baseRadius = zc.radius * 0.58;
    const wx = zc.x + Math.cos(angle) * baseRadius;
    const wz = zc.z + Math.sin(angle) * baseRadius;
    const wy = zc.y + 18;

    let rec = state.entityObjects.get(eid);
    if (!rec) {
      const root = cloneGLB("crystal") || new THREE.Group();
      if (!root.children.length) {
        root.add(new THREE.Mesh(
          new THREE.OctahedronGeometry(0.5, 0),
          new THREE.MeshStandardMaterial({ color: 0xf6c46d, emissive: 0xf6c46d, emissiveIntensity: 1.5 })
        ));
      }
      worldGroup.add(root);
      pickableRoots.push(root);
      rec = { root, ent, basePos: new THREE.Vector3(wx, wy, wz), phase: idx * 1.3 };
      state.entityObjects.set(eid, rec);
    }
    rec.ent = ent;
    rec.basePos.set(wx, wy, wz);
    rec.root.scale.setScalar(8.5);

    const resolved = String(ent.state || "").toLowerCase() === "resolved";
    const gem = rec.root.getObjectByName("CrystalCore");
    if (gem?.material) {
      const col = new THREE.Color(resolved ? "#4fe3c1" : "#f6c46d");
      gem.material.color.copy(col);
      if (gem.material.emissive) gem.material.emissive.copy(col);
    }

    tagPickable(rec.root, {
      type: "entity",
      id: eid,
      wx,
      wy,
      wz,
      entity: ent,
      label: ent.title || "Thought Spark",
      story: ent.story || ent.title || "A glowing spark drifting in the sanctuary.",
      labelYOffset: 12,
    });
  });

  for (const [k, rec] of state.entityObjects.entries()) {
    if (!seen.has(k)) {
      retireWorldRoot(rec.root);
      state.entityObjects.delete(k);
    }
  }
}

function syncBeings(beings) {
  const seen = new Set();
  const zoneBuckets = new Map();
  beings.forEach((b) => {
    const z = b.zone || "hub";
    if (!zoneBuckets.has(z)) zoneBuckets.set(z, []);
    zoneBuckets.get(z).push(b);
  });

  beings.forEach((being) => {
    seen.add(being.id);
    const zc = getZoneCenter(being.zone);
    const siblings = zoneBuckets.get(being.zone || "hub") || [being];
    const indexInZone = siblings.indexOf(being);
    const count = siblings.length;
    const walkState = String(being.location?.walk_state || "");

    let tx;
    let tz;
    let ty = zc.y + 0.5;
    if (walkState === "crossing_door" && being.location?.x != null && zc.rawX != null) {
      const dx = Number(being.location.x) - zc.rawX;
      const dz = Number(being.location.y) - zc.rawY;
      tx = zc.x + dx * 1.35;
      tz = zc.z + dz * 1.35;
      ty = zc.y + 4;
    } else if (count === 1) {
      tx = zc.x + zc.radius * 0.24;
      tz = zc.z + zc.radius * 0.22;
    } else {
      const angleOffset = (indexInZone / count) * Math.PI * 2 + 0.35;
      const orbitDist = Math.min(zc.radius * 0.68, Math.max(44, count * 13));
      tx = zc.x + Math.cos(angleOffset) * orbitDist;
      tz = zc.z + Math.sin(angleOffset) * (orbitDist * 0.86);
      if (walkState === "competing_playground") ty = zc.y + 6;
    }

    let rec = state.beingObjects.get(being.id);
    if (!rec) {
      const root = cloneGLB("being") || new THREE.Group();
      root.position.set(tx, ty, tz);
      root.scale.setScalar(25);
      worldGroup.add(root);
      pickableRoots.push(root);

      // Selection ground ring
      const ringGeo = new THREE.RingGeometry(0.45, 0.54, 28);
      ringGeo.rotateX(-Math.PI / 2);
      const ringMat = new THREE.MeshBasicMaterial({
        color: 0xffdfa3,
        side: THREE.DoubleSide,
        transparent: true,
        opacity: 0.0,
      });
      const selRing = new THREE.Mesh(ringGeo, ringMat);
      selRing.position.y = 0.03;
      root.add(selRing);

      const parts = {
        torso: root.getObjectByName("Torso"),
        belly: root.getObjectByName("BellyCore"),
        head: root.getObjectByName("Head"),
        eyeL: root.getObjectByName("EyeL"),
        eyeR: root.getObjectByName("EyeR"),
        earL: root.getObjectByName("EarL"),
        earR: root.getObjectByName("EarR"),
        mouth: root.getObjectByName("Mouth"),
        armL: root.getObjectByName("ArmL"),
        armR: root.getObjectByName("ArmR"),
        legL: root.getObjectByName("LegL"),
        legR: root.getObjectByName("LegR"),
        crown: root.getObjectByName("CrownHalo"),
        organs: [0, 1, 2, 3, 4].map((i) => root.getObjectByName(`OrganOrb${i}`)),
        selRing,
      };

      rec = {
        group: root,
        parts,
        targetPos: new THREE.Vector3(tx, ty, tz),
        phase: Math.random() * Math.PI * 2,
        blinkTimer: 1.4 + Math.random() * 3.0,
        rewardTimer: 0,
        punishTimer: 0,
        speakTimer: 0,
        speed: 0,
        prevRewards: Number(being.rewards ?? 0),
        prevPunishments: Number(being.punishments ?? 0),
        being,
      };
      state.beingObjects.set(being.id, rec);
    } else {
      if (rec.being.zone !== being.zone) {
        triggerFilament(rec.being.zone, being.zone, "#60d9f6");
        triggerRipple(being.zone, "#f6c46d", 1.0);
        state.doorFlashes.set(`${rec.being.zone}:${being.zone}`, 1.0);
      }
      const rNow = Number(being.rewards ?? 0);
      const pNow = Number(being.punishments ?? 0);
      if (rNow > rec.prevRewards) {
        rec.rewardTimer = 3.2;
        spawnFxBurst(tx, ty + 28, tz, "reward");
        playHarmonicChime("reward");
      }
      if (pNow > rec.prevPunishments) {
        rec.punishTimer = 2.8;
        spawnFxBurst(tx, ty + 24, tz, "punish");
      }
      rec.prevRewards = rNow;
      rec.prevPunishments = pNow;
      rec.targetPos.set(tx, ty, tz);
      rec.being = being;
    }

    // Tint organism aura & organs to live mood/vitality
    const pal = moodPalette(being);
    const pCol = new THREE.Color(pal.primary);
    const sCol = new THREE.Color(pal.secondary);
    if (rec.parts.torso?.material) {
      rec.parts.torso.material.color.copy(pCol);
      if (rec.parts.torso.material.emissive) rec.parts.torso.material.emissive.copy(pCol);
    }
    if (rec.parts.armL?.material) rec.parts.armL.material.color.copy(sCol);
    if (rec.parts.armR?.material) rec.parts.armR.material.color.copy(sCol);
    if (rec.parts.legL?.material) rec.parts.legL.material.color.copy(sCol);
    if (rec.parts.legR?.material) rec.parts.legR.material.color.copy(sCol);

    const organs = being.organs || [];
    rec.parts.organs.forEach((orb, idx) => {
      if (!orb?.material) return;
      const vit = Number(organs[idx]?.vitality ?? 0.85);
      const oCol = new THREE.Color(vit > 0.7 ? pal.secondary : "#fb8a70");
      orb.material.color.copy(oCol);
      if (orb.material.emissive) orb.material.emissive.copy(oCol);
    });

    const honor = Number(being.honor ?? 0);
    const label = honor > 0 ? `${being.name || being.id} ★${honor}` : (being.name || being.id);
    tagPickable(rec.group, {
      type: "being",
      id: being.id,
      wx: rec.group.position.x,
      wy: rec.group.position.y + 12,
      wz: rec.group.position.z,
      label,
      story: `${being.name} — ${being.mood_phrase || "quietly present"}`,
      labelYOffset: 28,
    });
  });

  for (const [k, rec] of state.beingObjects.entries()) {
    if (!seen.has(k)) {
      retireWorldRoot(rec.group);
      state.beingObjects.delete(k);
    }
  }
}

function rebuildWorldScene(data) {
  if (!data?.world || !state.assetsReady) return;
  syncZoneNodes();
  syncLands(data.world.zones || []);
  syncPaths(data.world.paths || []);
  syncHomes(data.world.homes || []);
  syncDoors(data.world.doors || []);
  syncPlaygrounds(data.world.playgrounds || [], data.world.competition);
  syncEntities(data.world.entities || []);
  syncBeings(data.beings || []);
}

// ---------------------------------------------------------------------------
// 3D Ripples, Synaptic Filaments & Reward/Punishment Bursts
// ---------------------------------------------------------------------------
function triggerRipple(zoneName, color = "#4fe3c1", strength = 1.0) {
  const zc = getZoneCenter(zoneName);
  const geo = new THREE.RingGeometry(0.82, 1.0, 32);
  geo.rotateX(-Math.PI / 2);
  const mat = new THREE.MeshBasicMaterial({
    color: new THREE.Color(color),
    side: THREE.DoubleSide,
    transparent: true,
    opacity: 0.85,
  });
  const mesh = new THREE.Mesh(geo, mat);
  mesh.position.set(zc.x, zc.y + 2, zc.z);
  mesh.scale.setScalar(zc.radius * 0.25);
  fxGroup.add(mesh);
  state.ripples.push({
    mesh,
    r: zc.radius * 0.25,
    maxR: zc.radius * (1.55 + strength * 0.45),
    alpha: 0.85,
  });
}

function triggerFilament(fromZone, toZone, color = "#f6c46d") {
  const a = getZoneCenter(fromZone);
  const b = getZoneCenter(toZone);
  if (a === b) return;
  const start = new THREE.Vector3(a.x, a.y + 18, a.z);
  const end = new THREE.Vector3(b.x, b.y + 18, b.z);
  const mid = start.clone().lerp(end, 0.5);
  mid.y += 75;
  const curve = new THREE.QuadraticBezierCurve3(start, mid, end);
  const mesh = new THREE.Mesh(
    new THREE.SphereGeometry(4.5, 10, 10),
    new THREE.MeshBasicMaterial({ color: new THREE.Color(color) })
  );
  fxGroup.add(mesh);
  state.filaments.push({ mesh, curve, progress: 0 });
}

function spawnFxBurst(wx, wy, wz, kind = "reward") {
  const mesh = new THREE.Mesh(
    new THREE.OctahedronGeometry(kind === "reward" ? 5.5 : 4.5, 0),
    new THREE.MeshBasicMaterial({
      color: new THREE.Color(kind === "reward" ? "#ffdfa3" : "#fb8a70"),
      transparent: true,
      opacity: 1.0,
    })
  );
  mesh.position.set(wx, wy, wz);
  fxGroup.add(mesh);
  state.fxBursts.push({ mesh, life: 1.0 });
}

// ---------------------------------------------------------------------------
// Projected HTML Label Overlay (Razor-Sharp at 35%-600% Zoom)
// ---------------------------------------------------------------------------
const _projVec = new THREE.Vector3();
const _animFollowTarget = new THREE.Vector3();
const _animDelta = new THREE.Vector3();
const _animCamOffset = new THREE.Vector3();
const _animPrevPos = new THREE.Vector3();
const _animMoveVec = new THREE.Vector3();

function updateFloatingLabels(distToTarget) {
  if (!labelsLayerEl) return;
  const w = window.innerWidth;
  const h = window.innerHeight;
  const isPhone = w <= 760;
  const activeIds = new Set();

  const items = [];
  state.zoneObjects.forEach((rec, key) => {
    items.push({
      key: `zone:${key}`,
      text: rec.node.label,
      x: rec.node.x,
      y: rec.node.y + 20,
      z: rec.node.z - rec.node.radius * 0.72,
      cls: "is-land",
    });
  });

  state.playgroundObjects.forEach((rec, key) => {
    items.push({
      key: `pg:${key}`,
      text: rec.pg.name || "Starlight Arena",
      x: rec.root.position.x,
      y: rec.root.position.y + 34,
      z: rec.root.position.z + 24,
      cls: "is-sub",
    });
  });

  if (!isPhone || distToTarget < 380) {
    state.homeObjects.forEach((rec, key) => {
      items.push({
        key: `home:${key}`,
        text: rec.home.name || "Home",
        x: rec.root.position.x,
        y: rec.root.position.y + 34,
        z: rec.root.position.z,
        cls: "is-sub",
      });
    });
  }

  if (distToTarget < 340) {
    state.doorObjects.forEach((rec, key) => {
      items.push({
        key: `door:${key}`,
        text: rec.door.name || "Door",
        x: rec.root.position.x,
        y: rec.root.position.y + 34,
        z: rec.root.position.z,
        cls: "is-sub",
      });
    });
  }

  state.entityObjects.forEach((rec, key) => {
    const hovered = state.hoveredHit?.type === "entity" && state.hoveredHit?.id === key;
    if (hovered || distToTarget < 290) {
      items.push({
        key: `ent:${key}`,
        text: rec.ent.title || "Wonder",
        x: rec.root.position.x,
        y: rec.root.position.y + 12,
        z: rec.root.position.z,
        cls: "is-sub",
      });
    }
  });

  state.beingObjects.forEach((rec, key) => {
    const honor = Number(rec.being.honor ?? 0);
    const label = honor > 0 ? `${rec.being.name || key} ★${honor}` : (rec.being.name || key);
    items.push({
      key: `being:${key}`,
      text: label,
      x: rec.group.position.x,
      y: rec.group.position.y + 28,
      z: rec.group.position.z,
      cls: state.selectedBeingId === key ? "is-selected" : "",
    });
  });

  items.forEach((item) => {
    _projVec.set(item.x, item.y, item.z).project(camera);
    if (_projVec.z < -1 || _projVec.z > 1) return;
    const sx = (_projVec.x * 0.5 + 0.5) * w;
    const sy = (-_projVec.y * 0.5 + 0.5) * h;
    if (sx < -60 || sx > w + 60 || sy < -40 || sy > h + 40) return;

    activeIds.add(item.key);
    let el = state.labelPool.get(item.key);
    if (!el) {
      el = document.createElement("span");
      el.className = "world-label-tag";
      labelsLayerEl.appendChild(el);
      state.labelPool.set(item.key, el);
    }
    el.className = `world-label-tag ${item.cls}`.trim();
    el.textContent = item.text;
    el.style.transform = `translate3d(${sx.toFixed(1)}px, ${sy.toFixed(1)}px, 0) translate(-50%, -100%)`;
  });

  for (const [key, el] of state.labelPool.entries()) {
    if (!activeIds.has(key)) {
      el.remove();
      state.labelPool.delete(key);
    }
  }
}

// ---------------------------------------------------------------------------
// 60fps Three.js Animation Loop
// ---------------------------------------------------------------------------
let lastFrameTime = performance.now();

function animate(nowMs) {
  requestAnimationFrame(animate);
  if (!renderer || webglContextLost) return;
  const dt = Math.min(0.05, (nowMs - lastFrameTime) * 0.001);
  lastFrameTime = nowMs;
  const t = nowMs * 0.001;

  // Smooth camera transition / Follow Being
  if (state.camera.mode === "follow" && state.selectedBeingId) {
    const bRec = state.beingObjects.get(state.selectedBeingId);
    if (bRec) {
      _animFollowTarget.set(
        bRec.group.position.x,
        bRec.group.position.y + 12,
        bRec.group.position.z
      );
      if (state.camera.lerping) {
        _animDelta.copy(_animFollowTarget).sub(state.camera.targetLook);
        state.camera.targetLook.copy(_animFollowTarget);
        state.camera.targetPos.add(_animDelta);
      } else {
        _animCamOffset.copy(camera.position).sub(controls.target);
        controls.target.lerp(_animFollowTarget, 0.08);
        camera.position.copy(controls.target).add(_animCamOffset);
      }
    }
  }

  if (state.camera.lerping) {
    controls.target.lerp(state.camera.targetLook, 0.12);
    camera.position.lerp(state.camera.targetPos, 0.12);
    if (
      camera.position.distanceTo(state.camera.targetPos) < 0.8 &&
      controls.target.distanceTo(state.camera.targetLook) < 0.5
    ) {
      state.camera.lerping = false;
    }
  }

  controls.update();
  const distToTarget = camera.position.distanceTo(controls.target);
  updateZoomLabel();

  starfield.rotation.y += dt * 0.008;

  // Path motes
  state.pathMotes.forEach((m) => {
    const u = (t * 0.16 + m.offset) % 1;
    m.curve.getPoint(u, m.mesh.position);
  });

  // Floating seed crystals
  state.entityObjects.forEach((rec) => {
    rec.root.position.y = rec.basePos.y + Math.sin(t * 2.1 + rec.phase) * 3.5;
    rec.root.rotation.y = t * 0.9 + rec.phase;
    const ring = rec.root.getObjectByName("CrystalAuraRing");
    if (ring) ring.rotation.z = t * 1.4;
  });

  // Playground beacon crystal spin
  state.playgroundObjects.forEach((rec) => {
    for (let i = 0; i < 4; i += 1) {
      const c = rec.root.getObjectByName(`BeaconCrystal${i}`);
      if (c) c.rotation.y = t * 1.5 + i;
    }
  });

  // Articulated 3D Beings locomotion & anatomy animations
  state.beingObjects.forEach((rec, id) => {
    _animPrevPos.copy(rec.group.position);
    rec.group.position.lerp(rec.targetPos, 0.042);

    const being = rec.being;
    const walkState = String(
      being.location?.walk_state || (String(being.mode || "").includes("SLEEP") ? "resting_home" : "walking_path")
    );
    const isResting = walkState === "resting_home" || String(being.mode || "").includes("SLEEP");
    const isCompeting = walkState === "competing_playground";
    const isWorking = walkState === "crossing_door" || String(being.mode || "") === "DEEP_FOCUS";

    _animMoveVec.copy(rec.group.position).sub(_animPrevPos);
    rec.speed = _animMoveVec.length() / Math.max(0.001, dt);
    const isMoving = rec.speed > 2.0 || walkState === "walking_path" || walkState === "crossing_door";

    // Gentle local stroll when walking_path between polls
    if (walkState === "walking_path" && rec.speed < 2.0) {
      const strollAngle = t * 0.55 + rec.phase;
      rec.group.position.x += Math.cos(strollAngle) * 0.08;
      rec.group.position.z += Math.sin(strollAngle) * 0.08;
    }

    // Face movement direction cleanly
    if (_animMoveVec.lengthSq() > 0.01) {
      const targetYaw = Math.atan2(_animMoveVec.x, _animMoveVec.z);
      rec.group.rotation.y += (targetYaw - rec.group.rotation.y) * 0.12;
    } else if (isCompeting) {
      rec.group.rotation.y = Math.sin(t * 1.1 + rec.phase) * 0.4;
    }

    const anatomy = being.anatomy || {};
    const legStr = Number(anatomy.legs?.strength ?? 0.75);
    const handStr = Number(anatomy.hands?.strength ?? 0.75);
    const earStr = Number(anatomy.ears?.strength ?? 0.7);
    const tongueStr = Number(anatomy.tongue?.strength ?? 0.72);
    const p = rec.parts;

    // Legs stride
    const stride = isResting ? 0 : Math.sin(t * (isMoving ? 6.5 + legStr * 3.0 : 2.2) + rec.phase) * (isMoving ? 0.52 : 0.14);
    if (p.legL) p.legL.rotation.x = isResting ? -0.45 : stride;
    if (p.legR) p.legR.rotation.x = isResting ? -0.45 : -stride;

    // Arms / Hands gesture & celebration
    if (p.armL && p.armR) {
      if (isCompeting || rec.rewardTimer > 0) {
        const wave = Math.sin(t * 6.0 + rec.phase) * 0.35;
        p.armL.rotation.z = -1.2 + wave;
        p.armR.rotation.z = 1.2 - wave;
        p.armL.rotation.x = 0.2;
        p.armR.rotation.x = 0.2;
      } else if (isWorking) {
        p.armL.rotation.x = -0.65 + Math.sin(t * 4.2 + rec.phase) * 0.22;
        p.armR.rotation.x = -0.65 - Math.sin(t * 4.2 + rec.phase) * 0.22;
        p.armL.rotation.z = 0.25;
        p.armR.rotation.z = -0.25;
      } else {
        p.armL.rotation.x = -stride * 0.65;
        p.armR.rotation.x = stride * 0.65;
        p.armL.rotation.z = 0.28;
        p.armR.rotation.z = -0.28;
      }
      const hScale = 0.9 + handStr * 0.25;
      p.armL.scale.setScalar(hScale > 1.05 ? 1.04 : 1.0);
    }

    // Head subtle curiosity & Eye blink
    if (p.head) {
      p.head.rotation.y = Math.sin(t * 0.9 + rec.phase) * 0.18;
      p.head.rotation.x = isResting ? 0.15 : Math.sin(t * 1.4 + rec.phase) * 0.06;
    }
    rec.blinkTimer -= dt;
    if (rec.blinkTimer < -0.14) rec.blinkTimer = 2.4 + Math.random() * 3.0;
    const blinkScale = rec.blinkTimer < 0 ? 0.14 : 1.0;
    if (p.eyeL) p.eyeL.scale.y = blinkScale;
    if (p.eyeR) p.eyeR.scale.y = blinkScale;

    // Ears twitch
    const earTwitch = Math.sin(t * (2.2 + earStr * 1.4) + rec.phase) * 0.12;
    if (p.earL) p.earL.rotation.z = -0.45 + earTwitch;
    if (p.earR) p.earR.rotation.z = 0.45 - earTwitch;

    // Mouth / Tongue speech pulse
    if (rec.speakTimer > 0) rec.speakTimer = Math.max(0, rec.speakTimer - dt);
    const speaking = rec.speakTimer > 0 || (state.selectedBeingId === id && whisperVoiceStateEl.textContent.includes("Speaking"));
    if (p.mouth) {
      const mScale = speaking || (tongueStr > 0.78 && Math.sin(t * 4.5 + rec.phase) > 0.6)
        ? 1.0 + Math.abs(Math.sin(t * 11)) * 0.8
        : 0.6;
      p.mouth.scale.y = mScale;
    }

    // Orbiting 5 vital organs
    p.organs.forEach((orb, idx) => {
      if (!orb) return;
      const oa = t * 1.05 + rec.phase + (idx * Math.PI * 2) / 5;
      orb.position.set(Math.cos(oa) * 0.36, 0.44 + Math.sin(t * 2 + idx) * 0.03, Math.sin(oa) * 0.36);
    });

    // CrownHalo & Selection Ring
    if (rec.rewardTimer > 0) rec.rewardTimer = Math.max(0, rec.rewardTimer - dt);
    if (rec.punishTimer > 0) rec.punishTimer = Math.max(0, rec.punishTimer - dt);
    if (p.crown) {
      p.crown.rotation.z = t * 0.8;
      p.crown.visible = Number(being.honor ?? 0) > 0 || rec.rewardTimer > 0 || state.selectedBeingId === id;
    }
    if (p.selRing?.material) {
      const selected = state.selectedBeingId === id;
      const hovered = state.hoveredHit?.type === "being" && state.hoveredHit?.id === id;
      p.selRing.material.opacity = selected ? 0.85 : hovered ? 0.45 : rec.punishTimer > 0 ? 0.75 : 0.0;
      p.selRing.material.color.set(rec.punishTimer > 0 ? "#fb8a70" : "#ffdfa3");
    }

    // Keep pickable center synced to interpolated world position
    if (rec.group.userData.hitMeta) {
      rec.group.userData.hitMeta.wx = rec.group.position.x;
      rec.group.userData.hitMeta.wy = rec.group.position.y + 12;
      rec.group.userData.hitMeta.wz = rec.group.position.z;
    }
  });

  // Expanding 3D Ripples
  for (let i = state.ripples.length - 1; i >= 0; i -= 1) {
    const rp = state.ripples[i];
    rp.r += 95 * dt;
    rp.alpha *= Math.pow(0.25, dt);
    rp.mesh.scale.setScalar(rp.r);
    rp.mesh.material.opacity = Math.max(0, rp.alpha);
    if (rp.r >= rp.maxR || rp.alpha <= 0.02) {
      fxGroup.remove(rp.mesh);
      rp.mesh.geometry.dispose();
      rp.mesh.material.dispose();
      state.ripples.splice(i, 1);
    }
  }

  // Synaptic filaments
  for (let i = state.filaments.length - 1; i >= 0; i -= 1) {
    const fl = state.filaments[i];
    fl.progress += 1.45 * dt;
    const u = Math.min(1, fl.progress);
    fl.curve.getPoint(u, fl.mesh.position);
    if (fl.progress >= 1.05) {
      fxGroup.remove(fl.mesh);
      fl.mesh.geometry.dispose();
      fl.mesh.material.dispose();
      state.filaments.splice(i, 1);
    }
  }

  // Reward/Punishment bursts
  for (let i = state.fxBursts.length - 1; i >= 0; i -= 1) {
    const fb = state.fxBursts[i];
    fb.life -= dt * 0.9;
    fb.mesh.position.y += 28 * dt;
    fb.mesh.rotation.y += 3 * dt;
    fb.mesh.material.opacity = Math.max(0, fb.life);
    if (fb.life <= 0) {
      fxGroup.remove(fb.mesh);
      fb.mesh.geometry.dispose();
      fb.mesh.material.dispose();
      state.fxBursts.splice(i, 1);
    }
  }

  renderer.render(scene, camera);
  updateFloatingLabels(distToTarget);
}

// ---------------------------------------------------------------------------
// Raycaster Picking, Click, Double-Click & Keyboard Controls
// ---------------------------------------------------------------------------
function isObjectChainVisible(obj) {
  let cur = obj;
  while (cur) {
    if (cur.visible === false) return false;
    cur = cur.parent;
  }
  return true;
}

function raycastHit(clientX, clientY) {
  const rect = canvas.getBoundingClientRect();
  pointerNdc.x = ((clientX - rect.left) / Math.max(1, rect.width)) * 2 - 1;
  pointerNdc.y = -((clientY - rect.top) / Math.max(1, rect.height)) * 2 + 1;
  raycaster.setFromCamera(pointerNdc, camera);

  const hits = raycaster.intersectObjects(pickableRoots, true);
  let bestMeta = null;
  let bestRank = Infinity;
  let bestDist = Infinity;

  for (const h of hits) {
    if (!isObjectChainVisible(h.object)) continue;
    const meta = h.object?.userData?.hitMeta;
    if (!meta) continue;
    const rank = HIT_PRIORITY[meta.type] ?? 9;
    if (rank < bestRank || (rank === bestRank && h.distance < bestDist)) {
      bestRank = rank;
      bestDist = h.distance;
      bestMeta = meta;
    }
  }
  return bestMeta;
}

canvas.addEventListener("pointerdown", (ev) => {
  state.camera.pointerDownPos = { x: ev.clientX, y: ev.clientY, button: ev.button };
});

canvas.addEventListener("pointermove", (ev) => {
  if (ev.buttons !== 0) {
    tooltipEl.classList.add("hidden");
    return;
  }
  const hit = raycastHit(ev.clientX, ev.clientY);
  state.hoveredHit = hit;
  if (hit) {
    canvas.style.cursor = "pointer";
    tooltipEl.textContent = hit.story || hit.label;
    tooltipEl.style.left = `${Math.max(90, Math.min(window.innerWidth - 90, ev.clientX))}px`;
    tooltipEl.style.top = `${Math.max(70, ev.clientY)}px`;
    tooltipEl.classList.remove("hidden");
  } else {
    canvas.style.cursor = state.camera.dragMode === "pan" ? "move" : "grab";
    tooltipEl.classList.add("hidden");
  }
});

canvas.addEventListener("pointerup", (ev) => {
  const down = state.camera.pointerDownPos;
  state.camera.pointerDownPos = null;
  if (!down || ev.button === 2) return;
  if (Math.hypot(ev.clientX - down.x, ev.clientY - down.y) <= 5) {
    const hit = raycastHit(ev.clientX, ev.clientY);
    if (hit) {
      inspectHit(hit, { macro: false });
    }
  }
});

canvas.addEventListener("dblclick", (ev) => {
  const hit = raycastHit(ev.clientX, ev.clientY);
  if (hit) {
    inspectHit(hit, { macro: true });
  } else {
    resetOverview();
  }
});

// ---------------------------------------------------------------------------
// UI Rendering: Narrative, Beings Strip, Vitality, Anatomy & Tapestry
// ---------------------------------------------------------------------------
function renderBeingsStrip(beings) {
  clearEl(beingsStripEl);
  beings.forEach((b) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "being-chip";
    if (state.selectedBeingId === b.id) btn.classList.add("is-selected");

    const orb = document.createElement("span");
    orb.className = "being-chip-orb";
    const pal = moodPalette(b);
    orb.style.background = pal.primary;
    orb.style.boxShadow = `0 0 12px ${pal.primary}`;

    const meta = document.createElement("span");
    meta.className = "being-chip-meta";
    const nameSpan = document.createElement("span");
    nameSpan.className = "being-chip-name";
    nameSpan.textContent = b.name || b.id;
    const moodSpan = document.createElement("span");
    moodSpan.className = "being-chip-mood";
    moodSpan.textContent = b.mood_phrase || "Awake";

    meta.append(nameSpan, moodSpan);
    btn.append(orb, meta);
    btn.addEventListener("click", () => selectBeing(b.id, { speak: true }));
    beingsStripEl.appendChild(btn);
  });
}

function formatShortGpuName(name) {
  if (!name) return "GPU Heart";
  const trimmed = String(name)
    .replace(/\b(NVIDIA|AMD|Intel|GeForce|Radeon)\b/gi, "")
    .replace(/\s+/g, " ")
    .trim();
  return trimmed || String(name).trim() || "GPU Heart";
}

function renderHostVitality(machine) {
  if (!machine) return;
  const hostName = machine.host || "Sanctuary Vessel";
  const vitalityPhrase = machine.vitality_phrase || "Steady & calm";
  vitalityPhraseEl.textContent = vitalityPhrase;
  hostNameHeadingEl.textContent = `${hostName}`;

  const hasMem = machine.mem_used_pct != null && !Number.isNaN(Number(machine.mem_used_pct));
  const memPct = hasMem ? Number(machine.mem_used_pct) : 38;
  const cpuRatio = Number(machine.load_ratio ?? 0.25);
  const cpuPct = Math.min(100, Math.round(cpuRatio * 100));
  const diskPct = Number(machine.disk_used_pct ?? 35);

  setRingFraction(ringMemSmall, RING_RADIUS_SMALL_OUTER, memPct / 100);
  setRingFraction(ringCpuSmall, RING_RADIUS_SMALL_INNER, Math.max(0.08, Math.min(1, cpuRatio)));
  setRingFraction(detailRingCpu, RING_RADIUS_LARGE, Math.max(0.08, Math.min(1, cpuRatio)));
  setRingFraction(detailRingMem, RING_RADIUS_LARGE, memPct / 100);
  setRingFraction(detailRingDisk, RING_RADIUS_LARGE, diskPct / 100);

  metricCpuEl.textContent = `${cpuPct}%`;
  if (machine.mem_used_gb != null && machine.mem_total_gb != null) {
    metricMemEl.textContent = `${Number(machine.mem_used_gb).toFixed(1)} / ${Number(machine.mem_total_gb).toFixed(0)} GB`;
  } else if (hasMem) {
    metricMemEl.textContent = `${Math.round(memPct)}%`;
  } else {
    metricMemEl.textContent = "Clear";
  }

  metricDiskEl.textContent = machine.disk_free_gb != null
    ? `${Number(machine.disk_free_gb).toFixed(0)} GB free`
    : `${Math.round(diskPct)}% used`;

  const gpu = machine.gpu;
  if (gpu && typeof gpu === "object") {
    const gpuUtil = Math.max(0, Math.min(100, Number(gpu.util_pct ?? 0)));
    const gpuShort = formatShortGpuName(gpu.name);
    bioRingGpuEl?.classList.remove("hidden");
    bioRingsGridEl?.classList.add("has-gpu");
    if (detailRingGpu) {
      setRingFraction(detailRingGpu, RING_RADIUS_LARGE, Math.max(0.06, Math.min(1, gpuUtil / 100)));
    }
    const vramStr = gpu.mem_used_mb != null ? `${(Number(gpu.mem_used_mb) / 1024).toFixed(1)} GB` : null;
    const tempStr = gpu.temp_c != null ? `${Math.round(Number(gpu.temp_c))}°C` : null;
    if (metricGpuEl) {
      metricGpuEl.textContent = [ `${Math.round(gpuUtil)}%`, vramStr, tempStr ].filter(Boolean).join(" · ");
    }
    if (metricGpuLabelEl) {
      metricGpuLabelEl.textContent = gpuShort;
    }
    hostVitalityStoryEl.textContent =
      `${hostName} sustains the biosphere with ${machine.cpu_count || 1} breathing cores and its ${gpuShort} heart (${Math.round(gpuUtil)}% flow) — ${vitalityPhrase}.`;
  } else {
    bioRingGpuEl?.classList.add("hidden");
    bioRingsGridEl?.classList.remove("has-gpu");
    hostVitalityStoryEl.textContent =
      `${hostName} sustains the biosphere with ${machine.cpu_count || 1} breathing cores — ${vitalityPhrase}.`;
  }
  metricUptimeEl.textContent = formatDurationNatural(machine.uptime_s);
}

function renderCharacterConstellation(character) {
  clearEl(constellationSvg);
  clearEl(traitsLegendEl);
  const c = {
    caution: Number(character?.caution ?? 0.65),
    curiosity: Number(character?.curiosity ?? 0.6),
    diligence: Number(character?.diligence ?? 0.8),
    altruism: Number(character?.altruism ?? 0.75),
  };

  const cx = 130;
  const cy = 110;
  const maxR = 72;
  const axes = [
    { key: "curiosity", label: "Curiosity", angle: -Math.PI / 2 },
    { key: "altruism", label: "Altruism", angle: 0 },
    { key: "diligence", label: "Diligence", angle: Math.PI / 2 },
    { key: "caution", label: "Caution", angle: Math.PI },
  ];

  const ns = "http://www.w3.org/2000/svg";

  [0.45, 0.75, 1.0].forEach((scale) => {
    const ring = document.createElementNS(ns, "circle");
    ring.setAttribute("cx", cx);
    ring.setAttribute("cy", cy);
    ring.setAttribute("r", (maxR * scale).toFixed(1));
    ring.setAttribute("fill", "none");
    ring.setAttribute("stroke", "rgba(255,255,255,0.08)");
    constellationSvg.appendChild(ring);
  });

  const pts = [];
  axes.forEach((ax) => {
    const val = Math.max(0.1, Math.min(1, c[ax.key]));
    const endX = cx + Math.cos(ax.angle) * maxR;
    const endY = cy + Math.sin(ax.angle) * maxR;
    const line = document.createElementNS(ns, "line");
    line.setAttribute("x1", cx);
    line.setAttribute("y1", cy);
    line.setAttribute("x2", endX.toFixed(1));
    line.setAttribute("y2", endY.toFixed(1));
    line.setAttribute("stroke", "rgba(255,255,255,0.1)");
    constellationSvg.appendChild(line);

    const px = cx + Math.cos(ax.angle) * (maxR * val);
    const py = cy + Math.sin(ax.angle) * (maxR * val);
    pts.push({ px, py, ax, val });

    const lx = cx + Math.cos(ax.angle) * (maxR + 19);
    const ly = cy + Math.sin(ax.angle) * (maxR + 14) + 4;
    const txt = document.createElementNS(ns, "text");
    txt.setAttribute("x", lx.toFixed(1));
    txt.setAttribute("y", ly.toFixed(1));
    txt.setAttribute("text-anchor", "middle");
    txt.setAttribute("fill", "rgba(226, 234, 248, 0.75)");
    txt.setAttribute("font-size", "10.5");
    txt.textContent = ax.label;
    constellationSvg.appendChild(txt);
  });

  const poly = document.createElementNS(ns, "polygon");
  poly.setAttribute("points", pts.map((p) => `${p.px.toFixed(1)},${p.py.toFixed(1)}`).join(" "));
  poly.setAttribute("fill", "rgba(246, 196, 109, 0.22)");
  poly.setAttribute("stroke", "#f6c46d");
  poly.setAttribute("stroke-width", "1.8");
  constellationSvg.appendChild(poly);

  pts.forEach((p) => {
    const star = document.createElementNS(ns, "circle");
    star.setAttribute("cx", p.px.toFixed(1));
    star.setAttribute("cy", p.py.toFixed(1));
    star.setAttribute("r", "4");
    star.setAttribute("fill", "#ffdfa3");
    constellationSvg.appendChild(star);

    const chip = document.createElement("div");
    chip.className = "trait-chip";
    const span = document.createElement("span");
    span.textContent = p.ax.label;
    const strong = document.createElement("strong");
    strong.textContent = `${Math.round(p.val * 100)}%`;
    chip.append(span, strong);
    traitsLegendEl.appendChild(chip);
  });
}

const WEATHER_PROFILES = {
  serene: { label: "Serene", nebulaShift: [0, 0, 0], rimHex: 0x60d9f6, hemiScale: 1.0, sunScale: 1.0 },
  solar_wind: { label: "Solar Wind", nebulaShift: [14, 10, -4], rimHex: 0xf6c46d, hemiScale: 1.05, sunScale: 1.1 },
  scarcity_drought: { label: "Scarcity Drought", nebulaShift: [24, 6, -12], rimHex: 0xfb8a70, hemiScale: 0.9, sunScale: 0.95 },
  entropy_storm: { label: "Entropy Storm", nebulaShift: [22, -4, 18], rimHex: 0xa78bfa, hemiScale: 0.82, sunScale: 0.86 },
  renewal: { label: "Renewal", nebulaShift: [-4, 18, 12], rimHex: 0x4fe3c1, hemiScale: 1.08, sunScale: 1.05 },
};

function resolveWeatherProfile(weather) {
  if (!weather) return null;
  const raw = typeof weather === "string"
    ? weather
    : (weather.kind || weather.state || weather.phase || weather.name || "serene");
  const key = String(raw).trim().toLowerCase().replace(/[\s-]+/g, "_");
  return WEATHER_PROFILES[key] || {
    label: prettifyPhrase(raw),
    nebulaShift: [0, 0, 0],
    rimHex: 0x60d9f6,
    hemiScale: 1.0,
    sunScale: 1.0,
  };
}

function formatWorldBreath(tick, beingCount, weather) {
  const base = `Breath ${tick} · ${beingCount} living ${beingCount === 1 ? "being" : "beings"}`;
  const prof = resolveWeatherProfile(weather);
  return prof ? `${base} · ${prof.label}` : base;
}

function formatToolOrganUsage(info) {
  if (!info || typeof info !== "object") return null;
  const hasStats = info.invocations != null || info.successes != null || info.fatigue != null || info.success_rate != null;
  if (!hasStats) return null;
  const inv = Math.max(0, Math.round(Number(info.invocations ?? 0)));
  let succRatio = 1.0;
  if (info.success_rate != null) {
    const raw = Number(info.success_rate);
    succRatio = raw > 1 ? raw / 100 : raw;
  } else if (inv > 0) {
    succRatio = Number(info.successes ?? inv) / inv;
  }
  const succPct = Math.max(0, Math.min(100, Math.round(succRatio * 100)));
  const rawFat = Number(info.fatigue ?? 0);
  const fatPct = Math.max(0, Math.min(100, Math.round(rawFat <= 1 ? rawFat * 100 : rawFat)));
  return `${inv} ${inv === 1 ? "call" : "calls"} · ${succPct}% · ${fatPct}% fatigue`;
}

function renderLifecycleSection(being, rwData) {
  const lc = rwData?.lifecycle || being.lifecycle || {};
  const ac = rwData?.agent_cell || being.agent_cell || {};
  const isTrueAgent = rwData?.true_agent ?? being.true_agent ?? true;
  const gen = Math.max(1, Math.round(Number(lc.generation ?? 1)));
  const stage = prettifyPhrase(lc.stage || "mature");
  if (drawerTrueAgentBadgeEl) {
    drawerTrueAgentBadgeEl.textContent = `${isTrueAgent ? "True Agent" : "Cell Agent"} · Gen ${gen} · ${stage}`;
  }

  const age = Math.max(0, Math.round(Number(lc.age_ticks ?? being.ticks ?? 0)));
  const maxLife = Math.max(1, Math.round(Number(lc.max_lifespan ?? 600)));
  const lifeRatio = Math.max(0.04, Math.min(1, age / maxLife));
  if (drawerLifespanLabelEl) {
    drawerLifespanLabelEl.textContent = `Age ${age} / ${maxLife}`;
  }
  if (drawerLifespanFillEl) {
    drawerLifespanFillEl.style.width = `${Math.round(lifeRatio * 100)}%`;
  }

  if (drawerLifecycleMetricsEl) {
    clearEl(drawerLifecycleMetricsEl);
    const fitRaw = Number(lc.fitness_ema ?? 0.85);
    const fitPct = Math.max(0, Math.min(100, Math.round(fitRaw <= 1 ? fitRaw * 100 : fitRaw)));
    const muts = Math.max(0, Math.round(Number(lc.mutations_count ?? 0)));
    const loops = Math.max(0, Math.round(Number(ac.agent_loops ?? lc.agent_loops ?? 0)));
    const calls = Math.max(0, Math.round(Number(ac.tool_calls ?? 0)));

    const chips = [
      { text: `Fitness · ${fitPct}%`, cls: fitPct >= 65 ? "honor-chip is-gold" : "honor-chip is-coral" },
      { text: `Mutations · ${muts}`, cls: "honor-chip" },
      { text: `Cell-Agent · ${loops} loops · ${calls} tools`, cls: "honor-chip" },
    ];
    if (lc.offspring_count > 0) {
      chips.push({ text: `Offspring · ${lc.offspring_count}`, cls: "honor-chip is-gold" });
    }
    chips.forEach((c) => {
      const el = document.createElement("span");
      el.className = c.cls;
      el.textContent = c.text;
      drawerLifecycleMetricsEl.appendChild(el);
    });
  }
}

function renderAnatomySection(being, rwData) {
  const baseAnatomy = being.anatomy || {};
  const rwAnatomy = rwData?.anatomy || {};
  const homeLabel = being.home?.name || being.home?.label || (typeof being.home === "string" ? prettifyPhrase(being.home) : `${prettifyZone(being.zone)} Hearth`);
  const walkPhrase = prettifyPhrase(being.location?.walk_state || "exploring");
  drawerLifePlaceEl.textContent = being.action_story
    ? `${being.action_story} Home: ${homeLabel}.`
    : `Home: ${homeLabel} · Currently ${walkPhrase.toLowerCase()} in ${prettifyZone(being.zone)}.`;

  clearEl(drawerAnatomyListEl);
  const parts = [
    { key: "eyes", title: "Eyes (Inspect)", fallback: "Observant eyes watching the horizon." },
    { key: "ears", title: "Ears (Listen)", fallback: "Attentive ears listening for soft signals." },
    { key: "tongue", title: "Tongue (Speak)", fallback: "Gentle voice sharing clarity with peers." },
    { key: "hands", title: "Hands (Execute)", fallback: "Steady hands crafting sparks and repairs." },
    { key: "legs", title: "Legs (Traverse)", fallback: "Sure-footed legs walking paths and doorways." },
  ];

  parts.forEach((p) => {
    const info = { ...(baseAnatomy[p.key] || {}), ...(rwAnatomy[p.key] || {}) };
    const str = Math.max(0.1, Math.min(1, Number(info.strength ?? 0.72)));
    const row = document.createElement("div");
    row.className = "anatomy-row";

    const head = document.createElement("div");
    head.className = "anatomy-row-head";
    const nameEl = document.createElement("span");
    nameEl.textContent = p.title;
    const valEl = document.createElement("span");
    valEl.className = "anatomy-strength";
    valEl.textContent = `${Math.round(str * 100)}%`;
    head.append(nameEl, valEl);

    const story = document.createElement("p");
    story.className = "anatomy-story";
    story.textContent = info.role_story || info.story || p.fallback;

    const track = document.createElement("div");
    track.className = "confidence-glow-track";
    const fill = document.createElement("div");
    fill.className = "confidence-glow-fill";
    fill.style.width = `${Math.round(str * 100)}%`;
    track.appendChild(fill);

    row.append(head, story, track);

    const toolUsage = formatToolOrganUsage(info);
    if (toolUsage) {
      const meta = document.createElement("p");
      meta.className = "anatomy-tool-meta";
      meta.textContent = toolUsage;
      row.appendChild(meta);
    }

    drawerAnatomyListEl.appendChild(row);
  });

  clearEl(drawerHonorLedgerEl);
  const honor = Number(being.honor ?? 0);
  const rewards = Number(being.rewards ?? 0);
  const punishments = Number(being.punishments ?? 0);

  const honorChip = document.createElement("span");
  honorChip.className = "honor-chip is-gold";
  honorChip.textContent = `Honor · ${honor}`;

  const rewardChip = document.createElement("span");
  rewardChip.className = "honor-chip is-gold";
  rewardChip.textContent = `Rewards · ${rewards}`;

  const penChip = document.createElement("span");
  penChip.className = punishments > 0 ? "honor-chip is-coral" : "honor-chip";
  penChip.textContent = punishments > 0 ? `Gentle Corrections · ${punishments}` : "Clear Standing";

  drawerHonorLedgerEl.append(honorChip, rewardChip, penChip);
}

function renderBeingDrawer() {
  const beings = state.universe?.beings || [];
  const being = beings.find((b) => b.id === state.selectedBeingId);
  if (!being) {
    sanctuaryHudEl?.classList.remove("drawer-open");
    beingDrawerEl.classList.add("hidden");
    return;
  }

  beingDrawerEl.classList.remove("hidden");
  const pal = moodPalette(being);
  drawerMoodAuraEl.style.background = `radial-gradient(circle, ${pal.secondary}, ${pal.primary})`;
  drawerMoodAuraEl.style.boxShadow = `0 0 22px ${pal.primary}`;

  drawerZoneRoleEl.textContent = `${prettifyZone(being.zone)} · ${prettifyPhrase(being.role || "Steward")}`;
  drawerBeingNameEl.textContent = being.name || being.id;
  drawerMoodPhraseEl.textContent = being.mood_phrase || "Quietly attentive";

  const rwData = state.selectedBeingWorld;
  const activeSoul = rwData?.soul || being.soul || {};
  const activeChar = rwData?.character || being.character;
  const activeOrgans = rwData?.organs || being.organs;
  const activeBeliefs = rwData?.beliefs || being.beliefs || [];

  const karmaVal = activeSoul.karma ?? 1.0;
  const honorVal = being.honor ?? 0;
  drawerKarmaPillEl.textContent = `Honor ${honorVal} · Karma ${Number(karmaVal).toFixed(1)}`;

  renderLifecycleSection(being, rwData);
  renderAnatomySection(being, rwData);

  const callingRaw = String(activeSoul.calling || "steward").replace(/_/g, " ").trim();
  const callingSentence = callingRaw.includes(" ")
    ? callingRaw
    : `to care for this sanctuary as ${callingRaw}`;
  drawerSoulCallingEl.textContent = `"My calling is ${callingSentence} — keeping harmony across the living habitats."`;

  clearEl(drawerConscienceEl);
  const conscienceList =
    activeSoul.conscience_phrases && activeSoul.conscience_phrases.length
      ? activeSoul.conscience_phrases
      : (activeSoul.conscience || ["do_no_harm", "preserve_owner_sovereignty", "truth_before_action"]).map(prettifyPhrase);
  conscienceList.forEach((item) => {
    const seal = document.createElement("span");
    seal.className = "conscience-seal";
    seal.textContent = String(item);
    drawerConscienceEl.appendChild(seal);
  });

  renderCharacterConstellation(activeChar);

  const fuelPct = being.fuel_pct != null ? Math.round(Number(being.fuel_pct)) : 90;
  drawerVitalityWhisperEl.textContent = being.memory_mb != null
    ? `Vital reserve at ${fuelPct}% · Vessel memory aura ${Number(being.memory_mb).toFixed(0)} MB`
    : `Vital reserve at ${fuelPct}% across five living organs`;

  clearEl(drawerOrgansEl);
  const fallbackOrgans = [
    { name: "perception", label: "Perception", vitality: 0.92 },
    { name: "deliberation", label: "Deliberation", vitality: 0.88 },
    { name: "memory", label: "Memory", vitality: 0.9 },
    { name: "action", label: "Action", vitality: 0.86 },
    { name: "defense", label: "Defense", vitality: 0.95 },
  ];
  const organs = (activeOrgans && activeOrgans.length ? activeOrgans : fallbackOrgans).slice(0, 5);
  organs.forEach((org) => {
    const rawVit = Number(org.vitality ?? org.health ?? 0.88);
    const vit = Math.max(0.05, Math.min(1, rawVit > 1 ? rawVit / 100 : rawVit));
    const petal = document.createElement("div");
    petal.className = "organ-petal";
    if (org.story) petal.title = org.story;

    const orb = document.createElement("span");
    orb.className = "organ-orb";
    const color = vit > 0.7 ? "#4fe3c1" : vit > 0.4 ? "#f6c46d" : "#fb8a70";
    orb.style.background = `radial-gradient(circle, #ffffff, ${color})`;
    orb.style.boxShadow = `0 0 ${Math.round(8 + vit * 12)}px ${color}`;

    const name = document.createElement("span");
    name.className = "organ-name";
    name.textContent = org.label || org.name || "organ";
    const pct = document.createElement("span");
    pct.className = "organ-vitality";
    pct.textContent = `${Math.round(vit * 100)}%`;

    petal.append(orb, name, pct);
    drawerOrgansEl.appendChild(petal);
  });

  clearEl(drawerBeliefsEl);
  if (!activeBeliefs.length) {
    const empty = document.createElement("p");
    empty.className = "horizon-whisper";
    empty.textContent = "Still forming gentle impressions from its surroundings.";
    drawerBeliefsEl.appendChild(empty);
  } else {
    activeBeliefs.slice(0, 6).forEach((bl) => {
      const card = document.createElement("div");
      card.className = "belief-card";
      const story = document.createElement("p");
      story.className = "belief-story";
      story.textContent = bl.story || prettifyPhrase(bl.proposition);
      const track = document.createElement("div");
      track.className = "confidence-glow-track";
      const fill = document.createElement("div");
      fill.className = "confidence-glow-fill";
      const conf = Math.max(0.05, Math.min(1, Number(bl.confidence ?? 0.6)));
      fill.style.width = `${Math.round(conf * 100)}%`;
      track.appendChild(fill);
      card.append(story, track);
      drawerBeliefsEl.appendChild(card);
    });
  }

  clearEl(drawerObservablesEl);
  const bw = rwData?.body_world || rwData;
  if (bw) {
    drawerWorldHorizonEl.textContent =
      bw.story ||
      `Looking out from ${prettifyZone(bw.frame_origin || being.zone)}, sensing ${(bw.observables || []).length} quiet ripples nearby.`;
    (bw.observables || []).slice(0, 5).forEach((obs) => {
      const item = document.createElement("div");
      item.className = "observable-card";
      item.textContent =
        obs.story ||
        obs.title ||
        `Noticing ${prettifyPhrase(obs.kind || "presence")} in ${prettifyZone(obs.zone || being.zone)}`;
      drawerObservablesEl.appendChild(item);
    });
  } else {
    drawerWorldHorizonEl.textContent = `Attuning to ${being.name}'s local horizon…`;
  }
}

function renderTapestry() {
  const insights = state.universe?.evolution_insights || [];
  if (insights.length && evolutionInsightBannerEl) {
    const latest = insights[insights.length - 1];
    if (latest?.sentence) {
      evolutionInsightBannerEl.textContent = latest.sentence;
      evolutionInsightBannerEl.classList.remove("hidden");
    }
  }

  const chapters = state.universe?.chronicle?.chapters;
  const list = chapters && chapters.length ? chapters : DEFAULT_CHAPTERS;

  clearEl(chaptersTimelineEl);
  list.forEach((ch) => {
    const card = document.createElement("article");
    card.className = "chapter-card";
    if (ch.era) {
      const era = document.createElement("span");
      era.className = "chapter-era";
      era.textContent = ch.era;
      card.appendChild(era);
    }
    const head = document.createElement("div");
    head.className = "chapter-head";
    const h3 = document.createElement("h3");
    h3.className = "chapter-title";
    h3.textContent = ch.title || ch.name;
    const status = document.createElement("span");
    status.className = "chapter-status";
    status.textContent = ch.status || "Woven & alive";
    head.append(h3, status);

    const p = document.createElement("p");
    p.className = "chapter-story";
    p.textContent = ch.summary || ch.story || ch.description || "";
    card.append(head, p);

    if (ch.essence) {
      const essence = document.createElement("p");
      essence.className = "chapter-essence";
      essence.textContent = ch.essence;
      card.appendChild(essence);
    }
    chaptersTimelineEl.appendChild(card);
  });

  const events = state.universe?.chronicle?.events || [];
  clearEl(eventsChronicleEl);
  if (!events.length) {
    const empty = document.createElement("p");
    empty.className = "tapestry-intro";
    empty.textContent = "The sanctuary rests in quiet stillness; new story moments will appear here as they happen.";
    eventsChronicleEl.appendChild(empty);
    return;
  }

  events
    .slice()
    .reverse()
    .forEach((ev) => {
      const beat = document.createElement("div");
      beat.className = "event-beat";
      const dot = document.createElement("span");
      dot.className = "event-tone-dot";
      const color = toneColor(ev.tone);
      dot.style.background = color;
      dot.style.boxShadow = `0 0 12px ${color}`;

      const copy = document.createElement("div");
      const sentence = document.createElement("p");
      sentence.className = "event-sentence";
      sentence.textContent = ev.sentence || ev.story || "A gentle ripple passed through the sanctuary.";
      const meta = document.createElement("span");
      meta.className = "event-meta";
      const who = ev.who ? `${ev.who} · ` : "";
      const where = ev.where ? `${prettifyZone(ev.where)} · ` : "";
      meta.textContent = `${who}${where}Breath ${ev.tick ?? 0}`;

      copy.append(sentence, meta);
      beat.append(dot, copy);
      eventsChronicleEl.appendChild(beat);
    });
}

function updateZoneDropdown(zones) {
  if (!zones || !zones.length) return;
  const current = sparkZoneEl.value;
  clearEl(sparkZoneEl);
  zones.forEach((z) => {
    const opt = document.createElement("option");
    opt.value = z.name;
    opt.textContent = z.label || prettifyZone(z.name);
    sparkZoneEl.appendChild(opt);
  });
  if (zones.some((z) => z.name === current)) {
    sparkZoneEl.value = current;
  }
}

function applyDaylightSky(daylight, weather) {
  if (daylight == null || Number.isNaN(Number(daylight))) return;
  const d = Math.max(0, Math.min(1, Number(daylight)));
  const dawnMix = Math.sin(d * Math.PI);
  const wProf = resolveWeatherProfile(weather) || WEATHER_PROFILES.serene;

  hemiLight.intensity = (0.78 + d * 0.45) * wProf.hemiScale;
  sunLight.intensity = (1.45 + d * 0.75) * wProf.sunScale;
  sunLight.color.setRGB(1.0, 0.88 + d * 0.08, 0.72 + d * 0.22);
  rimLight.color.setHex(wProf.rimHex);
  if (renderer) renderer.toneMappingExposure = 1.05 + d * 0.18;

  if (nebulaEl) {
    const [sr, sg, sb] = wProf.nebulaShift;
    const clampCh = (v) => Math.max(0, Math.min(255, Math.round(v)));
    const topR = clampCh(5 + dawnMix * 16 + sr);
    const topG = clampCh(8 + d * 12 + dawnMix * 6 + sg);
    const topB = clampCh(20 + d * 24 + sb);
    nebulaEl.style.background = `radial-gradient(circle at 50% 42%, rgb(${clampCh(topR + 8)}, ${clampCh(topG + 12)}, ${clampCh(topB + 28)}) 0%, rgb(${topR}, ${topG}, ${topB}) 74%)`;
    nebulaEl.style.opacity = String((0.88 + dawnMix * 0.12).toFixed(2));
  }
}

function renderCompetitionBanner(world) {
  const comp = world?.competition;
  const isActive = Boolean(comp && (comp.active || comp.status === "active"));
  competitionBannerEl.classList.remove("hidden");
  competitionBannerEl.classList.toggle("is-live", isActive);
  if (isActive) {
    const leaders = (comp.leaderboard || []).slice(0, 2).map((l) => l.name).filter(Boolean);
    const leaderTxt = leaders.length ? ` · Leading: ${leaders.join(", ")}` : "";
    competitionTextEl.textContent = `${comp.title || "Starlight Harmony Trial"}${leaderTxt}`;
  } else {
    competitionTextEl.textContent = "Starlight Arena · Trial Podium";
  }
  renderPlaygroundPopover();
  renderOpsInboxPill(world);
}

function renderOpsInboxPill(world) {
  if (!opsInboxBtn || !opsInboxTextEl) return;
  const q = world?.ops_queue || {};
  const items = Array.isArray(q.items) ? q.items : [];
  const pendingCount = Number(
    q.pending != null ? q.pending : items.filter((i) => i.status === "pending_approval").length
  );
  opsInboxTextEl.textContent = pendingCount > 0 ? `Ops Queue · ${pendingCount} Pending` : "Ops Queue";
  opsInboxBtn.classList.toggle("has-pending", pendingCount > 0);
  if (opsInboxOrbEl) {
    opsInboxOrbEl.className = pendingCount > 0 ? "pill-orb amber-orb" : "pill-orb emerald-orb";
  }
}

async function respondToOpsProposal(opId, kind) {
  const actionLabel = kind === "ops_approve" ? "Approving and executing" : "Rejecting";
  sparkFeedbackEl.textContent = `${actionLabel} proposal ${opId}…`;
  try {
    const res = await fetch("/api/pulse", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        zone: "hub",
        kind,
        op_id: opId,
        spark: kind === "ops_approve" ? `Owner approved ${opId}` : `Owner rejected ${opId}`,
      }),
    });
    const result = await res.json().catch(() => ({}));
    if (!res.ok || result.ok === false) {
      throw new Error(result.error || "Operation decision failed");
    }
    const opRes = result.ops_result || {};
    const status = opRes.status || (kind === "ops_approve" ? "executed" : "rejected");
    sparkFeedbackEl.textContent =
      result.acknowledgment || `Operation ${opId} → ${prettifyPhrase(status)}.`;
    await refreshUniverse();
    openPlaceInspector({ type: "ops", diagnostic: state.latestOpsDiagnostic });
  } catch (err) {
    sparkFeedbackEl.textContent = err?.message || "Could not process operation decision.";
  }
}

function renderPlaygroundPopover() {
  if (!playgroundPopoverEl || playgroundPopoverEl.classList.contains("hidden")) return;
  const world = state.universe?.world || {};
  const comp = world.competition;
  const isActive = Boolean(comp && (comp.active || comp.status === "active"));

  podiumTitleEl.textContent = comp?.title || "Starlight Arena Podium";
  podiumStoryEl.textContent =
    comp?.story ||
    "Companions gather in Starlight Arena to test kindness, grace, and swift teamwork.";
  if (isActive && comp?.ticks_remaining != null) {
    podiumCountdownEl.textContent = `${comp.ticks_remaining} breaths left`;
  } else if (comp?.winner_name) {
    podiumCountdownEl.textContent = `Crowned · ${comp.winner_name}`;
  } else {
    podiumCountdownEl.textContent = isActive ? "Trial Live" : "Open Stage";
  }

  if (podiumLineageNoteEl) {
    const offspringList = Array.isArray(world.offspring) ? world.offspring : [];
    const lineageEvents = Array.isArray(world.lineage_events) ? world.lineage_events : [];
    const offspringCount = offspringList.length || (typeof world.offspring === "number" ? world.offspring : 0);
    const latestEvt = lineageEvents.length ? lineageEvents[lineageEvents.length - 1] : null;
    if (offspringCount > 0 || latestEvt) {
      let latestText = "";
      if (typeof latestEvt === "string") {
        latestText = latestEvt;
      } else if (latestEvt && typeof latestEvt === "object") {
        const parents = Array.isArray(latestEvt.parents)
          ? latestEvt.parents.join(" × ")
          : [latestEvt.parent_a, latestEvt.parent_b].filter(Boolean).join(" × ");
        latestText =
          latestEvt.sentence ||
          latestEvt.story ||
          [latestEvt.child_id, parents ? `from ${parents}` : "", latestEvt.generation ? `Gen ${latestEvt.generation}` : ""]
            .filter(Boolean)
            .join(" · ");
      }
      const parts = [];
      if (offspringCount > 0) parts.push(`${offspringCount} dynamic offspring`);
      if (latestText) parts.push(`Latest lineage: ${latestText}`);
      podiumLineageNoteEl.textContent = parts.join(" · ");
      podiumLineageNoteEl.classList.remove("hidden");
    } else {
      podiumLineageNoteEl.classList.add("hidden");
    }
  }

  clearEl(playgroundPodiumEl);
  const board = (comp?.podium && comp.podium.length ? comp.podium : comp?.leaderboard) || [];
  if (!board.length) {
    const empty = document.createElement("p");
    empty.className = "horizon-whisper";
    empty.textContent = "Start a friendly trial to see companions shine on the podium.";
    playgroundPodiumEl.appendChild(empty);
  } else {
    board.slice(0, 5).forEach((entry, idx) => {
      const row = document.createElement("div");
      row.className = "podium-row";
      const left = document.createElement("span");
      left.className = "podium-rank";
      const rank = entry.rank ?? idx + 1;
      const medal = rank === 1 ? "★ " : rank === 2 ? "✦ " : `${rank}. `;
      left.textContent = `${medal}${entry.name || entry.id}`;
      const right = document.createElement("span");
      right.className = "podium-score";
      right.textContent = `${Number(entry.score ?? 0).toFixed(2)} radiance`;
      row.append(left, right);
      playgroundPodiumEl.appendChild(row);
    });
  }

  clearEl(playgroundRewardsListEl);
  const rlog = state.universe?.rewards_log || [];
  if (!rlog.length) {
    const empty = document.createElement("p");
    empty.className = "horizon-whisper";
    empty.textContent = "Honor rewards and gentle guidance moments will gather here.";
    playgroundRewardsListEl.appendChild(empty);
  } else {
    rlog
      .slice(-5)
      .reverse()
      .forEach((item) => {
        const row = document.createElement("div");
        row.className = "podium-reward-row";
        if (item.kind === "punishment") row.classList.add("is-punishment");
        const txt = document.createElement("span");
        txt.textContent = item.sentence || `${item.who || "Companion"} received ${item.kind || "honor"}.`;
        row.appendChild(txt);
        playgroundRewardsListEl.appendChild(row);
      });
  }
}

function openPlaygroundPopover(anchorEl = competitionBannerEl, { forceOpen = false } = {}) {
  const willOpen = forceOpen ? true : playgroundPopoverEl.classList.contains("hidden");
  playgroundPopoverEl.classList.toggle("hidden", !willOpen);
  competitionBannerEl.setAttribute("aria-expanded", String(willOpen));
  if (willOpen) {
    voicePopoverEl.classList.add("hidden");
    voicePillBtn.setAttribute("aria-expanded", "false");
    vitalityPopoverEl.classList.add("hidden");
    vitalityPillBtn.setAttribute("aria-expanded", "false");
    closePlacePopover();
    renderPlaygroundPopover();
    positionPopoverInViewport(playgroundPopoverEl, anchorEl || competitionBannerEl);
  }
}

function appendInspectorListItem(listWrap, badgeText, bodyText, toneClass = "") {
  const card = document.createElement("div");
  card.className = "research-finding-item";
  if (badgeText) {
    const cite = document.createElement("span");
    cite.className = `research-cite${toneClass ? ` ${toneClass}` : ""}`;
    cite.textContent = badgeText;
    card.appendChild(cite);
  }
  const body = document.createElement("div");
  body.textContent = bodyText;
  card.appendChild(body);
  listWrap.appendChild(card);
}

function addPlaceMetaChip(text, toneClass = "") {
  const chip = document.createElement("span");
  chip.className = `honor-chip${toneClass ? ` ${toneClass}` : ""}`;
  chip.textContent = text;
  placeMetaEl.appendChild(chip);
}

function addPlaceActionBtn(label, cls, onClick) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = cls;
  btn.textContent = label;
  btn.addEventListener("click", onClick);
  placeActionsEl.appendChild(btn);
}

function openPlaceInspector(hit) {
  if (!hit) return;
  tooltipEl.classList.add("hidden");
  state.activePlace = hit;
  voicePopoverEl.classList.add("hidden");
  voicePillBtn.setAttribute("aria-expanded", "false");
  vitalityPopoverEl.classList.add("hidden");
  vitalityPillBtn.setAttribute("aria-expanded", "false");
  playgroundPopoverEl.classList.add("hidden");
  competitionBannerEl.setAttribute("aria-expanded", "false");

  clearEl(placeMetaEl);
  clearEl(placeChildrenEl);
  clearEl(placeActionsEl);

  const beings = state.universe?.beings || [];
  const homes = state.universe?.world?.homes || [];
  const doors = state.universe?.world?.doors || [];

  if (hit.type === "door" && hit.door) {
    const door = hit.door;
    const guarded = String(door.state || "open").toLowerCase() === "guarded";
    placeEyebrowEl.textContent = "Luminous Doorway";
    placeTitleEl.textContent = door.name || "Realm Doorway";
    placeStoryEl.textContent =
      door.story ||
      `Connects ${prettifyZone(door.zone_a || "hub")} and ${prettifyZone(door.zone_b || "frontier")}.`;
    addPlaceMetaChip(`${prettifyZone(door.zone_a)} ↔ ${prettifyZone(door.zone_b)}`);
    addPlaceMetaChip(guarded ? "Guarded Seal" : "Open Passage", guarded ? "is-coral" : "is-gold");
    addPlaceMetaChip(`Crossings · ${door.crossings ?? 0}`);
    if (door.last_crosser_name || door.last_crosser) {
      addPlaceMetaChip(`Last traveler · ${door.last_crosser_name || door.last_crosser}`);
    }
    addPlaceActionBtn(guarded ? "Open Passage" : "Toggle Seal", "glow-btn small-glow", async () => {
      await toggleDoor(door);
      const refreshed = (state.universe?.world?.doors || []).find((d) => d.id === door.id) || door;
      openPlaceInspector({ ...hit, door: refreshed });
    });
    addPlaceActionBtn("Zoom Closer (4.2x)", "ghost-btn small-ghost", () => focusWorldPoint(hit.wx, hit.wy, hit.wz, 4.2));
    addPlaceActionBtn("Overview", "ghost-btn small-ghost", resetOverview);
  } else if (hit.type === "home" && hit.home) {
    const home = hit.home;
    placeEyebrowEl.textContent = `${prettifyZone(home.zone)} Hearth`;
    placeTitleEl.textContent = home.name || "Sanctuary Home";
    placeStoryEl.textContent = home.story || "A cozy hearth where companions dream and restore vitality.";
    if (home.warmth != null) addPlaceMetaChip(`Hearth Warmth · ${Math.round(Number(home.warmth) * 100)}%`, "is-gold");

    const residents = Array.isArray(home.residents) && home.residents.length
      ? beings.filter((b) => home.residents.includes(b.id))
      : beings.filter((b) => b.home?.id === home.id || b.zone === home.zone);
    addPlaceMetaChip(`${residents.length} ${residents.length === 1 ? "Resident" : "Residents"}`);
    residents.forEach((b) => {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = "place-chip-btn";
      chip.textContent = `${b.name} (${b.mood_phrase || "resting"})`;
      chip.addEventListener("click", () => selectBeing(b.id, { speak: true }));
      placeChildrenEl.appendChild(chip);
    });
    addPlaceActionBtn("Zoom Closer (4.0x)", "ghost-btn small-ghost", () => focusWorldPoint(hit.wx, hit.wy, hit.wz, 4.0));
    addPlaceActionBtn("Overview", "ghost-btn small-ghost", resetOverview);
  } else if (hit.type === "zone" && hit.zone) {
    const zone = hit.zone;
    const zName = zone.name;
    placeEyebrowEl.textContent = "Living Habitat";
    placeTitleEl.textContent = zone.label || prettifyZone(zName);
    placeStoryEl.textContent = zone.story || "A breathing sanctuary plateau sustained by flowing light.";
    if (zone.energy_pct != null) addPlaceMetaChip(`Vitality · ${Math.round(Number(zone.energy_pct))}%`, "is-gold");
    if (zone.calmness != null) addPlaceMetaChip(`Calmness · ${Math.round(Number(zone.calmness) * 100)}%`);
    if (zone.mood) addPlaceMetaChip(zone.mood);

    beings.filter((b) => b.zone === zName).forEach((b) => {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = "place-chip-btn";
      chip.textContent = b.name;
      chip.addEventListener("click", () => selectBeing(b.id, { speak: true }));
      placeChildrenEl.appendChild(chip);
    });
    homes.filter((h) => h.zone === zName).forEach((h) => {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = "place-chip-btn";
      chip.textContent = `Home: ${h.name}`;
      chip.addEventListener("click", () => {
        const c = resolvePlaceWorldCoords(h, zName, 0);
        inspectHit({ type: "home", home: h, wx: c.x, wy: c.y, wz: c.z });
      });
      placeChildrenEl.appendChild(chip);
    });
    doors.filter((d) => d.zone_a === zName || d.zone_b === zName).forEach((d) => {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = "place-chip-btn";
      chip.textContent = `Door: ${d.name}`;
      chip.addEventListener("click", () => {
        const a = getZoneCenter(d.zone_a);
        const b = getZoneCenter(d.zone_b);
        inspectHit({ type: "door", door: d, wx: (a.x + b.x) * 0.5, wy: (a.y + b.y) * 0.5 + 8, wz: (a.z + b.z) * 0.5 });
      });
      placeChildrenEl.appendChild(chip);
    });

    addPlaceActionBtn("Send Spark Here", "glow-btn small-glow", () => {
      sparkZoneEl.value = zName;
      closePlacePopover();
      sparkInputEl.focus();
    });
    addPlaceActionBtn("Zoom Closer (3.2x)", "ghost-btn small-ghost", () => focusWorldPoint(hit.wx, hit.wy, hit.wz, 3.2));
    addPlaceActionBtn("Overview", "ghost-btn small-ghost", resetOverview);
  } else if (hit.type === "entity" && hit.entity) {
    const ent = hit.entity;
    placeEyebrowEl.textContent = `${prettifyZone(ent.zone)} · Thought Spark`;
    placeTitleEl.textContent = ent.title || "Drifting Wonder";
    placeStoryEl.textContent = ent.story || ent.body || "A luminous spark floating through the habitat.";
    addPlaceMetaChip(`State · ${prettifyPhrase(ent.state || "open")}`, "is-gold");
    if (ent.mood) addPlaceMetaChip(ent.mood);
    (ent.labels || []).forEach((lb) => addPlaceMetaChip(lb));
    addPlaceActionBtn("Zoom Closer (4.2x)", "ghost-btn small-ghost", () => focusWorldPoint(hit.wx, hit.wy, hit.wz, 4.2));
    addPlaceActionBtn("Overview", "ghost-btn small-ghost", resetOverview);
  } else if (hit.type === "research" && hit.brief) {
    const brief = hit.brief;
    const archived = Array.isArray(state.universe?.world?.research_briefs)
      ? state.universe.world.research_briefs
      : [];
    const findings = Array.isArray(brief.findings) ? brief.findings : [];
    placeEyebrowEl.textContent = "Deep Research · Grounded Brief";
    placeTitleEl.textContent = brief.question || "Sanctuary Investigation";
    placeStoryEl.textContent =
      brief.summary ||
      "Grounded synthesis gathered through sandboxed Eyes & Tongue research organs.";

    addPlaceMetaChip(brief.model_used || "deterministic", "is-gold");
    if (brief.confidence != null) {
      const confRaw = Number(brief.confidence);
      const confPct = Math.round(confRaw <= 1 ? confRaw * 100 : confRaw);
      addPlaceMetaChip(`Confidence · ${confPct}%`);
    }
    addPlaceMetaChip(`${findings.length} ${findings.length === 1 ? "Finding" : "Findings"}`);
    if (archived.length > 0) {
      addPlaceMetaChip(`${archived.length} Archived`);
    }

    const listWrap = document.createElement("div");
    listWrap.className = "research-findings-list";
    if (!findings.length) {
      const empty = document.createElement("p");
      empty.className = "horizon-whisper";
      empty.textContent = "No direct file citations matched this question yet.";
      listWrap.appendChild(empty);
    } else {
      findings.slice(0, 6).forEach((f) => {
        const citeText = typeof f === "string"
          ? ""
          : (f.citation || (f.path ? `${f.path}${f.line ? `:${f.line}` : ""}` : ""));
        const bodyText = typeof f === "string"
          ? f
          : (f.detail || f.finding || f.summary || f.excerpt || f.claim || JSON.stringify(f));
        appendInspectorListItem(listWrap, citeText, bodyText);
      });
    }
    const gaps = Array.isArray(brief.gaps) ? brief.gaps : [];
    if (gaps.length) {
      const gapNote = document.createElement("p");
      gapNote.className = "horizon-whisper";
      gapNote.textContent = `Open notes: ${gaps.slice(0, 2).join(" · ")}`;
      listWrap.appendChild(gapNote);
    }
    placeChildrenEl.appendChild(listWrap);

    if (archived.length > 1) {
      const idx = archived.findIndex((b) => b.question === brief.question && b.summary === brief.summary);
      const prevIdx = idx > 0 ? idx - 1 : archived.length - 1;
      addPlaceActionBtn("Previous Brief", "ghost-btn small-ghost", () => {
        openPlaceInspector({ type: "research", brief: archived[prevIdx] });
      });
    }
    addPlaceActionBtn("Overview", "ghost-btn small-ghost", resetOverview);
  } else if (hit.type === "plan" && hit.plan) {
    const plan = hit.plan;
    const archived = Array.isArray(state.universe?.world?.plan_briefs)
      ? state.universe.world.plan_briefs
      : [];
    const steps = Array.isArray(plan.steps) ? plan.steps : [];
    placeEyebrowEl.textContent = "Planning Cell · Action Plan";
    placeTitleEl.textContent = plan.goal || "Sanctuary Execution Plan";
    placeStoryEl.textContent =
      plan.summary ||
      "Structured multi-step plan synthesized from grounded repository research.";

    addPlaceMetaChip(plan.model_used || "qwen2.5:7b", "is-gold");
    if (plan.risk != null) {
      const riskTxt = typeof plan.risk === "number"
        ? `Risk · ${Math.round(plan.risk <= 1 ? plan.risk * 100 : plan.risk)}%`
        : `Risk · ${prettifyPhrase(String(plan.risk))}`;
      addPlaceMetaChip(riskTxt, String(plan.risk).toLowerCase() === "high" ? "is-coral" : "");
    }
    addPlaceMetaChip(`${steps.length} ${steps.length === 1 ? "Step" : "Steps"}`);
    if (plan.confidence != null) {
      const cRaw = Number(plan.confidence);
      addPlaceMetaChip(`Confidence · ${Math.round(cRaw <= 1 ? cRaw * 100 : cRaw)}%`);
    }

    const listWrap = document.createElement("div");
    listWrap.className = "research-findings-list";
    if (!steps.length) {
      const empty = document.createElement("p");
      empty.className = "horizon-whisper";
      empty.textContent = "No discrete file steps required for this goal.";
      listWrap.appendChild(empty);
    } else {
      steps.slice(0, 6).forEach((s, idx) => {
        const badge = `Step ${s.id ?? idx + 1}${s.target_file ? ` · ${s.target_file}` : ""}`;
        const parts = [s.title || s.action || "Inspect and refine target"];
        if (s.acceptance) parts.push(`Acceptance: ${s.acceptance}`);
        appendInspectorListItem(listWrap, badge, parts.join(" — "), "is-amber");
      });
    }
    placeChildrenEl.appendChild(listWrap);

    if (archived.length > 1) {
      const idx = archived.findIndex((p) => p.goal === plan.goal && p.summary === plan.summary);
      const prevIdx = idx > 0 ? idx - 1 : archived.length - 1;
      addPlaceActionBtn("Previous Plan", "ghost-btn small-ghost", () => {
        openPlaceInspector({ type: "plan", plan: archived[prevIdx] });
      });
    }
    addPlaceActionBtn("Overview", "ghost-btn small-ghost", resetOverview);
  } else if (hit.type === "code" && hit.report) {
    const report = hit.report;
    const archived = Array.isArray(state.universe?.world?.code_reports)
      ? state.universe.world.code_reports
      : [];
    const edits = Array.isArray(report.edits) ? report.edits : [];
    const verification = report.verification || {};
    const passed = Boolean(verification.passed ?? verification.ok ?? report.passed);
    const rolledBack = Boolean(report.rolled_back);

    placeEyebrowEl.textContent = "Coding Sandbox · Build & Verify";
    placeTitleEl.textContent = report.goal || report.plan?.goal || "Sandbox Implementation";
    placeStoryEl.textContent =
      report.summary ||
      report.plan?.summary ||
      "Executed inside an isolated temporary sandbox copy so the live repository stays untouched.";

    addPlaceMetaChip(report.model_used || "qwen2.5-coder:7b", "is-gold");
    addPlaceMetaChip(passed ? "Verification · PASSED" : "Verification · FAILED", passed ? "is-gold" : "is-coral");
    if (rolledBack) addPlaceMetaChip("Rolled Back", "is-coral");
    addPlaceMetaChip(`${edits.length} ${edits.length === 1 ? "Edit" : "Edits"}`);

    const listWrap = document.createElement("div");
    listWrap.className = "research-findings-list";

    if (rolledBack) {
      appendInspectorListItem(
        listWrap,
        "Rolled Back",
        "Sandbox checks failed after editing; automatic rollback restored the workspace cleanly.",
        "is-coral"
      );
    }

    const verLabel = `${passed ? "PASSED" : "FAILED"}${verification.cmd_kind ? ` · ${verification.cmd_kind}` : ""}`;
    const verDetail = verification.summary || verification.output || verification.stderr || (passed ? "Allowlisted checks passed inside sandbox." : "Checks flagged an issue.");
    appendInspectorListItem(listWrap, verLabel, String(verDetail).slice(0, 240), passed ? "is-emerald" : "is-coral");

    edits.slice(0, 5).forEach((ed) => {
      const target = ed.rel_path || ed.path || ed.target_file || "sandbox file";
      const summary = ed.summary || ed.action || (ed.applied === false ? "Skipped" : "Applied edit cleanly");
      appendInspectorListItem(listWrap, `Edit · ${target}`, summary, "is-amber");
    });

    if (!edits.length && Array.isArray(report.plan?.steps)) {
      report.plan.steps.slice(0, 4).forEach((s, idx) => {
        appendInspectorListItem(
          listWrap,
          `Step ${s.id ?? idx + 1}${s.target_file ? ` · ${s.target_file}` : ""}`,
          s.title || s.action || "Planned step"
        );
      });
    }
    placeChildrenEl.appendChild(listWrap);

    if (archived.length > 1) {
      const idx = archived.findIndex((r) => r.goal === report.goal);
      const prevIdx = idx > 0 ? idx - 1 : archived.length - 1;
      addPlaceActionBtn("Previous Build", "ghost-btn small-ghost", () => {
        openPlaceInspector({ type: "code", report: archived[prevIdx] });
      });
    }
    addPlaceActionBtn("Overview", "ghost-btn small-ghost", resetOverview);
  } else if (hit.type === "ops") {
    const world = state.universe?.world || {};
    const q = world.ops_queue || {};
    const items = Array.isArray(q.items) ? q.items : [];
    const postmortems = Array.isArray(world.postmortems) ? world.postmortems : [];
    const pendingItems = items.filter((i) => i.status === "pending_approval");
    const historyItems = items.filter((i) => i.status !== "pending_approval").slice(-4).reverse();
    const diag = hit.diagnostic || state.latestOpsDiagnostic;

    placeEyebrowEl.textContent = "Safe Operations · Owner Governance";
    placeTitleEl.textContent = "Ops Health & Approval Queue";
    placeStoryEl.textContent =
      "Read-only diagnostics and Owner-gated operational actions with post-op verification and automatic rollback.";

    addPlaceMetaChip(`${pendingItems.length} Pending`, pendingItems.length > 0 ? "is-coral" : "is-gold");
    if (q.executed != null) addPlaceMetaChip(`${q.executed} Executed`);
    if (q.rolled_back) addPlaceMetaChip(`${q.rolled_back} Rolled Back`, "is-coral");
    if (postmortems.length) addPlaceMetaChip(`${postmortems.length} Postmortems`);

    const listWrap = document.createElement("div");
    listWrap.className = "research-findings-list";

    if (diag) {
      const diagOk = Boolean(diag.ok ?? diag.healthy ?? true);
      const svcMap = diag.services && typeof diag.services === "object" && !Array.isArray(diag.services)
        ? Object.entries(diag.services).map(([k, v]) => `${k}:${v}`).join(", ")
        : Array.isArray(diag.services)
          ? diag.services.map((s) => `${s.name || s.unit}:${s.state || s.status || "ok"}`).join(", ")
          : "";
      const detailParts = [
        diag.summary || (diagOk ? `Host ${diag.host || "sanctuary"} healthy.` : "Diagnostic reported warnings."),
        diag.disk_free_gb != null ? `Disk ${Number(diag.disk_free_gb).toFixed(1)} GB free` : "",
        diag.disk_pct != null ? `Disk ${Number(diag.disk_pct).toFixed(1)}% used` : "",
        diag.mem_used_pct != null ? `RAM ${Math.round(Number(diag.mem_used_pct))}%` : "",
        diag.load_1m != null ? `Load ${Number(diag.load_1m).toFixed(2)}` : "",
        svcMap,
      ].filter(Boolean);
      appendInspectorListItem(
        listWrap,
        `Health Check · ${diagOk ? "HEALTHY" : "CHECK"}`,
        detailParts.join(" · "),
        diagOk ? "is-emerald" : "is-coral"
      );
    }

    if (!pendingItems.length) {
      appendInspectorListItem(
        listWrap,
        "Approval Queue Clear",
        "No pending proposals right now. Use Propose Operation in the bottom bar to queue a safe action.",
        "is-emerald"
      );
    } else {
      pendingItems.forEach((op) => {
        const oid = op.op_id || op.id;
        const card = document.createElement("div");
        card.className = "research-finding-item";
        const badge = document.createElement("span");
        badge.className = "research-cite is-amber";
        badge.textContent = `Pending · ${op.action_kind || "action"}${op.target ? ` (${op.target})` : ""}`;
        card.appendChild(badge);

        const body = document.createElement("div");
        const riskTxt = op.risk != null ? ` · Risk ${Math.round(Number(op.risk) * 100)}%` : "";
        body.textContent = `${op.title || oid}: ${op.rationale || "Awaiting Trust.OWNER decision."}${riskTxt}`;
        card.appendChild(body);

        if (op.payload && op.payload.git_diff) {
          const pre = document.createElement("pre");
          pre.style.cssText = "margin-top:6px;padding:6px 8px;border-radius:8px;background:rgba(5,8,20,0.65);font-size:0.68rem;max-height:110px;overflow:auto;white-space:pre-wrap;";
          pre.textContent = String(op.payload.git_diff).slice(0, 600);
          card.appendChild(pre);
        }

        const btnRow = document.createElement("div");
        btnRow.className = "ops-item-actions";
        const approveBtn = document.createElement("button");
        approveBtn.type = "button";
        approveBtn.className = "glow-btn small-glow";
        approveBtn.textContent = "Approve & Run";
        approveBtn.addEventListener("click", () => respondToOpsProposal(oid, "ops_approve"));

        const rejectBtn = document.createElement("button");
        rejectBtn.type = "button";
        rejectBtn.className = "ghost-btn small-ghost";
        rejectBtn.textContent = "Reject";
        rejectBtn.addEventListener("click", () => respondToOpsProposal(oid, "ops_reject"));

        btnRow.append(approveBtn, rejectBtn);
        card.appendChild(btnRow);
        listWrap.appendChild(card);
      });
    }

    historyItems.forEach((op) => {
      const oid = op.op_id || op.id;
      const st = String(op.status || "executed");
      const tone = st === "rolled_back" || st === "rejected" ? "is-coral" : "is-emerald";
      appendInspectorListItem(
        listWrap,
        `${prettifyPhrase(st)} · ${op.action_kind || oid}`,
        op.title || op.rationale || "Recorded operation outcome.",
        tone
      );
    });

    postmortems.slice(-3).reverse().forEach((pm) => {
      const lessons = Array.isArray(pm.lessons) ? pm.lessons.join(" · ") : (pm.lessons || "");
      appendInspectorListItem(
        listWrap,
        `Postmortem · ${pm.op_id || pm.id || "incident"}`,
        `${pm.cause || "Post-op health check failed"}${pm.rollback_ok ? " (Rollback verified)" : ""}${lessons ? ` — ${lessons}` : ""}`,
        "is-coral"
      );
    });

    placeChildrenEl.appendChild(listWrap);
    addPlaceActionBtn("Run Health Check", "glow-btn small-glow", () => {
      sparkKindEl.value = "ops_diagnose";
      sparkForm.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    });
    addPlaceActionBtn("Overview", "ghost-btn small-ghost", resetOverview);
  } else if (hit.type === "memory") {
    const mstats = hit.stats || state.universe?.world?.memory_stats || {};
    const hits = Array.isArray(hit.hits) ? hit.hits : [];
    placeEyebrowEl.textContent = "Long-Term Episodic Memory · SQLite FTS5";
    placeTitleEl.textContent = `Recall: "${hit.query || "Episodes"}"`;
    placeStoryEl.textContent =
      `Persistent knowledge across restarts (${mstats.total_count ?? hits.length} stored episode(s)).`;
    addPlaceMetaChip(`${hits.length} Recalled`, "is-emerald");
    if (mstats.total_count != null) addPlaceMetaChip(`${mstats.total_count} Total Stored`, "is-gold");

    const listWrap = document.createElement("div");
    listWrap.className = "research-findings-list";
    if (!hits.length) {
      appendInspectorListItem(
        listWrap,
        "No Matching Episodes",
        "Run Deep Research, Plan Task, Sandbox Code, or Ops actions to build persistent sanctuary memory.",
        "is-gold"
      );
    } else {
      hits.forEach((ep) => {
        const tone = ep.outcome === "rolled_back" || ep.outcome === "failed" ? "is-coral" : "is-emerald";
        appendInspectorListItem(
          listWrap,
          `${String(ep.kind || "episode").toUpperCase()} · ${ep.title || "Untitled"}`,
          ep.summary || "Stored episode.",
          tone
        );
      });
    }
    placeChildrenEl.appendChild(listWrap);
    addPlaceActionBtn("Overview", "ghost-btn small-ghost", resetOverview);
  } else if (hit.type === "swarm") {
    const sw = hit.swarm || state.universe?.world?.swarm?.latest || {};
    const graph = sw.graph || {};
    const nodes = Array.isArray(graph.nodes) ? graph.nodes : [];
    placeEyebrowEl.textContent = "Swarm Execution Graph";
    placeTitleEl.textContent = `Swarm (${graph.mode || "full"} · ${nodes.length} stages)`;
    placeStoryEl.textContent = graph.goal || "End-to-end team orchestration graph across SDLC stages.";
    const listWrap = document.createElement("div");
    listWrap.className = "place-children-list";
    if (!nodes.length) {
      const empty = document.createElement("div");
      empty.className = "inspector-empty";
      empty.textContent = "No swarm runs yet. Choose Swarm Graph and click Send a Spark.";
      listWrap.appendChild(empty);
    } else {
      nodes.forEach((n) => {
        // ADR-0036: a stage with no worker finishes but did nothing; never show it as plain "completed".
        const simulated = n.status === "completed" && n.output && n.output.simulated;
        const statusText = simulated ? "simulated (nothing done)" : n.status;
        listWrap.appendChild(
          makeChip(
            `${n.stage} [${n.role}]`,
            `${statusText} · ${n.duration_ms ?? 0}ms`,
            () => {}
          )
        );
      });
    }
    placeChildrenEl.appendChild(listWrap);
    addPlaceActionBtn("Overview", "ghost-btn small-ghost", resetOverview);
  } else if (hit.type === "traces") {
    const tsum = hit.trace_spans || state.universe?.world?.trace_spans || {};
    const spans = Array.isArray(tsum.recent) ? tsum.recent : [];
    placeEyebrowEl.textContent = "Execution Span Tracer";
    placeTitleEl.textContent = "Live Execution Traces";
    placeStoryEl.textContent =
      `Latency & outcome breakdown across Research, Planning, Coding, and Ops (${tsum.total_spans ?? spans.length} spans).`;
    addPlaceMetaChip(`${tsum.total_spans ?? spans.length} Spans`, "is-emerald");
    if (tsum.avg_ms != null) addPlaceMetaChip(`Avg ${tsum.avg_ms} ms`, "is-gold");
    if (tsum.errors) addPlaceMetaChip(`${tsum.errors} Errors`, "is-coral");

    const listWrap = document.createElement("div");
    listWrap.className = "research-findings-list";
    if (!spans.length) {
      appendInspectorListItem(
        listWrap,
        "No Spans Recorded Yet",
        "Run Deep Research, Plan Task, or Sandbox Code to inspect step latency.",
        "is-gold"
      );
    } else {
      spans.slice(0, 8).forEach((sp) => {
        const tone = sp.status === "ok" ? "is-emerald" : "is-coral";
        appendInspectorListItem(
          listWrap,
          `${sp.name || sp.kind} · ${sp.duration_ms ?? 0} ms`,
          `${sp.kind || "span"} · status=${sp.status || "ok"}${sp.error ? ` (${sp.error})` : ""}`,
          tone
        );
      });
    }
    placeChildrenEl.appendChild(listWrap);
    addPlaceActionBtn("Overview", "ghost-btn small-ghost", resetOverview);
  }

  if (hit.type === "zone") {
    const briefs = state.universe?.world?.research_briefs;
    const plans = state.universe?.world?.plan_briefs;
    const codes = state.universe?.world?.code_reports;
    if (Array.isArray(briefs) && briefs.length) {
      addPlaceActionBtn(`Research Briefs (${briefs.length})`, "ghost-btn small-ghost", () => {
        openPlaceInspector({ type: "research", brief: briefs[briefs.length - 1] });
      });
    }
    if (Array.isArray(plans) && plans.length) {
      addPlaceActionBtn(`Plans (${plans.length})`, "ghost-btn small-ghost", () => {
        openPlaceInspector({ type: "plan", plan: plans[plans.length - 1] });
      });
    }
    if (Array.isArray(codes) && codes.length) {
      addPlaceActionBtn(`Sandbox Builds (${codes.length})`, "ghost-btn small-ghost", () => {
        openPlaceInspector({ type: "code", report: codes[codes.length - 1] });
      });
    }
  }

  placePopoverEl.classList.remove("hidden");
  syncInspectorOpenClass();
  positionPopoverInViewport(placePopoverEl, competitionBannerEl);
}

function inspectHit(hit, { macro = false } = {}) {
  if (!hit) return;
  tooltipEl.classList.add("hidden");
  if (hit.type === "being") {
    selectBeing(hit.id, { speak: true, minZoom: macro ? 4.0 : 2.4 });
  } else if (hit.type === "door" && hit.door) {
    focusWorldPoint(hit.wx, hit.wy, hit.wz, macro ? 4.2 : 3.1);
    openPlaceInspector(hit);
  } else if (hit.type === "home" && hit.home) {
    focusWorldPoint(hit.wx, hit.wy, hit.wz, macro ? 4.0 : 2.9);
    openPlaceInspector(hit);
  } else if (hit.type === "zone" && hit.zone) {
    focusWorldPoint(hit.wx, hit.wy, hit.wz, macro ? 3.2 : 1.85);
    openPlaceInspector(hit);
  } else if (hit.type === "entity" && hit.entity) {
    focusWorldPoint(hit.wx, hit.wy, hit.wz, macro ? 4.2 : 3.4);
    openPlaceInspector(hit);
  } else if (hit.type === "playground") {
    focusWorldPoint(hit.wx, hit.wy, hit.wz, macro ? 3.6 : 2.35, "arena");
    openPlaygroundPopover(competitionBannerEl, { forceOpen: true });
  }
}

async function toggleDoor(door) {
  if (!door) return;
  const doorId = door.id || door.name;
  const zone = door.zone_a || door.zone || "hub";
  const flashKey = `${door.zone_a || ""}:${door.zone_b || ""}`;
  state.doorFlashes.set(flashKey, 1.0);
  triggerRipple(zone, "#ffdfa3", 1.15);
  playHarmonicChime("spark");
  sparkFeedbackEl.textContent = `Adjusting guardian seal on ${door.name || "the doorway"}…`;

  try {
    const res = await fetch("/api/pulse", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ zone, spark: door.name || doorId, kind: "door", door_id: doorId }),
    });
    const result = await res.json().catch(() => ({}));
    if (!res.ok || result.ok === false) throw new Error(result.error || "Door unchanged");
    sparkFeedbackEl.textContent = result.acknowledgment || `${door.name || "Doorway"} updated.`;
    if (state.speechEnabled && result.spoken_reply) {
      speakText(result.spoken_reply);
    }
    await refreshUniverse();
  } catch (err) {
    sparkFeedbackEl.textContent = err?.message || "Could not adjust that doorway right now.";
  }
}

async function triggerTrialPulse(customTitle = "Starlight Harmony Trial") {
  sparkFeedbackEl.textContent = "Opening a Playground Trial in Starlight Arena…";
  triggerRipple("playground", "#f6c46d", 1.45);
  triggerFilament("hub", "playground", "#ffdfa3");
  playHarmonicChime("reward");

  try {
    const res = await fetch("/api/pulse", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ zone: "playground", spark: customTitle, kind: "competition" }),
    });
    const result = await res.json().catch(() => ({}));
    if (!res.ok || result.ok === false) throw new Error(result.error || "Trial paused");
    sparkInputEl.value = "";
    sparkFeedbackEl.textContent = result.acknowledgment || "A friendly Playground Trial has begun!";
    if (state.speechEnabled && result.spoken_reply) {
      speakText(result.spoken_reply);
    }
    await refreshUniverse();
  } catch (err) {
    sparkFeedbackEl.textContent = err?.message || "Could not start the Playground Trial right now.";
  }
}

async function triggerBreedPulse() {
  if (podiumLineageNoteEl) {
    podiumLineageNoteEl.textContent = "Weaving champion traits into a new generation…";
    podiumLineageNoteEl.classList.remove("hidden");
  }
  triggerRipple("playground", "#a78bfa", 1.45);
  triggerFilament("hub", "playground", "#ffdfa3");
  playHarmonicChime("reward");

  try {
    const res = await fetch("/api/pulse", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ zone: "playground", spark: "Breed sanctuary champions", kind: "breed" }),
    });
    const result = await res.json().catch(() => ({}));
    if (!res.ok || result.ok === false) throw new Error(result.error || "Breeding paused");
    const msg = result.acknowledgment || result.story || "A new offspring joined the living sanctuary!";
    if (podiumLineageNoteEl) {
      podiumLineageNoteEl.textContent = msg;
      podiumLineageNoteEl.classList.remove("hidden");
    }
    sparkFeedbackEl.textContent = msg;
    if (state.speechEnabled && (result.spoken_reply || result.spoken)) {
      speakText(result.spoken_reply || result.spoken);
    }
    await refreshUniverse();
  } catch (err) {
    const errMsg = err?.message || "Could not breed champions right now.";
    if (podiumLineageNoteEl) {
      podiumLineageNoteEl.textContent = errMsg;
      podiumLineageNoteEl.classList.remove("hidden");
    }
  }
}

// ---------------------------------------------------------------------------
// API Synchronization
// ---------------------------------------------------------------------------
async function fetchBeingWorld(beingId) {
  try {
    const res = await fetch(`/api/beings/${encodeURIComponent(beingId)}/world`, { cache: "no-store" });
    if (!res.ok) return;
    const data = await res.json();
    if (state.selectedBeingId === beingId) {
      state.selectedBeingWorld = data;
      renderBeingDrawer();
    }
  } catch {
    // Non-fatal network pause
  }
}

async function selectBeing(beingId, { speak = false, minZoom = 2.4 } = {}) {
  state.selectedBeingId = beingId;
  state.selectedBeingWorld = null;
  tooltipEl.classList.add("hidden");
  closePlacePopover();
  sanctuaryHudEl?.classList.add("drawer-open");
  playHarmonicChime("select");

  const bRec = state.beingObjects.get(beingId);
  if (bRec) {
    bRec.speakTimer = 2.4;
    triggerRipple(bRec.being.zone || "hub", "#f6c46d", 0.9);
    focusWorldPoint(bRec.group.position.x, bRec.group.position.y + 12, bRec.group.position.z, minZoom, "follow");
  }
  renderBeingsStrip(state.universe?.beings || []);
  renderBeingDrawer();
  await fetchBeingWorld(beingId);

  if (speak && state.speechEnabled && state.selectedBeingWorld?.voice_intro) {
    speakText(state.selectedBeingWorld.voice_intro, { force: true });
  }
}

let isRefreshing = false;

async function refreshUniverse() {
  if (isRefreshing) return;
  isRefreshing = true;
  try {
    const res = await fetch("/api/universe", { cache: "no-store" });
    if (!res.ok) return;
    const data = await res.json();
    const firstLoad = !state.universe;
    state.universe = data;

    rebuildWorldScene(data);
    if (firstLoad) {
      updateZoneDropdown(data.world?.zones || []);
      setCameraMode("iso");
    }

    const tick = data.world?.tick ?? 0;
    const beings = data.beings || [];
    worldBreathEl.textContent = formatWorldBreath(tick, beings.length, data.world?.weather);

    if (data.narrative) {
      narrativeHeadlineEl.textContent = data.narrative.headline || "The sanctuary breathes together.";
      narrativeStoryEl.textContent = data.narrative.story || "";

      const bId = data.narrative.bulletin_id;
      if (bId && bId !== state.lastBulletinId) {
        state.lastBulletinId = bId;
        if (state.speechEnabled && data.narrative.spoken_bulletin) {
          speakText(data.narrative.spoken_bulletin);
        }
      }
    }

    const events = data.chronicle?.events || [];
    events.forEach((ev) => {
      const eid = ev.id || `${ev.tick}:${ev.who}:${ev.where}`;
      if (!state.lastEventIds.has(eid)) {
        state.lastEventIds.add(eid);
        if (!firstLoad) {
          triggerRipple(ev.where || "hub", toneColor(ev.tone), 1.0);
          const major = ["warm", "alert"].includes(String(ev.tone || "").toLowerCase()) ||
            /crowned|honor|trial|door|evolved/i.test(String(ev.sentence || ""));
          if (major && state.speechEnabled && ev.sentence && eid !== state.lastSpokenEventId) {
            state.lastSpokenEventId = eid;
            speakText(ev.sentence);
          }
        }
      }
    });
    if (state.lastTick !== -1 && tick > state.lastTick && !firstLoad) {
      playHarmonicChime("pulse");
    }
    state.lastTick = tick;

    applyDaylightSky(data.world?.daylight, data.world?.weather);
    renderBeingsStrip(beings);
    renderHostVitality(data.machine);
    renderCompetitionBanner(data.world);
    renderTapestry();

    const briefs = data.world?.research_briefs;
    if (Array.isArray(briefs) && briefs.length && !sparkFeedbackEl.textContent) {
      const latest = briefs[briefs.length - 1];
      sparkFeedbackEl.textContent = `${briefs.length} research ${briefs.length === 1 ? "brief" : "briefs"} ready — latest (${latest.model_used || "grounded"}): ${latest.question || latest.summary || ""}`;
    }

    if (state.selectedBeingId) {
      renderBeingDrawer();
      fetchBeingWorld(state.selectedBeingId);
    }
  } catch (err) {
    console.error("Observatory sync:", err);
  } finally {
    isRefreshing = false;
  }
}

// ---------------------------------------------------------------------------
// Interactive Controls & Event Listeners
// ---------------------------------------------------------------------------
camIsoBtn.addEventListener("click", () => resetOverview());
camArenaBtn.addEventListener("click", () => setCameraMode("arena"));
camFollowBtn.addEventListener("click", () => setCameraMode("follow"));
camDragModeBtn.addEventListener("click", () => {
  state.camera.dragMode = state.camera.dragMode === "orbit" ? "pan" : "orbit";
  const isPan = state.camera.dragMode === "pan";
  camDragModeBtn.textContent = isPan ? "Pan" : "Orbit";
  camDragModeBtn.classList.toggle("active", isPan);
  controls.mouseButtons.LEFT = isPan ? THREE.MOUSE.PAN : THREE.MOUSE.ROTATE;
  controls.touches.ONE = isPan ? THREE.TOUCH.PAN : THREE.TOUCH.ROTATE;
  canvas.style.cursor = isPan ? "move" : "grab";
});
camZoomLevelBtn.addEventListener("click", () => resetOverview());
camZoomInBtn.addEventListener("click", () => setZoomFactor(currentZoomFactor() * 1.28));
camZoomOutBtn.addEventListener("click", () => setZoomFactor(currentZoomFactor() / 1.28));

window.addEventListener("keydown", (ev) => {
  const tag = document.activeElement?.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
  if (ev.key === "=" || ev.key === "+") {
    setZoomFactor(currentZoomFactor() * 1.28);
  } else if (ev.key === "-" || ev.key === "_") {
    setZoomFactor(currentZoomFactor() / 1.28);
  } else if (ev.key === "0") {
    resetOverview();
  } else if (ev.key === "Escape") {
    voicePopoverEl.classList.add("hidden");
    vitalityPopoverEl.classList.add("hidden");
    playgroundPopoverEl.classList.add("hidden");
    closePlacePopover();
    tapestryBackdropEl.classList.add("hidden");
    voicePillBtn.setAttribute("aria-expanded", "false");
    vitalityPillBtn.setAttribute("aria-expanded", "false");
    competitionBannerEl.setAttribute("aria-expanded", "false");
  } else if (ev.key === "ArrowUp" || ev.key === "w" || ev.key === "W") {
    panCameraByScreenDelta(0, 48);
  } else if (ev.key === "ArrowDown" || ev.key === "s" || ev.key === "S") {
    panCameraByScreenDelta(0, -48);
  } else if (ev.key === "ArrowLeft" || ev.key === "a" || ev.key === "A") {
    panCameraByScreenDelta(48, 0);
  } else if (ev.key === "ArrowRight" || ev.key === "d" || ev.key === "D") {
    panCameraByScreenDelta(-48, 0);
  }
});

voicePillBtn.addEventListener("click", () => {
  const hidden = voicePopoverEl.classList.toggle("hidden");
  voicePillBtn.setAttribute("aria-expanded", String(!hidden));
  if (!hidden) {
    vitalityPopoverEl.classList.add("hidden");
    vitalityPillBtn.setAttribute("aria-expanded", "false");
    playgroundPopoverEl.classList.add("hidden");
    closePlacePopover();
    competitionBannerEl.setAttribute("aria-expanded", "false");
    populateVoices();
    positionPopoverInViewport(voicePopoverEl, voicePillBtn);
  }
});

voiceCloseBtn.addEventListener("click", () => {
  voicePopoverEl.classList.add("hidden");
  voicePillBtn.setAttribute("aria-expanded", "false");
});

toggleSpeechBtn.addEventListener("click", () => {
  state.speechEnabled = !state.speechEnabled;
  syncVoiceUI();
  if (state.speechEnabled && state.universe?.narrative?.spoken_bulletin) {
    speakText(state.universe.narrative.spoken_bulletin, { force: true });
  } else if (!state.speechEnabled && "speechSynthesis" in window) {
    window.speechSynthesis.cancel();
  }
});

toggleChimesBtn.addEventListener("click", () => {
  state.chimesEnabled = !state.chimesEnabled;
  syncVoiceUI();
  if (state.chimesEnabled) {
    ensureAudioContext();
    playHarmonicChime("spark");
  }
});

speakNowBtn.addEventListener("click", () => {
  const text =
    state.universe?.narrative?.spoken_bulletin ||
    `${narrativeHeadlineEl.textContent}. ${narrativeStoryEl.textContent}`;
  speakText(text, { force: true });
});

muteAllBtn.addEventListener("click", () => {
  state.speechEnabled = false;
  state.chimesEnabled = false;
  if ("speechSynthesis" in window) window.speechSynthesis.cancel();
  syncVoiceUI();
});

voiceSelectEl.addEventListener("change", () => {
  state.selectedVoiceURI = voiceSelectEl.value;
});

vitalityPillBtn.addEventListener("click", () => {
  const hidden = vitalityPopoverEl.classList.toggle("hidden");
  vitalityPillBtn.setAttribute("aria-expanded", String(!hidden));
  if (!hidden) {
    voicePopoverEl.classList.add("hidden");
    voicePillBtn.setAttribute("aria-expanded", "false");
    playgroundPopoverEl.classList.add("hidden");
    closePlacePopover();
    competitionBannerEl.setAttribute("aria-expanded", "false");
    positionPopoverInViewport(vitalityPopoverEl, vitalityPillBtn);
  }
});

competitionBannerEl.addEventListener("click", () => openPlaygroundPopover(competitionBannerEl));

if (opsInboxBtn) {
  opsInboxBtn.addEventListener("click", () => {
    const alreadyOpen = !placePopoverEl.classList.contains("hidden") && state.activePlace?.type === "ops";
    if (alreadyOpen) {
      closePlacePopover();
      state.activePlace = null;
    } else {
      openPlaceInspector({ type: "ops", diagnostic: state.latestOpsDiagnostic });
    }
  });
}

playgroundCloseBtn.addEventListener("click", () => {
  playgroundPopoverEl.classList.add("hidden");
  competitionBannerEl.setAttribute("aria-expanded", "false");
});

podiumRunTrialBtn.addEventListener("click", () => triggerTrialPulse("Starlight Harmony Trial"));
if (podiumBreedBtn) {
  podiumBreedBtn.addEventListener("click", () => triggerBreedPulse());
}
podiumCloseupBtn.addEventListener("click", () => {
  const pg = resolvePlaygroundCoords();
  focusWorldPoint(pg.x, pg.y, pg.z, 3.6, "arena");
});
podiumOverviewBtn.addEventListener("click", resetOverview);

placeCloseBtn.addEventListener("click", () => {
  closePlacePopover();
  state.activePlace = null;
});

beingCloseupBtn.addEventListener("click", () => {
  const bRec = state.beingObjects.get(state.selectedBeingId);
  if (bRec) {
    focusWorldPoint(bRec.group.position.x, bRec.group.position.y + 12, bRec.group.position.z, 4.0, "follow");
  }
});
beingOverviewBtn.addEventListener("click", resetOverview);

vitalityCloseBtn.addEventListener("click", () => {
  vitalityPopoverEl.classList.add("hidden");
  vitalityPillBtn.setAttribute("aria-expanded", "false");
});

drawerCloseBtn.addEventListener("click", () => {
  state.selectedBeingId = null;
  state.selectedBeingWorld = null;
  sanctuaryHudEl?.classList.remove("drawer-open");
  beingDrawerEl.classList.add("hidden");
  renderBeingsStrip(state.universe?.beings || []);
});

hearBeingBtn.addEventListener("click", () => {
  const being = (state.universe?.beings || []).find((b) => b.id === state.selectedBeingId);
  const bRec = state.beingObjects.get(state.selectedBeingId);
  if (bRec) bRec.speakTimer = 3.0;
  const fallback = being
    ? `I am ${being.name}, ${being.mood_phrase || "keeping quiet watch"} in ${prettifyZone(being.zone)}. My calling is ${being.soul?.calling || "steward"}.`
    : "I am listening within the sanctuary.";
  const spoken = state.selectedBeingWorld?.voice_intro || fallback;
  speakText(spoken, { force: true });
});

openTapestryBtn.addEventListener("click", () => {
  renderTapestry();
  tapestryBackdropEl.classList.remove("hidden");
});

closeTapestryBtn.addEventListener("click", () => {
  tapestryBackdropEl.classList.add("hidden");
});

tapestryBackdropEl.addEventListener("click", (ev) => {
  if (ev.target === tapestryBackdropEl) {
    tapestryBackdropEl.classList.add("hidden");
  }
});

tabChaptersBtn.addEventListener("click", () => {
  tabChaptersBtn.classList.add("active");
  tabEventsBtn.classList.remove("active");
  panelChaptersEl.classList.remove("hidden");
  panelEventsEl.classList.add("hidden");
});

tabEventsBtn.addEventListener("click", () => {
  tabEventsBtn.classList.add("active");
  tabChaptersBtn.classList.remove("active");
  panelEventsEl.classList.remove("hidden");
  panelChaptersEl.classList.add("hidden");
});

evolveTraitsBtn.addEventListener("click", async () => {
  tabChaptersBtn.click();
  evolutionInsightBannerEl.textContent = "Testing gentle trait adaptations across the living genome…";
  evolutionInsightBannerEl.classList.remove("hidden");
  playHarmonicChime("spark");
  triggerRipple("hub", "#a78bfa", 1.25);

  try {
    const res = await fetch("/api/pulse", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ zone: "hub", spark: "Gentle evolutionary adaptation", kind: "evolve" }),
    });
    const result = await res.json().catch(() => ({}));
    if (!res.ok || result.ok === false) throw new Error(result.error || "Evolution paused");
    const msg = result.insight || result.acknowledgment || result.story || "Traits refined gracefully while preserving safety.";
    evolutionInsightBannerEl.textContent = msg;
    if (state.speechEnabled && result.spoken_reply) {
      speakText(result.spoken_reply);
    }
    await refreshUniverse();
  } catch (err) {
    evolutionInsightBannerEl.textContent = err?.message || "Adaptation check paused for now.";
  }
});

const SPARK_KIND_CONFIG = {
  curiosity: {
    placeholder: "Whisper a thought into a habitat…",
    defaultText: "",
    progress: () => "Sending your spark across the 3D sanctuary…",
    ripple: "#f6c46d",
  },
  incident: {
    placeholder: "Whisper a quiet concern into a habitat…",
    defaultText: "",
    progress: () => "Sending your spark across the 3D sanctuary…",
    ripple: "#fb8a70",
  },
  train: {
    placeholder: "Optional training focus (or click Send a Spark)…",
    defaultText: (zone) => `Agentic training problem in ${prettifyZone(zone)}`,
    progress: (zone) => `Sending agentic training challenge into ${prettifyZone(zone)}…`,
    ripple: "#60d9f6",
  },
  research: {
    placeholder: "Ask a question about the codebase or cosmos…",
    defaultText: () => "Summarize the repository architecture and safety mechanisms",
    progress: () => "Researching repository evidence with Eyes & Tongue organs…",
    ripple: "#a78bfa",
  },
  plan: {
    placeholder: "Describe a goal to plan across the codebase…",
    defaultText: () => "Plan a safe improvement to sanctuary telemetry",
    progress: () => "Synthesizing a bounded execution plan with Planner (7B)…",
    ripple: "#f6c46d",
  },
  code: {
    placeholder: "Describe a coding & verification goal (isolated sandbox)…",
    defaultText: () => "Implement and verify a small improvement in an isolated sandbox",
    progress: () => "Running Plan → Sandbox Edit → Verification checks…",
    ripple: "#4fe3c1",
  },
  worktree_code: {
    placeholder: "Describe a coding goal on an isolated git worktree branch…",
    defaultText: () => "Add a small verified module in an isolated git worktree",
    progress: () => "Running Worktree Edit → Verify → Queueing Diff for Owner approval…",
    ripple: "#4fe3c1",
  },
  ops_diagnose: {
    placeholder: "Optional host or service focus (or click Send a Spark)…",
    defaultText: () => "Run read-only sanctuary health check",
    progress: () => "Running read-only Ops Health Check…",
    ripple: "#4fe3c1",
  },
  ops_propose: {
    placeholder: "Describe operation proposal (e.g. cleanup_issues, world_choreograph_recovery)…",
    defaultText: () => "world_choreograph_recovery: Gentle sanctuary recovery check",
    progress: () => "Queueing operation proposal for Owner approval…",
    ripple: "#f6c46d",
  },
  memory_search: {
    placeholder: "Search past research, plans, code runs & postmortems…",
    defaultText: () => "postmortem",
    progress: () => "Searching persistent SQLite FTS5 long-term memory…",
    ripple: "#a78bfa",
  },
  traces: {
    placeholder: "Inspect execution span latencies (click Send a Spark)…",
    defaultText: () => "recent spans",
    progress: () => "Collecting live execution span timings…",
    ripple: "#60d9f6",
  },
  swarm: {
    placeholder: "Goal (optional prefix: full:, debug:, release:, audit:)…",
    defaultText: () => "full: verify and maintain bigBangEnv",
    progress: () => "Running end-to-end Swarm execution graph…",
    ripple: "#34d399",
  },
  crew: {
    placeholder: "Goal (optional prefix: engineering:, release:, incident:)…",
    defaultText: () => "engineering: verify and review bigBangEnv",
    progress: () => "Running hierarchical AgenticCrew…",
    ripple: "#fbbf24",
  },
  workflow: {
    placeholder: "Goal (optional prefix: feature-delivery:, release-train:, incident-response:)…",
    defaultText: () => "feature-delivery: verify end-to-end pipeline",
    progress: () => "Executing declarative agentic workflow…",
    ripple: "#c084fc",
  },
};

if (sparkKindEl) {
  sparkKindEl.addEventListener("change", () => {
    const cfg = SPARK_KIND_CONFIG[sparkKindEl.value] || SPARK_KIND_CONFIG.curiosity;
    sparkInputEl.placeholder = cfg.placeholder;
  });
}

sparkForm.addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const rawMessage = sparkInputEl.value.trim();
  const zone = sparkZoneEl.value || "hub";
  const kind = sparkKindEl?.value || "curiosity";
  const cfg = SPARK_KIND_CONFIG[kind] || SPARK_KIND_CONFIG.curiosity;
  const message = rawMessage || (typeof cfg.defaultText === "function" ? cfg.defaultText(zone) : cfg.defaultText);
  if (!message) {
    sparkFeedbackEl.textContent = "Whisper a few words first to send a spark.";
    return;
  }
  sparkFeedbackEl.textContent = cfg.progress(zone);
  triggerRipple(zone, cfg.ripple, 1.35);
  triggerFilament("hub", zone, "#ffdfa3");
  playHarmonicChime("spark");

  try {
    const res = await fetch("/api/pulse", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ zone, spark: message, kind }),
    });
    const result = await res.json().catch(() => ({}));
    if (!res.ok || result.ok === false) {
      throw new Error(result.error || "Pulse paused");
    }
    sparkInputEl.value = "";
    if (kind === "research" && result.research_brief) {
      const brief = result.research_brief;
      sparkFeedbackEl.textContent =
        `Research brief (${brief.model_used || "grounded"}): ${brief.summary || result.acknowledgment || "Completed."}`;
      openPlaceInspector({ type: "research", brief });
    } else if (kind === "plan" && result.plan_brief) {
      const plan = result.plan_brief;
      sparkFeedbackEl.textContent =
        `Plan ready (${plan.model_used || "planner"}): ${plan.summary || result.acknowledgment || "Structured steps ready."}`;
      openPlaceInspector({ type: "plan", plan });
    } else if (kind === "code" && result.code_report) {
      const report = result.code_report;
      const passed = Boolean(report.verification?.passed ?? report.verification?.ok ?? report.passed);
      sparkFeedbackEl.textContent =
        `Sandbox build ${passed ? "PASSED" : "FAILED"}${report.rolled_back ? " (Rolled Back)" : ""} (${report.model_used || "coder"}).`;
      openPlaceInspector({ type: "code", report });
    } else if (kind === "worktree_code" && result.worktree_report) {
      sparkFeedbackEl.textContent = result.acknowledgment || "Worktree diff queued for Owner approval.";
      await refreshUniverse();
      openPlaceInspector({ type: "ops", diagnostic: state.latestOpsDiagnostic });
      return;
    } else if (kind === "ops_diagnose") {
      const diag = result.ops_diagnostic || result.diagnostic || { ok: true, summary: result.acknowledgment };
      state.latestOpsDiagnostic = diag;
      sparkFeedbackEl.textContent = result.acknowledgment || diag.summary || "Ops Health Check completed.";
      await refreshUniverse();
      openPlaceInspector({ type: "ops", diagnostic: diag });
      return;
    } else if (kind === "ops_propose") {
      const prop = result.ops_proposal || result.proposal;
      const pid = prop?.op_id || prop?.id;
      sparkFeedbackEl.textContent =
        result.acknowledgment || (prop ? `Queued pending approval: ${prop.title || pid}` : "Operation queued for Owner approval.");
      await refreshUniverse();
      openPlaceInspector({ type: "ops", diagnostic: state.latestOpsDiagnostic });
      return;
    } else if (kind === "memory_search") {
      sparkFeedbackEl.textContent = result.acknowledgment || "Memory recall completed.";
      openPlaceInspector({
        type: "memory",
        query: result.query || message,
        hits: result.memory_hits || [],
        stats: result.memory_stats || {},
      });
    } else if (kind === "traces") {
      sparkFeedbackEl.textContent = result.acknowledgment || "Trace spans loaded.";
      openPlaceInspector({
        type: "traces",
        trace_spans: result.trace_spans || {},
      });
    } else if (kind === "swarm" || kind === "crew" || kind === "workflow") {
      sparkFeedbackEl.textContent = result.acknowledgment || "Execution graph completed.";
      openPlaceInspector({
        type: "swarm",
        swarm: result.swarm || {},
      });
    } else {
      sparkFeedbackEl.textContent =
        result.acknowledgment || result.story || `Your spark now glows inside ${prettifyZone(zone)}.`;
    }
    if (state.speechEnabled && (result.spoken_reply || result.spoken)) {
      speakText(result.spoken_reply || result.spoken);
    }
    await refreshUniverse();
  } catch (err) {
    sparkFeedbackEl.textContent = err?.message || "The sanctuary could not catch that spark right now.";
  }
});

startTrialBtn.addEventListener("click", () => {
  const customTitle = sparkInputEl.value.trim() || "Starlight Harmony Trial";
  triggerTrialPulse(customTitle);
});

// ---------------------------------------------------------------------------
// Boot
// ---------------------------------------------------------------------------
resizeRenderer();
window.addEventListener("resize", resizeRenderer);
if ("speechSynthesis" in window) {
  populateVoices();
  window.speechSynthesis.onvoiceschanged = populateVoices;
}
syncVoiceUI();
updateZoomLabel();
loadAllAssets();
refreshUniverse();
setInterval(refreshUniverse, POLL_INTERVAL_MS);
requestAnimationFrame(animate);
