"use client";

import { useEffect, useRef, useState } from "react";
import musicKnowledge from "../bicox_models/music_knowledge.json";

type IconName =
  | "grid" | "create" | "lyrics" | "instrument" | "beat" | "vocal" | "globe"
  | "piano" | "mixer" | "master" | "stem" | "folder" | "library" | "users"
  | "trophy" | "human" | "settings" | "subscription" | "search" | "bell"
  | "plus" | "sparkles" | "sliders" | "play" | "headphones" | "download"
  | "more" | "chevron" | "clock" | "globe2" | "pause";

type ModelStatus = {
  id: string;
  name: string;
  available: boolean;
  loaded: boolean;
  reason?: string;
  device?: string;
};

type Account = {
  id: string;
  email: string;
  role: "user" | "admin";
  credits: number;
  plan: "free" | "pro" | "premium" | "platinum" | "admin";
  plan_credits: number | null;
};

type AuthMode = "login" | "register" | "forgot" | "reset";

const PLAN_LABELS: Record<Exclude<Account["plan"], "admin">, string> = {
  free: "Free",
  pro: "Pro",
  premium: "Premium",
  platinum: "Platinum",
};

const TERMS_VERSION = "2027-01-01";

function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  const paths: Record<IconName, React.ReactNode> = {
    grid: <><rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/></>,
    create: <><path d="M12 3v18M3 12h18"/><circle cx="12" cy="12" r="9"/></>,
    lyrics: <><path d="M6 3h12v18H6z"/><path d="M9 7h6M9 11h6M9 15h4"/></>,
    instrument: <><path d="M9 18V5l10-2v13"/><ellipse cx="6" cy="18" rx="3" ry="2"/><ellipse cx="16" cy="16" rx="3" ry="2"/></>,
    beat: <><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="3"/><path d="M12 3v6M12 15v6"/></>,
    vocal: <><rect x="9" y="3" width="6" height="12" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3M8 21h8"/></>,
    globe: <><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a15 15 0 0 1 0 18M12 3a15 15 0 0 0 0 18"/></>,
    piano: <><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M8 5v14M16 5v14M11 5v8M13 5v8M5 13h14"/></>,
    mixer: <><path d="M4 7h16M4 17h16"/><circle cx="9" cy="7" r="2"/><circle cx="15" cy="17" r="2"/></>,
    master: <><path d="M4 16V8M8 19V5M12 16V8M16 20V4M20 16V8"/></>,
    stem: <><circle cx="6" cy="6" r="2"/><circle cx="18" cy="6" r="2"/><circle cx="12" cy="18" r="2"/><path d="M8 6h8M7 8l4 8M17 8l-4 8"/></>,
    folder: <><path d="M3 7h7l2 2h9v10H3z"/></>,
    library: <><path d="M4 4v16M8 4v16M12 4v16M16 4l4 16"/></>,
    users: <><circle cx="9" cy="8" r="3"/><circle cx="17" cy="9" r="2"/><path d="M3 20c0-4 2-7 6-7s6 3 6 7M15 14c3 0 5 2 5 5"/></>,
    trophy: <><path d="M7 3h10v5a5 5 0 0 1-10 0zM7 6H3v2a4 4 0 0 0 4 4M17 6h4v2a4 4 0 0 1-4 4M12 13v5M8 21h8M9 18h6"/></>,
    human: <><circle cx="12" cy="7" r="4"/><path d="M4 21c0-5 3-8 8-8s8 3 8 8"/></>,
    settings: <><circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M19 5l-2 2M7 17l-2 2"/></>,
    subscription: <><rect x="3" y="6" width="18" height="13" rx="3"/><path d="M7 10h10M7 14h6"/></>,
    search: <><circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/></>,
    bell: <><path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4"/></>,
    plus: <><path d="M12 5v14M5 12h14"/></>,
    sparkles: <><path d="m12 3 1.7 4.3L18 9l-4.3 1.7L12 15l-1.7-4.3L6 9l4.3-1.7zM19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z"/></>,
    sliders: <><path d="M4 7h16M4 17h16"/><circle cx="8" cy="7" r="2"/><circle cx="16" cy="17" r="2"/></>,
    play: <path d="m8 5 11 7-11 7z"/>,
    pause: <><path d="M9 5v14M15 5v14"/></>,
    headphones: <><path d="M4 14v-2a8 8 0 0 1 16 0v2"/><rect x="3" y="13" width="5" height="8" rx="2"/><rect x="16" y="13" width="5" height="8" rx="2"/></>,
    download: <><path d="M12 3v12M7 10l5 5 5-5M5 21h14"/></>,
    more: <><circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/></>,
    chevron: <path d="m9 18 6-6-6-6"/>,
    clock: <><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></>,
    globe2: <><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/></>,
  };
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name]}</svg>;
}

function PasswordVisibilityButton({ visible, onToggle }: { visible: boolean; onToggle: () => void }) {
  return (
    <button className="password-visibility" type="button" aria-label={visible ? "Hide password" : "Show password"} aria-pressed={visible} onClick={onToggle}>
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        {visible
          ? <><path d="m3 3 18 18"/><path d="M10.6 10.6a2 2 0 0 0 2.8 2.8"/><path d="M9.9 5.2A10.7 10.7 0 0 1 12 5c6.5 0 10 7 10 7a14.8 14.8 0 0 1-3.1 3.8M6.2 6.2C3.5 8 2 12 2 12s3.5 7 10 7a10.7 10.7 0 0 0 3-.4"/></>
          : <><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/></>}
      </svg>
    </button>
  );
}

const navGroups = [
  { label: "CREATE", items: [
    ["create", "Create Song"], ["lyrics", "AI Lyrics"], ["instrument", "Instrumental Studio"],
    ["beat", "Beat Maker"], ["vocal", "Vocal Studio"], ["globe", "Traditional Music"], ["piano", "Music Composer"],
  ] },
  { label: "PRODUCTION", items: [
    ["mixer", "Mixing Studio"], ["master", "Mastering Studio"], ["stem", "Stem Separator"],
  ] },
  { label: "LIBRARY", items: [
    ["folder", "My Projects"], ["library", "Music Library"], ["users", "Collaborations"], ["trophy", "Competitions"],
  ] },
];

const creationCards: [IconName, string, string, string][] = [
  ["create", "Quick Song", "Create a symbolic composition draft from a short idea", "Popular"],
  ["lyrics", "Lyrics Input", "Add your own draft for prompt conditioning", "Engine needed"],
  ["instrument", "Instrumental", "Create music without vocals", ""],
  ["beat", "Beat Maker", "Draft symbolic drum and note patterns", ""],
];

function Waveform({ active = false, compact = false }: { active?: boolean; compact?: boolean }) {
  const bars = [28,42,58,34,70,48,82,62,36,74,88,52,66,96,44,72,54,84,64,38,76,92,56,68,40,78,60,88,48,72,34,62,80,46,70,58,86,42,66,52,74,38,64,84,56,72,46,68];
  return (
    <div className={`waveform ${compact ? "compact" : ""}`} aria-hidden="true">
      {bars.map((height, i) => <span key={i} className={active && i < 25 ? "played" : ""} style={{ height: `${height}%` }} />)}
    </div>
  );
}

export default function Home() {
  const [prompt, setPrompt] = useState("Create an emotional Kinyarwanda gospel song about hope and gratitude");
  const [generationMode, setGenerationMode] = useState("quick_song");
  const [songTitle, setSongTitle] = useState("");
  const [language, setLanguage] = useState("Kinyarwanda");
  const [styles, setStyles] = useState(["Gospel"]);
  const [styleToAdd, setStyleToAdd] = useState("");
  const [subgenre, setSubgenre] = useState("");
  const [tradition, setTradition] = useState("");
  const [instruments, setInstruments] = useState<string[]>([]);
  const [instrumentToAdd, setInstrumentToAdd] = useState("");
  const [duration, setDuration] = useState("3");
  const [generating, setGenerating] = useState(false);
  const [audioUrl, setAudioUrl] = useState("");
  const [metadata, setMetadata] = useState<{title:string; bpm:number; key:string; model?:string}|null>(null);
  const [modelId, setModelId] = useState("ace-step-1.5");
  const [models, setModels] = useState<ModelStatus[]>([]);
  const [device, setDevice] = useState("checking");
  const [playing, setPlaying] = useState(false);
  const [activeNav, setActiveNav] = useState("Create Song");
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [error, setError] = useState("");
  const [studioNotice, setStudioNotice] = useState("");
  const [search, setSearch] = useState("");
  const [lightMode, setLightMode] = useState(false);
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [bpm, setBpm] = useState("76");
  const [musicalKey, setMusicalKey] = useState("D");
  const [scale, setScale] = useState("minor");
  const [timeSignature, setTimeSignature] = useState("4/4");
  const [songStructure, setSongStructure] = useState("");
  const [lyrics, setLyrics] = useState("");
  const [mood, setMood] = useState("Hopeful");
  const [vocalConfiguration, setVocalConfiguration] = useState("solo_male");
  const [vocalRange, setVocalRange] = useState("baritone");
  const [vocalAgeCategory, setVocalAgeCategory] = useState("youthful_adult");
  const [vocalTone, setVocalTone] = useState("warm");
  const [vocalEnergy, setVocalEnergy] = useState("5");
  const [vocalStyle, setVocalStyle] = useState("soulful");
  const [vocalAccent, setVocalAccent] = useState("Kinyarwanda");
  const [backgroundVocals, setBackgroundVocals] = useState("none");
  const [emotionalIntensity, setEmotionalIntensity] = useState("5");
  const [creativity, setCreativity] = useState("60");
  const [originality, setOriginality] = useState("70");
  const [complexity, setComplexity] = useState("5");
  const [instrumentIntensity, setInstrumentIntensity] = useState("5");
  const [productionQuality, setProductionQuality] = useState("polished");
  const [audioTexture, setAudioTexture] = useState("");
  const [negativeStyles, setNegativeStyles] = useState("");
  const [seed, setSeed] = useState("");
  const [account, setAccount] = useState<Account | null>(null);
  const [maxDurationSeconds, setMaxDurationSeconds] = useState(360);
  const [authLoading, setAuthLoading] = useState(true);
  const [authMode, setAuthMode] = useState<AuthMode>("login");
  const [authEmail, setAuthEmail] = useState("");
  const [authPassword, setAuthPassword] = useState("");
  const [authConfirmPassword, setAuthConfirmPassword] = useState("");
  const [passwordVisible, setPasswordVisible] = useState(false);
  const [confirmPasswordVisible, setConfirmPasswordVisible] = useState(false);
  const [authSubmitting, setAuthSubmitting] = useState(false);
  const [passwordResetToken, setPasswordResetToken] = useState("");
  const [termsAccepted, setTermsAccepted] = useState(false);
  const [registrationStatus, setRegistrationStatus] = useState<"loading" | "enabled" | "disabled" | "unavailable">("loading");
  const [passwordResetEnabled, setPasswordResetEnabled] = useState(false);
  const [authError, setAuthError] = useState("");
  const [authNotice, setAuthNotice] = useState("");
  const [rightsAcknowledged, setRightsAcknowledged] = useState(false);
  const audioRef = useRef<HTMLAudioElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);

  useEffect(() => () => { if (audioUrl) URL.revokeObjectURL(audioUrl); }, [audioUrl]);

  useEffect(() => {
    let active = true;
    const resetToken = new URLSearchParams(window.location.hash.slice(1)).get("password-reset");
    if (resetToken) {
      setPasswordResetToken(resetToken);
      setAuthMode("reset");
      window.history.replaceState(window.history.state, "", `${window.location.pathname}${window.location.search}`);
    }
    Promise.all([
      fetch("/api/auth/me", { cache: "no-store" }),
      fetch("/api/auth/config", { cache: "no-store" }),
    ]).then(async ([session, config]) => {
      if (!active) return;
      if (session.ok) {
        const result: { account: Account } = await session.json();
        if (!resetToken) setAccount(result.account);
      } else if (session.status !== 401) {
        const result: { error?: string } = await session.json().catch(() => ({}));
        setAuthError(result.error || "The account service is unavailable.");
      }
      if (config.ok) {
        const result: { registration_enabled?: boolean; password_reset_enabled?: boolean; max_duration_seconds?: number } = await config.json();
        setRegistrationStatus(result.registration_enabled === true ? "enabled" : "disabled");
        setPasswordResetEnabled(result.password_reset_enabled === true);
        const configuredMaxDuration = result.max_duration_seconds;
        if (typeof configuredMaxDuration === "number" && Number.isInteger(configuredMaxDuration) && configuredMaxDuration >= 30) {
          setMaxDurationSeconds(configuredMaxDuration);
        }
      } else {
        setRegistrationStatus("unavailable");
      }
    }).catch(() => {
      if (active) {
        setRegistrationStatus("unavailable");
        setAuthError("The account service is unavailable.");
      }
    }).finally(() => {
      if (active) setAuthLoading(false);
    });
    return () => { active = false; };
  }, []);

  const durationLimitSeconds = account?.role === "admin"
    ? maxDurationSeconds
    : Math.min(maxDurationSeconds, (account?.credits ?? 0) * 60);
  const durationLimitMinutes = Math.floor(durationLimitSeconds / 30) / 2;

  useEffect(() => {
    function handleShortcut(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        searchRef.current?.focus();
      } else if (event.key === "Escape" && document.activeElement === searchRef.current) {
        setSearch("");
        searchRef.current?.blur();
      }
    }
    window.addEventListener("keydown", handleShortcut);
    return () => window.removeEventListener("keydown", handleShortcut);
  }, []);

  useEffect(() => {
    let active = true;
    const refreshModels = async () => {
      try {
        const response = await fetch("/api/models", { cache: "no-store" });
        if (!response.ok) throw new Error("Could not read BicoX model status.");
        const result: { device?: string; models?: ModelStatus[] } = await response.json();
        if (!active) return;
        setDevice(result.device || "unknown");
        setModels(result.models || []);
      } catch {
        if (!active) return;
        setDevice("unavailable");
        setModels([]);
      }
    };
    void refreshModels();
    const interval = window.setInterval(() => void refreshModels(), 15000);
    return () => {
      active = false;
      window.clearInterval(interval);
    };
  }, []);

  async function generate() {
    if (!prompt.trim()) {
      setError("Describe the song you want BicoX to create.");
      return;
    }
    const durationMinutes = Number(duration);
    const durationSeconds = Math.floor(durationMinutes * 60);
    if (!Number.isFinite(durationMinutes) || durationMinutes < 0.5 || durationSeconds > durationLimitSeconds) {
      setError(durationLimitSeconds < 30
        ? "You need at least one generation credit to create a song."
        : `Duration must be between 0.5 and ${durationLimitMinutes} minutes for this account.`);
      return;
    }
    const tempo = Number(bpm);
    if (!Number.isInteger(tempo) || tempo < 40 || tempo > 240) {
      setError("Tempo must be a whole number between 40 and 240 BPM.");
      return;
    }
    if (seed && (!Number.isInteger(Number(seed)) || Number(seed) < 0 || Number(seed) > 2147483647)) {
      setError("Seed must be a whole number between 0 and 2,147,483,647.");
      return;
    }
    if (!rightsAcknowledged) {
      setError("Confirm that you have permission to submit the lyrics and other material in this request.");
      return;
    }
    setError("");
    setStudioNotice("");
    setGenerating(true);
    const selectedStyles = styles.length ? styles : ["Gospel"];
    try {
      const response = await fetch("/api/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          prompt,
          mode: generationMode,
          songTitle,
          language,
          model: modelId,
          styles: selectedStyles,
          subgenre,
          tradition: tradition || null,
          instruments,
          mood,
          durationSeconds,
          bpm: tempo,
          key: musicalKey,
          scale,
          timeSignature,
          songStructure,
          lyrics,
          vocalConfiguration,
          vocalRange,
          vocalAgeCategory,
          vocalTone,
          vocalEnergy: Number(vocalEnergy),
          vocalStyle,
          vocalAccent,
          backgroundVocals,
          emotionalIntensity: Number(emotionalIntensity),
          creativity: Number(creativity),
          originality: Number(originality),
          complexity: Number(complexity),
          instrumentIntensity: Number(instrumentIntensity),
          productionQuality,
          audioTexture,
          negativeStyles,
          seed: seed ? Number(seed) : null,
          rightsAcknowledged: true,
          termsVersion: TERMS_VERSION,
        }),
      });
      if (!response.ok) {
        const result = await response.json().catch(() => ({ error: "Generation failed" }));
        throw new Error(result.error || "Generation failed");
      }
      const blob = await response.blob();
      if (!blob.size) throw new Error("The audio response was empty.");
      if (audioUrl) URL.revokeObjectURL(audioUrl);
      setAudioUrl(URL.createObjectURL(blob));
      setMetadata(JSON.parse(response.headers.get("X-BicoX-Metadata") || "{}"));
      const remainingCredits = Number(response.headers.get("X-BicoX-Credits-Remaining"));
      if (Number.isInteger(remainingCredits)) setAccount((current) => current ? { ...current, credits: remainingCredits } : current);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Generation failed");
    } finally {
      setGenerating(false);
    }
  }

  const selectedModel = models.find((model) => model.id === modelId);
  const searchTerm = search.trim().toLowerCase();
  const filteredCreationCards = creationCards.filter(([, title, description]) =>
    !searchTerm || title.toLowerCase().includes(searchTerm) || description.toLowerCase().includes(searchTerm),
  );

  function focusField(id: string) {
    window.setTimeout(() => {
      const field = document.getElementById(id);
      field?.scrollIntoView({ behavior: "smooth", block: "center" });
      field?.focus();
    }, 0);
  }

  function selectGenerationMode(mode: string) {
    setGenerationMode(mode);
    setError("");
    setStudioNotice("");
    focusField("song-prompt");
  }

  function openAdvancedField(id: string, notice = "") {
    setAdvancedOpen(true);
    setStudioNotice(notice);
    focusField(id);
  }

  function handleNavigation(label: string) {
    setActiveNav(label);
    setError("");
    if (label === "Create Song") {
      selectGenerationMode("quick_song");
    } else if (label === "Instrumental Studio") {
      selectGenerationMode("instrumental");
    } else if (label === "Beat Maker") {
      selectGenerationMode("beat_generator");
    } else if (label === "Music Composer") {
      setGenerationMode("custom_song");
      openAdvancedField("tempo-setting");
    } else if (label === "Traditional Music") {
      setGenerationMode("custom_song");
      setLanguage("Kinyarwanda");
      setTradition("Gakondo");
      setStyles(["Rwandan Gakondo"]);
      setInstruments(["Inanga", "Ingoma"]);
      setStudioNotice("Loaded Gakondo conditioning controls. This prototype creates symbolic drafts, not authentic instrument performances.");
      focusField("song-prompt");
    } else if (label === "AI Lyrics") {
      openAdvancedField("lyrics-draft", "AI lyrics are not available yet; you can write or paste a draft here.");
    } else if (label === "Vocal Studio") {
      openAdvancedField("vocal-configuration", "Vocal controls only condition prompts; singing and voice synthesis are not installed.");
    } else if (label === "Model Settings") {
      openAdvancedField("model-select", "Choose from locally configured checkpoints. Missing checkpoints remain unavailable.");
    } else if (label === "My Projects") {
      setStudioNotice("Projects are not saved yet; generated previews remain in this browser session.");
      document.getElementById("projects-section")?.scrollIntoView({ behavior: "smooth", block: "center" });
    } else if (label === "Human AI Studio") {
      window.location.assign("/admin/training");
    } else {
      const unavailable: Record<string, string> = {
        "Mixing Studio": "AI mixing is not implemented yet.",
        "Mastering Studio": "AI mastering is not implemented yet.",
        "Stem Separator": "Stem separation is not implemented yet.",
        "Music Library": "A persistent music library is not implemented yet.",
        Collaborations: "Collaboration tools are not implemented yet.",
        Competitions: "Competitions are not available yet.",
        Subscription: "Plans are assigned manually; payment processing is not connected. Credits are not purchased credits.",
      };
      setStudioNotice(unavailable[label] || `${label} is not available yet.`);
    }
  }

  function startNewDraft() {
    audioRef.current?.pause();
    setActiveNav("Create Song");
    setSearch("");
    setMobileNavOpen(false);
    setPrompt("");
    setGenerationMode("quick_song");
    setSongTitle("");
    setLanguage("Kinyarwanda");
    setStyles(["Gospel"]);
    setStyleToAdd("");
    setSubgenre("");
    setTradition("");
    setInstruments([]);
    setInstrumentToAdd("");
    setDuration("3");
    setBpm("76");
    setMusicalKey("D");
    setScale("minor");
    setTimeSignature("4/4");
    setSongStructure("");
    setLyrics("");
    setMood("Hopeful");
    setVocalConfiguration("solo_male");
    setVocalRange("baritone");
    setVocalAgeCategory("youthful_adult");
    setVocalTone("warm");
    setVocalEnergy("5");
    setVocalStyle("soulful");
    setVocalAccent("Kinyarwanda");
    setBackgroundVocals("none");
    setEmotionalIntensity("5");
    setCreativity("60");
    setOriginality("70");
    setComplexity("5");
    setInstrumentIntensity("5");
    setProductionQuality("polished");
    setAudioTexture("");
    setNegativeStyles("");
    setSeed("");
    setRightsAcknowledged(false);
    setAdvancedOpen(false);
    setPlaying(false);
    setAudioUrl("");
    setMetadata(null);
    setError("");
    setStudioNotice("Started a fresh draft. It is not saved until project storage is implemented.");
    focusField("song-prompt");
  }

  function handleCreationCard(title: string) {
    if (title === "Quick Song") {
      selectGenerationMode("quick_song");
    } else if (title === "Instrumental") {
      selectGenerationMode("instrumental");
    } else if (title === "Beat Maker") {
      selectGenerationMode("beat_generator");
    } else {
      openAdvancedField("lyrics-draft", "Lyrics can be entered as a draft, but a trained lyrics-generation engine is not installed.");
    }
  }

  async function submitAccount(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (authSubmitting) return;
    setAuthError("");
    setAuthNotice("");
    if (authMode === "reset" && authPassword !== authConfirmPassword) {
      setAuthError("The passwords do not match.");
      return;
    }
    setAuthSubmitting(true);
    try {
      const endpoint = authMode === "register"
        ? "/api/auth/register"
        : authMode === "forgot"
          ? "/api/auth/password-reset/request"
          : authMode === "reset"
            ? "/api/auth/password-reset/confirm"
            : "/api/auth/login";
      const body = authMode === "forgot"
        ? { email: authEmail }
        : authMode === "reset"
          ? { token: passwordResetToken, password: authPassword }
          : {
            email: authEmail,
            password: authPassword,
            ...(authMode === "register" ? { termsAccepted } : {}),
          };
      const response = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const result: { account?: Account; error?: string; message?: string } = await response.json().catch(() => ({}));
      if (authMode === "forgot" && response.ok) {
        setAuthNotice(result.message || "If the email is associated with a BicoX account, a password reset link will be sent.");
        return;
      }
      if (authMode === "reset" && response.ok) {
        setAuthMode("login");
        setPasswordResetToken("");
        setAuthPassword("");
        setAuthConfirmPassword("");
        setAuthNotice(result.message || "Your password was reset. Sign in with your new password.");
        return;
      }
      if (!response.ok || !result.account) {
        setAuthError(result.error || "Account request failed.");
        return;
      }
      setAccount(result.account);
      setAuthPassword("");
      setAuthConfirmPassword("");
    } catch {
      setAuthError("The BicoX account service is unavailable.");
    } finally {
      setAuthSubmitting(false);
    }
  }

  async function signOut() {
    try {
      const response = await fetch("/api/auth/me", { method: "DELETE" });
      if (!response.ok) {
        const result: { error?: string } = await response.json().catch(() => ({}));
        setAuthError(result.error || "Sign-out could not be confirmed.");
      }
    } catch {
      setAuthError("The sign-out request could not reach BicoX; the server session may remain active until expiry.");
    } finally {
      setAccount(null);
      setAudioUrl("");
      setMetadata(null);
    }
  }

  async function deleteAccount() {
    const password = window.prompt("Enter your password to permanently delete your BicoX account and associated data.");
    if (!password) return;
    try {
      const response = await fetch("/api/auth/account", {
        method: "DELETE",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password }),
      });
      if (!response.ok) {
        const result: { error?: string } = await response.json().catch(() => ({}));
        setError(result.error || "Account deletion failed.");
        return;
      }
      setAccount(null);
      setAudioUrl("");
      setMetadata(null);
    } catch {
      setError("The account deletion request could not reach BicoX.");
    }
  }

  function togglePlayback() {
    if (!audioRef.current) return;
    if (playing) audioRef.current.pause();
    else void audioRef.current.play().catch(() => setStudioNotice("This browser could not play the generated audio preview."));
  }

  if (authLoading) {
    return <main className="account-gate"><div className="account-card"><div className="brand-mark"><span>B</span></div><h1>BicoX Studio</h1><p>Checking your secure account session…</p></div></main>;
  }

  if (!account) {
    const authTitle = authMode === "register"
      ? "Create your account"
      : authMode === "forgot"
        ? "Reset your password"
        : authMode === "reset"
          ? "Choose a new password"
          : "Sign in to BicoX";
    const authDescription = authMode === "forgot"
      ? "Enter your account email and we’ll send a reset link if it matches an account."
      : authMode === "reset"
        ? "Choose a new password. Reset links expire after 30 minutes."
        : "Account sessions are protected by an HttpOnly cookie. Generation requires an available local BicoX model.";
    return (
      <main className="account-gate">
        <form className="account-card" onSubmit={submitAccount} aria-busy={authSubmitting}>
          <div className="brand-mark"><span>B</span></div>
          <p className="eyebrow">BICO MUSIC · PRIVATE STUDIO</p>
          <h1>{authTitle}</h1>
          <p>{authDescription}</p>
          {authMode !== "reset" && <label>Email<input type="email" autoComplete="email" maxLength={254} required value={authEmail} onChange={(event) => setAuthEmail(event.target.value)} /></label>}
          {(authMode === "login" || authMode === "register" || authMode === "reset") && (
            <div className="account-password-field">
              <label htmlFor="account-password">{authMode === "reset" ? "New password" : "Password"}</label>
              <div className="password-input-wrap">
                <input id="account-password" type={passwordVisible ? "text" : "password"} autoComplete={authMode === "login" ? "current-password" : "new-password"} minLength={authMode === "register" || authMode === "reset" ? 12 : 1} maxLength={256} required value={authPassword} onChange={(event) => setAuthPassword(event.target.value)} />
                <PasswordVisibilityButton visible={passwordVisible} onToggle={() => setPasswordVisible((visible) => !visible)} />
              </div>
            </div>
          )}
          {authMode === "reset" && (
            <div className="account-password-field">
              <label htmlFor="account-password-confirm">Confirm new password</label>
              <div className="password-input-wrap">
                <input id="account-password-confirm" type={confirmPasswordVisible ? "text" : "password"} autoComplete="new-password" minLength={12} maxLength={256} required value={authConfirmPassword} onChange={(event) => setAuthConfirmPassword(event.target.value)} />
                <PasswordVisibilityButton visible={confirmPasswordVisible} onToggle={() => setConfirmPasswordVisible((visible) => !visible)} />
              </div>
            </div>
          )}
          {authMode === "register" && (
            <>
              <label className="terms-check"><input type="checkbox" checked={termsAccepted} onChange={(event) => setTermsAccepted(event.target.checked)} required />
                I retain rights to material I submit and authorize BicoX to process it for my requests. AI outputs may not be exclusive or copyrightable; no ownership or similarity guarantee is made.
              </label>
              <small>Terms version {TERMS_VERSION}. Do not submit material or voice recordings without the necessary rights and consent.</small>
            </>
          )}
          {authMode === "login" && <button className="account-link" type="button" disabled={authSubmitting} onClick={() => { setAuthError(""); setAuthNotice(""); setAuthMode("forgot"); }}>Forgot password?</button>}
          {authMode === "forgot" && !passwordResetEnabled && <small>Email password recovery is not configured. Contact a BicoX administrator.</small>}
          {authError && <p className="account-error" role="alert">{authError}</p>}
          {authNotice && <p className="account-notice" role="status">{authNotice}</p>}
          <button className="generate-button" type="submit" disabled={authSubmitting}>
            {authSubmitting
              ? authMode === "register" ? "Creating account…" : authMode === "forgot" ? "Sending reset link…" : authMode === "reset" ? "Saving password…" : "Signing in…"
              : authMode === "register" ? "Create account" : authMode === "forgot" ? "Send reset link" : authMode === "reset" ? "Save new password" : "Sign in"}
          </button>
          {(authMode === "forgot" || authMode === "reset") && <button className="account-link" type="button" disabled={authSubmitting} onClick={() => { setAuthError(""); setAuthNotice(""); setAuthMode("login"); }}>Back to sign in</button>}
          {(authMode === "login" || authMode === "register") && (
            <>
              <button className="account-link" type="button" disabled={authSubmitting} onClick={() => {
                setAuthError("");
                setAuthNotice("");
                if (authMode === "login" && registrationStatus !== "enabled") {
                  setAuthNotice(registrationStatus === "disabled"
                    ? "Account creation is currently disabled. Contact a BicoX administrator to request an account."
                    : "Account creation is unavailable because account settings could not be loaded. Please try again later.");
                  return;
                }
                setAuthPassword("");
                setAuthConfirmPassword("");
                setTermsAccepted(false);
                setAuthMode((mode) => mode === "login" ? "register" : "login");
              }}>{authMode === "register" ? "Already have an account? Sign in" : "Create an account"}</button>
              {authMode === "login" && registrationStatus === "disabled" && <small>New accounts are provisioned by a BicoX administrator.</small>}
            </>
          )}
        </form>
      </main>
    );
  }

  return (
    <main className={`app-shell ${lightMode ? "light" : ""}`}>
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark"><span>B</span></div>
          <div><strong>BicoX</strong><small>by BICO MUSIC</small></div>
        </div>
        <nav className="nav">
          {navGroups.map((group) => (
            <div className="nav-group" key={group.label}>
              <div className="nav-label">{group.label}</div>
              {group.items.map(([icon, label]) => (
                <button className={`nav-item ${activeNav === label ? "active" : ""}`} key={label} aria-label={label} title={label} onClick={() => handleNavigation(label)}>
                  <Icon name={icon as IconName} /><span>{label}</span>
                  {label === "Create Song" && <span className="nav-plus"><Icon name="plus" size={14}/></span>}
                </button>
              ))}
            </div>
          ))}
          <button className={`nav-item human ${activeNav === "Human AI Studio" ? "active" : ""}`} aria-label="Human AI Studio" title="Human AI Studio" onClick={() => handleNavigation("Human AI Studio")}><Icon name="human"/><span>Human AI Studio</span><span className="beta">BETA</span></button>
          <button className={`nav-item ${activeNav === "Model Settings" ? "active" : ""}`} aria-label="Model Settings" title="Model Settings" onClick={() => handleNavigation("Model Settings")}><Icon name="settings"/><span>Model Settings</span></button>
          <a className="nav-item" href="/admin/training" aria-label="Admin Panel" title="Admin Panel"><Icon name="settings"/><span>Admin Panel</span></a>
        </nav>
        <div className="sidebar-bottom">
          <button className={`nav-item ${activeNav === "Subscription" ? "active" : ""}`} aria-label="Subscription" title="Subscription" onClick={() => handleNavigation("Subscription")}><Icon name="subscription"/><span>Subscription</span></button>
          <div className="usage">
            <div className="usage-head"><span>Available generation credits</span><strong>{account.role === "admin" ? "Unlimited" : account.credits}</strong></div>
            <small>{account.plan === "admin" ? "Platform administrator · no credit charge." : `${PLAN_LABELS[account.plan]} plan · ${account.plan_credits} credits/month. One credit per started minute.`}</small>
          </div>
          <div className="profile">
            <div className="avatar">{account.email.slice(0, 1).toUpperCase()}</div><div><strong>{account.email}</strong><small>{account.role === "admin" ? "Administrator" : "Account"}</small></div>
          </div>
        </div>
      </aside>

      <section className="workspace">
        <header className="topbar">
          <button className="mobile-menu-button" type="button" aria-label={mobileNavOpen ? "Close studio navigation" : "Open studio navigation"} aria-expanded={mobileNavOpen} onClick={() => setMobileNavOpen((open) => !open)}><Icon name="grid" size={18}/></button>
          <div className="search"><Icon name="search" size={17}/><input ref={searchRef} value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search creation tools" aria-label="Search creation tools" /><kbd>⌘ K</kbd></div>
          <div className="top-actions">
            <div className="credits" aria-label={account.role === "admin" ? "Unlimited generation credits" : `${account.credits} generation credits available`}><span className="coin">C</span><strong>{account.role === "admin" ? "∞" : account.credits}</strong><span>{account.role === "admin" ? "" : "credits"}</span></div>
            <button className="icon-button" type="button" title="Notifications" aria-label="Notifications" onClick={() => setStudioNotice("You have no new notifications.")}><Icon name="bell"/></button>
            <button className="account-action" onClick={() => void signOut()}>Sign out</button>
            <button className="account-action danger" onClick={() => void deleteAccount()}>Delete account</button>
            <button className="theme-button" aria-label="Toggle theme" onClick={() => setLightMode((current) => !current)}><span /></button>
          </div>
        </header>
        {mobileNavOpen && (
          <nav className="mobile-nav" aria-label="Studio navigation">
            {navGroups.flatMap((group) => group.items).map(([icon, label]) => (
              <button type="button" className={`nav-item ${activeNav === label ? "active" : ""}`} key={label} onClick={() => { handleNavigation(label); setMobileNavOpen(false); }}>
                <Icon name={icon as IconName}/><span>{label}</span>
              </button>
            ))}
            <button type="button" className="nav-item" onClick={() => { handleNavigation("Human AI Studio"); setMobileNavOpen(false); }}><Icon name="human"/><span>Human AI Studio</span></button>
            <button type="button" className="nav-item" onClick={() => { handleNavigation("Model Settings"); setMobileNavOpen(false); }}><Icon name="settings"/><span>Model Settings</span></button>
            <a className="nav-item" href="/admin/training"><Icon name="settings"/><span>Admin Panel</span></a>
            <button type="button" className="nav-item" onClick={() => { handleNavigation("Subscription"); setMobileNavOpen(false); }}><Icon name="subscription"/><span>Subscription</span></button>
            <button type="button" className="nav-item" onClick={() => { setLightMode((current) => !current); setMobileNavOpen(false); }}><Icon name="settings"/><span>Toggle theme</span></button>
            <button type="button" className="nav-item" onClick={() => { setStudioNotice("You have no new notifications."); setMobileNavOpen(false); }}><Icon name="bell"/><span>Notifications</span></button>
          </nav>
        )}

        <div className="content">
          {studioNotice && <div className="studio-notice" role="status"><span>{studioNotice}</span><button type="button" aria-label="Dismiss notification" onClick={() => setStudioNotice("")}>Dismiss</button></div>}
          <div className="content-header">
            <div><p className="eyebrow">STUDIO</p><h1>Create music</h1></div>
            <button className="new-project" type="button" onClick={startNewDraft}><Icon name="plus" size={16}/> New draft</button>
          </div>

          <section className="generator">
            <div className="generator-copy">
              <div className="sparkle"><Icon name="sparkles" size={18}/></div>
              <div>
                <h2>What would you like to create?</h2>
                <p>Describe your idea and generate a symbolic music draft.</p>
              </div>
            </div>
            <div className="prompt-box">
              <textarea id="song-prompt" value={prompt} onChange={(e) => setPrompt(e.target.value)} aria-label="Song prompt" />
              <div className="prompt-footer">
                <button className="prompt-tool" type="button" title="Add instruments" aria-label="Open instrument settings" onClick={() => openAdvancedField("instrument-selection")}><Icon name="instrument" size={16}/></button>
                <button className="prompt-tool" type="button" title="Add lyrics" aria-label="Open lyrics draft" onClick={() => openAdvancedField("lyrics-draft", "Add your own lyrics draft below; AI lyric generation is not available.")}><Icon name="lyrics" size={16}/></button>
                <div className="prompt-spacer"/>
                <button className="generate-button" onClick={generate} disabled={generating || (account.role !== "admin" && account.credits < 1)}>
                  {generating ? <span className="spinner"/> : <Icon name="sparkles" size={16}/>}
                  {generating ? `Generating with ${selectedModel?.name || modelId}` : "Generate"}
                </button>
              </div>
            </div>
            {generating && <div className="progress-track"><span /></div>}
            {error && <div className="generation-error" role="alert">{error}</div>}
            <div className="settings-row">
              <label className="model-field"><span>AI model</span><select id="model-select" value={modelId} onChange={(e) => setModelId(e.target.value)}>
                {models.length
                  ? models.map((model) => <option key={model.id} value={model.id}>{model.name}{model.available ? "" : " · unavailable"}</option>)
                  : <>
                    <option value="ace-step-1.5">ACE-Step 1.5 · Turbo · unavailable</option>
                    <option value="bicox-v2.6">BicoX v2.6 · unavailable</option>
                    <option value="bicox-v4.0">BicoX v4.0 · unavailable</option>
                    <option value="bicox-v4.1">BicoX v4.1 · unavailable</option>
                  </>}
              </select></label>
              <label className="mode-field"><span>Generation mode</span><select value={generationMode} onChange={(e) => setGenerationMode(e.target.value)}><option value="quick_song">Quick Song</option><option value="custom_song">Custom Song</option><option value="instrumental">Instrumental Only</option><option value="beat_generator">Beat Generator</option></select></label>
              <label><span>Language</span><select value={language} onChange={(e) => setLanguage(e.target.value)}>{["Kinyarwanda", "Kirundi", "Kiswahili", "English", "French", "Lingala", "Luganda", "Hausa", "Yoruba", "Igbo", "Akan/Twi", "Amharic"].map((item) => <option key={item}>{item}</option>)}</select></label>
              <label className="style-picker"><span>Music styles (combine as many as you want)</span>
                <div className="style-chips">
                  {styles.map((style) => (
                    <button
                      type="button"
                      key={style}
                      className="selected"
                      aria-label={`Remove ${style}`}
                      disabled={styles.length === 1}
                      onClick={() => setStyles((current) => current.length > 1 ? current.filter((item) => item !== style) : current)}
                    >
                      {style} ×
                    </button>
                  ))}
                </div>
                <select className="catalog-select" aria-label="Add a music style" value={styleToAdd} disabled={styles.length >= 12} onChange={(event) => {
                  const value = event.target.value;
                  if (value && !styles.includes(value) && styles.length < 12) setStyles((current) => [...current, value]);
                  setStyleToAdd("");
                }}>
                  <option value="">{styles.length >= 12 ? "Maximum of 12 styles selected" : "Add regional or global style…"}</option>
                  {musicKnowledge.regions.map((region) => (
                    <optgroup key={region.id} label={region.name}>
                      {region.genres.map((genre) => <option key={`${region.id}-${genre}`} value={genre}>{genre}</option>)}
                    </optgroup>
                  ))}
                </select>
              </label>
              <label className="duration-field"><span>Duration (minutes, max {durationLimitMinutes})</span><input type="number" min="0.5" max={durationLimitMinutes} step="0.5" value={duration} disabled={account.role !== "admin" && account.credits < 1} onChange={(e) => setDuration(e.target.value)} /></label>
              <button className="advanced" type="button" onClick={() => setAdvancedOpen((current) => !current)} aria-expanded={advancedOpen}><Icon name="sliders" size={16}/> Advanced settings</button>
            </div>
            <div className={`model-status ${selectedModel?.available ? "ready" : "unavailable"}`} role="status">
              <span className="status-dot" />
              {selectedModel?.available
                ? `${selectedModel.name} ready · ${selectedModel.device || device}`
                : selectedModel?.reason || (device === "checking" ? "Checking local music inference services…" : "No compatible local music model is connected. See setup instructions.")}
            </div>
            {advancedOpen && (
              <div className="advanced-panel">
                <label><span>Song title</span><input value={songTitle} maxLength={120} onChange={(e) => setSongTitle(e.target.value)} placeholder="Auto title" /></label>
                <label><span>Subgenre</span><input value={subgenre} maxLength={80} onChange={(e) => setSubgenre(e.target.value)} placeholder="Optional" /></label>
                <label><span>Tempo (BPM)</span><input id="tempo-setting" type="number" min="40" max="240" value={bpm} onChange={(e) => setBpm(e.target.value)} /></label>
                <label><span>Key tonic</span><select value={musicalKey} onChange={(e) => setMusicalKey(e.target.value)}>{["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"].map((note) => <option key={note}>{note}</option>)}</select></label>
                <label><span>Scale</span><select value={scale} onChange={(e) => setScale(e.target.value)}><option value="major">Major</option><option value="minor">Minor</option><option value="modal">Modal / traditional</option><option value="unspecified">Unspecified</option></select></label>
                <label><span>Time signature</span><select value={timeSignature} onChange={(e) => setTimeSignature(e.target.value)}>{["2/4", "3/4", "4/4", "6/8", "9/8", "12/8"].map((meter) => <option key={meter}>{meter}</option>)}</select></label>
                <label><span>Mood</span><input value={mood} maxLength={80} onChange={(e) => setMood(e.target.value)} /></label>
                <label><span>Song structure</span><input value={songStructure} maxLength={1200} onChange={(e) => setSongStructure(e.target.value)} placeholder="Verse · chorus · bridge…" /></label>
                <label><span>Cultural tradition</span><select value={tradition} onChange={(e) => setTradition(e.target.value)}><option value="">No specific tradition</option>{musicKnowledge.regions.map((region) => {
                  const regionalTraditions = musicKnowledge.traditions.filter((item) => item.region === region.name);
                  return regionalTraditions.length ? <optgroup key={region.id} label={region.name}>{regionalTraditions.map((item) => <option key={item.name} value={item.name}>{item.name}</option>)}</optgroup> : null;
                })}</select></label>
                <label><span>Instruments</span><select id="instrument-selection" value={instrumentToAdd} disabled={instruments.length >= 16} onChange={(e) => {
                  const value = e.target.value;
                  if (value && !instruments.includes(value) && instruments.length < 16) setInstruments((current) => [...current, value]);
                  setInstrumentToAdd("");
                }}><option value="">{instruments.length >= 16 ? "Maximum of 16 instruments selected" : "Add an instrument…"}</option>{musicKnowledge.regions.map((region) => {
                  const regionalInstruments = musicKnowledge.instruments.filter((item) => item.region === region.name);
                  return regionalInstruments.length ? <optgroup key={region.id} label={region.name}>{regionalInstruments.map((item) => <option key={item.name} value={item.name}>{item.name}</option>)}</optgroup> : null;
                })}<optgroup label="Multiple regions">{musicKnowledge.instruments.filter((item) => item.region === "Multiple regions").map((item) => <option key={item.name} value={item.name}>{item.name}</option>)}</optgroup></select>
                  <div className="selected-instruments">{instruments.map((item) => <button type="button" key={item} onClick={() => setInstruments((current) => current.filter((instrument) => instrument !== item))}>{item} ×</button>)}</div>
                </label>
                <label><span>Vocal configuration</span><select id="vocal-configuration" value={vocalConfiguration} onChange={(e) => setVocalConfiguration(e.target.value)}><option value="instrumental">Instrumental</option><option value="solo_male">Solo male</option><option value="solo_female">Solo female</option><option value="duet">Duet</option><option value="mixed_choir">Mixed choir</option><option value="male_choir">Male choir</option><option value="female_choir">Female choir</option></select></label>
                <label><span>Vocal range</span><select value={vocalRange} onChange={(e) => setVocalRange(e.target.value)}><option value="unspecified">Unspecified</option><option value="baritone">Baritone</option><option value="tenor">Tenor</option><option value="bass">Bass</option><option value="alto">Alto</option><option value="soprano">Soprano</option></select></label>
                <label><span>Vocal age</span><select value={vocalAgeCategory} onChange={(e) => setVocalAgeCategory(e.target.value)}><option value="unspecified">Unspecified</option><option value="youthful_adult">Youthful adult</option><option value="mature">Mature</option></select></label>
                <label><span>Vocal tone</span><select value={vocalTone} onChange={(e) => setVocalTone(e.target.value)}><option value="unspecified">Unspecified</option><option value="warm">Warm</option><option value="bright">Bright</option><option value="soft">Soft</option><option value="powerful">Powerful</option><option value="breathy">Breathy</option></select></label>
                <label><span>Vocal style</span><select value={vocalStyle} onChange={(e) => setVocalStyle(e.target.value)}><option value="unspecified">Unspecified</option><option value="soft_emotional">Soft emotional</option><option value="powerful_gospel">Powerful Gospel</option><option value="traditional_african">Traditional African</option><option value="street_gospel">Street Gospel</option><option value="spoken_word">Spoken word</option><option value="rap">Rap</option><option value="harmonized">Harmonized</option><option value="whispered">Whispered</option><option value="soulful">Soulful</option></select></label>
                <label><span>Vocal accent</span><input value={vocalAccent} maxLength={80} onChange={(e) => setVocalAccent(e.target.value)} /></label>
                <label><span>Background vocals</span><select value={backgroundVocals} onChange={(e) => setBackgroundVocals(e.target.value)}><option value="none">None</option><option value="harmonies">Harmonies</option><option value="call_and_response">Call and response</option><option value="small_choir">Small choir</option><option value="choir">Choir</option></select></label>
                <label><span>Vocal energy · {vocalEnergy}/10</span><input type="range" min="1" max="10" value={vocalEnergy} onChange={(e) => setVocalEnergy(e.target.value)} /></label>
                <label><span>Emotional intensity · {emotionalIntensity}/10</span><input type="range" min="1" max="10" value={emotionalIntensity} onChange={(e) => setEmotionalIntensity(e.target.value)} /></label>
                <label><span>Creativity · {creativity}/100</span><input type="range" min="0" max="100" value={creativity} onChange={(e) => setCreativity(e.target.value)} /></label>
                <label><span>Originality · {originality}/100</span><input type="range" min="0" max="100" value={originality} onChange={(e) => setOriginality(e.target.value)} /></label>
                <label><span>Musical complexity · {complexity}/10</span><input type="range" min="1" max="10" value={complexity} onChange={(e) => setComplexity(e.target.value)} /></label>
                <label><span>Instrument intensity · {instrumentIntensity}/10</span><input type="range" min="1" max="10" value={instrumentIntensity} onChange={(e) => setInstrumentIntensity(e.target.value)} /></label>
                <label><span>Production preference</span><select value={productionQuality} onChange={(e) => setProductionQuality(e.target.value)}><option value="clean_demo">Clean demo</option><option value="polished">Polished</option><option value="cinematic">Cinematic</option><option value="vintage">Vintage</option><option value="raw">Raw</option></select></label>
                <label><span>Audio texture</span><input value={audioTexture} maxLength={120} onChange={(e) => setAudioTexture(e.target.value)} placeholder="e.g. warm, intimate" /></label>
                <label><span>Generation seed (optional)</span><input type="number" min="0" max="2147483647" value={seed} onChange={(e) => setSeed(e.target.value)} placeholder="Random" /></label>
                <label className="wide-field"><span>Styles or traits to avoid</span><input value={negativeStyles} maxLength={1000} onChange={(e) => setNegativeStyles(e.target.value)} placeholder="Optional negative style instructions" /></label>
                <label className="wide-field"><span>Your lyrics draft (not AI-generated or sung yet)</span><textarea id="lyrics-draft" className="lyrics-draft" value={lyrics} maxLength={6000} onChange={(e) => setLyrics(e.target.value)} placeholder="[Verse 1]&#10;Write or paste your original lyrics here…" /></label>
              </div>
            )}
            <p className="capability-note">Settings condition a symbolic-composer prompt; they do not synthesize vocals or authentic instruments. There is no voice cloning, content-moderation classifier, or copyright-similarity detector. Do not submit recordings or material without the necessary rights and consent.</p>
            <label className="rights-check"><input type="checkbox" checked={rightsAcknowledged} onChange={(event) => setRightsAcknowledged(event.target.checked)} />
              I have the rights and consent needed for lyrics and other material I submit. I understand outputs are not guaranteed unique, copyrightable, or exclusively mine.
            </label>
          </section>

          {metadata && audioUrl && (
            <section className="result-card">
              <div className="result-art">BX</div>
              <div className="result-main">
                <div className="result-title"><div><strong>{metadata.title}</strong><span>{metadata.model || "BicoX"} · {metadata.bpm} BPM · {metadata.key}</span></div><button onClick={togglePlayback} className="result-play"><Icon name={playing ? "pause" : "play"} size={18}/></button></div>
                <Waveform active={playing}/>
              </div>
              <a className="download" href={audioUrl} download="bicox-generation.wav" aria-label="Download WAV"><Icon name="download"/></a>
              <audio ref={audioRef} src={audioUrl} onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)} onEnded={() => setPlaying(false)} />
            </section>
          )}

          <section className="creation-section">
            <div className="section-heading" id="creation-tools"><h3>Creation tools</h3><button type="button" onClick={() => { setSearch(""); document.getElementById("creation-tools")?.scrollIntoView({ behavior: "smooth", block: "start" }); }}>View all <Icon name="chevron" size={14}/></button></div>
            <div className="creation-grid">
              {filteredCreationCards.map(([icon, title, text, tag]) => (
                <button type="button" className="creation-card" key={title} onClick={() => handleCreationCard(title)}>
                  <div className="card-icon"><Icon name={icon} size={21}/></div>
                  {tag && <span className={`card-tag ${tag === "Engine needed" ? "unavailable-tag" : ""}`}>{tag}</span>}
                  <strong>{title}</strong><p>{text}</p>
                </button>
              ))}
              {filteredCreationCards.length === 0 && <p className="empty-projects">No creation tools match “{search.trim()}”. Clear the search to see all tools.</p>}
            </div>
          </section>

          <section className="recent-section" id="projects-section">
            <div className="section-heading"><h3>Projects</h3></div>
            <p className="empty-projects">Projects are not stored yet. Generated previews remain in this browser session only.</p>
          </section>
        </div>
      </section>
    </main>
  );
}
