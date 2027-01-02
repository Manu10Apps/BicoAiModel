"use client";

import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import {
  createProceduralPreview,
  getModelStatus,
  GenerationRequest,
  ModelStatus,
} from "@/lib/api";

const instrumentOptions = [
  "Inanga",
  "Ingoma",
  "Acoustic guitar",
  "Piano",
  "Warm bass",
  "Soft percussion",
  "Strings",
];

const modeOptions: { id: GenerationRequest["mode"]; label: string }[] = [
  { id: "full_song", label: "Full song" },
  { id: "instrumental", label: "Instrumental" },
  { id: "lyrics_only", label: "Lyrics" },
];

function Icon({
  name,
  size = 20,
}: {
  name: string;
  size?: number;
}) {
  const common = {
    width: size,
    height: size,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 1.7,
    strokeLinecap: "round" as const,
    strokeLinejoin: "round" as const,
    "aria-hidden": true as const,
  };
  const paths: Record<string, React.ReactNode> = {
    home: <><path d="m3 10 9-7 9 7" /><path d="M5 9v11h14V9M9 20v-6h6v6" /></>,
    create: <><path d="M12 3v18M3 12h18" /></>,
    library: <><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v17H6.5A2.5 2.5 0 0 1 4 17.5z" /><path d="M4 17.5A2.5 2.5 0 0 1 6.5 15H20" /></>,
    settings: <><circle cx="12" cy="12" r="3" /><path d="m19.4 15 .1.1 1.4 1.1-1.4 2.4-1.7-.7a8 8 0 0 1-1.5.9l-.3 1.8h-2.8l-.3-1.8a8 8 0 0 1-1.5-.9l-1.7.7-1.4-2.4 1.4-1.1a7 7 0 0 1 0-1.8l-1.4-1.1 1.4-2.4 1.7.7a8 8 0 0 1 1.5-.9l.3-1.8h2.8l.3 1.8a8 8 0 0 1 1.5.9l1.7-.7 1.4 2.4-1.4 1.1a7 7 0 0 1-.1 1.7Z" transform="translate(-1 -1)" /></>,
    sparkle: <><path d="m12 3 1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8L12 3Z" /><path d="m19 16 .9 2.1L22 19l-2.1.9L19 22l-.9-2.1L16 19l2.1-.9L19 16Z" /></>,
    music: <><path d="M9 18V5l12-2v13" /><circle cx="6" cy="18" r="3" /><circle cx="18" cy="16" r="3" /></>,
    arrow: <><path d="M5 12h14M13 6l6 6-6 6" /></>,
    chevron: <path d="m7 10 5 5 5-5" />,
  };
  return <svg {...common}>{paths[name] ?? paths.sparkle}</svg>;
}

export default function StudioPage() {
  const [model, setModel] = useState<ModelStatus | null>(null);
  const [modelError, setModelError] = useState("");
  const [title, setTitle] = useState("Uracyari Intwari");
  const [prompt, setPrompt] = useState("");
  const [language, setLanguage] = useState("Kinyarwanda");
  const [genre, setGenre] = useState("Afro-Gospel");
  const [mood, setMood] = useState("Hopeful");
  const [vocalStyle, setVocalStyle] = useState("Emotional male lead");
  const [tempo, setTempo] = useState(76);
  const [instruments, setInstruments] = useState<string[]>([
    "Inanga",
    "Ingoma",
    "Piano",
    "Warm bass",
  ]);
  const [lyricsOpen, setLyricsOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [submitError, setSubmitError] = useState("");

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  const refreshModelStatus = useCallback(async () => {
    try {
      setModel(await getModelStatus());
      setModelError("");
    } catch (error) {
      setModel(null);
      setModelError(
        error instanceof Error ? error.message : "Could not reach the BicoX API.",
      );
    }
  }, []);

  useEffect(() => {
    void refreshModelStatus();
  }, [refreshModelStatus]);

  const canSubmit = useMemo(
    () => prompt.trim().length >= 10 && !submitting,
    [prompt, submitting],
  );

  function toggleInstrument(instrument: string) {
    setInstruments((current) =>
      current.includes(instrument)
        ? current.length > 1
          ? current.filter((item) => item !== instrument)
          : current
        : current.length < 12
          ? [...current, instrument]
          : current,
    );
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setPreviewUrl(null);
    setSubmitError("");

    setSubmitting(true);
    const payload: GenerationRequest = {
      mode: "instrumental",
      title: title.trim() || "Untitled song",
      prompt: prompt.trim(),
      lyrics: null,
      language,
      genre,
      mood,
      vocal_style: null,
      tempo_bpm: tempo,
      duration_seconds: 120,
      instruments,
    };
    try {
      const audio = await createProceduralPreview(payload);
      setPreviewUrl(URL.createObjectURL(audio));
    } catch (error) {
      setSubmitError(
        error instanceof Error ? error.message : "The generation request failed.",
      );
    } finally {
      setSubmitting(false);
      void refreshModelStatus();
    }
  }

  const modelReady = model?.status === "ready";
  const modelMessage = modelError || model?.message || "Checking model availability…";

  return (
    <main className="studio-shell">
      <aside className="sidebar">
        <a className="brand" href="#" aria-label="BicoX Studio home">
          <span className="brand-mark"><Icon name="music" size={21} /></span>
          <span className="brand-copy"><strong>BICO<span>X</span></strong><small>MUSIC STUDIO</small></span>
        </a>
        <div className="workspace-label">WORKSPACE</div>
        <nav className="side-nav" aria-label="Main navigation">
          <a className="nav-item" href="#studio"><Icon name="home" /><span>Overview</span></a>
          <a className="nav-item active" href="#create" aria-current="page"><Icon name="create" /><span>Create a song</span><span className="nav-dot" /></a>
          <a className="nav-item disabled" aria-disabled="true"><Icon name="library" /><span>My projects</span><span className="soon">Soon</span></a>
          <a className="nav-item disabled" aria-disabled="true"><Icon name="music" /><span>Music library</span><span className="soon">Soon</span></a>
        </nav>
        <div className="sidebar-bottom">
          <div className="sidebar-note">
            <span className="note-icon"><Icon name="sparkle" size={17} /></span>
            <strong>Rooted in Rwanda.</strong>
            <span>Made for music without borders.</span>
          </div>
          <div className="profile">
            <span className="avatar">B</span>
            <span className="profile-info"><strong>BICO MUSIC</strong><small>Studio workspace</small></span>
            <button className="icon-button" aria-label="Workspace settings" type="button"><Icon name="settings" size={18} /></button>
          </div>
        </div>
      </aside>

      <section className="main-panel" id="studio">
        <header className="topbar">
          <div className="breadcrumbs"><span>Studio</span><span className="crumb-slash">/</span><strong>Create</strong></div>
          <div className="topbar-actions">
            <span className="environment-badge"><span className={modelReady ? "status-dot ready" : "status-dot"} />{modelReady ? "Model connected" : "Model setup"}</span>
            <button className="help-button" type="button" onClick={() => document.getElementById("model-status")?.scrollIntoView({ behavior: "smooth" })}>Help &amp; status</button>
          </div>
        </header>

        <div className="content-wrap" id="create">
          <div className="page-heading">
            <div>
              <div className="eyebrow"><span className="eyebrow-line" /> YOUR NEXT SONG STARTS HERE</div>
              <h1>Make something <span>that moves you.</span></h1>
              <p>Turn the feeling in your head into an original song. Your sound, your story.</p>
            </div>
            <div className="heading-art" aria-hidden="true">
              <span className="art-orbit orbit-one" /><span className="art-orbit orbit-two" />
              <span className="art-core"><Icon name="music" size={27} /></span>
              <i className="art-star star-one">✦</i><i className="art-star star-two">✦</i>
            </div>
          </div>

          <div className="studio-grid">
            <form className="create-form" onSubmit={handleSubmit}>
              <section className="card prompt-card">
                <div className="card-heading">
                  <div className="step-number">01</div>
                  <div><h2>Start with a feeling</h2><p>Describe the song only you can imagine.</p></div>
                  <span className="optional-tag">REQUIRED</span>
                </div>
                <label className="field-label" htmlFor="song-title">Song title <span>Optional</span></label>
                <input id="song-title" className="text-input title-input" maxLength={100} value={title} onChange={(event) => setTitle(event.target.value)} placeholder="Give your song a name" />
                <label className="field-label prompt-label" htmlFor="song-prompt">Your song idea</label>
                <div className="prompt-box">
                  <textarea id="song-prompt" value={prompt} onChange={(event) => setPrompt(event.target.value)} maxLength={2000} minLength={10} required placeholder="A heartfelt Kinyarwanda gospel song about coming home after a long journey. Warm inanga and piano, gentle ingoma rhythm, an expressive lead vocal with a joyful choir lifting the final chorus…" />
                  <div className="prompt-footer">
                    <span><Icon name="sparkle" size={15} /> Be specific about the story, sound and feeling</span>
                    <span>{prompt.length}/2000</span>
                  </div>
                </div>
                <div className="prompt-example">
                  <span className="example-mark">✦</span>
                  <span><strong>Try this direction</strong> &nbsp;Hopeful Afro-Gospel, intimate verses, a soaring choir on the last chorus.</span>
                  <button type="button" className="example-use" onClick={() => setPrompt("An original, hopeful Kinyarwanda Afro-Gospel song about finding strength in family and coming home. Intimate verses grow into a joyful mixed choir on the final chorus, with warm inanga, piano, ingoma, and gentle bass.")}>Use idea</button>
                </div>
                <button className="lyrics-toggle" type="button" aria-expanded={lyricsOpen} onClick={() => setLyricsOpen((open) => !open)}>
                  <span className="lyrics-symbol">Aa</span>
                  <span><strong>{lyricsOpen ? "Hide preview details" : "Preview limitations"}</strong><small>See which settings this procedural preview uses</small></span>
                  <Icon name="chevron" size={19} />
                </button>
                {lyricsOpen && <p className="preview-limitations">This demo makes an eight-bar instrumental from the prompt, mood, tempo, and selected instrument layers. The sounds are generic synthesis, not recordings or faithful instrument emulations. Lyrics, language, vocals, and full-song generation need a trained BicoX model.</p>}
              </section>

              <section className="card settings-card">
                <div className="card-heading">
                  <div className="step-number">02</div>
                  <div><h2>Shape your sound</h2><p>Choose the creative direction. Fine-tune as much as you like.</p></div>
                </div>
                <div className="mode-tabs" role="group" aria-label="Generation mode">
                  {modeOptions.map((option) => (
                    <button className={`mode-tab ${option.id === "instrumental" ? "selected" : ""}`} key={option.id} type="button" disabled={option.id !== "instrumental"} aria-pressed={option.id === "instrumental"} title={option.id === "instrumental" ? "Procedural instrumental preview" : "Requires a trained BicoX model"}>
                      {option.id === "full_song" ? <Icon name="music" size={17} /> : option.id === "instrumental" ? <span className="mode-wave">≋</span> : <span className="mode-lyrics">Aa</span>}
                      {option.id === "instrumental" ? "8-bar preview" : option.label}
                    </button>
                  ))}
                </div>
                <div className="field-grid">
                  <label className="form-field"><span>Language <small>Model required</small></span><span className="select-wrap"><select value={language} disabled><option>Kinyarwanda</option><option>Kirundi</option><option>English</option><option>French</option><option>Swahili</option></select><Icon name="chevron" size={16} /></span></label>
                  <label className="form-field"><span>Genre</span><span className="select-wrap"><select value={genre} onChange={(event) => setGenre(event.target.value)}><option>Afro-Gospel</option><option>Gakondo</option><option>Afrobeats</option><option>R&amp;B / Soul</option><option>Traditional</option><option>Acoustic</option></select><Icon name="chevron" size={16} /></span></label>
                  <label className="form-field"><span>Mood</span><span className="select-wrap"><select value={mood} onChange={(event) => setMood(event.target.value)}><option>Hopeful</option><option>Joyful</option><option>Reflective</option><option>Emotional</option><option>Peaceful</option><option>Celebratory</option></select><Icon name="chevron" size={16} /></span></label>
                  <label className="form-field"><span>Lead vocal <small>Model required</small></span><span className="select-wrap"><select value={vocalStyle} disabled><option>Emotional male lead</option><option>Female lead</option><option>Male and female duet</option><option>Mixed gospel choir</option><option>Traditional African voice</option><option>Instrumental only</option></select><Icon name="chevron" size={16} /></span></label>
                </div>

                <div className="range-grid">
                  <label className="range-field"><span className="range-heading">Tempo <strong>{tempo} <small>BPM</small></strong></span><input type="range" min="40" max="240" value={tempo} onChange={(event) => setTempo(Number(event.target.value))} aria-label="Tempo in beats per minute" /><span className="range-hints"><span>Slow</span><span>Upbeat</span></span></label>
                  <div className="range-field"><span className="range-heading">Preview length <strong>8 bars</strong></span><span className="preview-length-copy">The duration follows the selected tempo.</span></div>
                </div>

                <div className="instrument-heading"><div><span className="field-label">Instruments</span><span className="instrument-hint">Pick the textures you want to hear</span></div><span className="selection-count">{instruments.length}/12 selected</span></div>
                <div className="instrument-list">
                  {instrumentOptions.map((instrument) => <button key={instrument} type="button" className={`instrument-chip ${instruments.includes(instrument) ? "chosen" : ""}`} onClick={() => toggleInstrument(instrument)} aria-pressed={instruments.includes(instrument)}><span className="chip-check">{instruments.includes(instrument) ? "✓" : "+"}</span>{instrument}</button>)}
                </div>
              </section>

              <div className="form-bottom">
                {submitError && <p className="submit-error" role="alert">{submitError}</p>}
                {previewUrl && <section className="preview-result" aria-label="Procedural audio preview">
                  <div className="preview-result-heading"><span className="preview-tag">PROCEDURAL · NOT AI</span><a href={previewUrl} download={`${title.trim().replace(/[^a-zA-Z0-9_-]+/g, "-").replace(/^-|-$/g, "").toLowerCase() || "bicox-preview"}-procedural.wav`}>Download WAV</a></div>
                  <audio controls preload="metadata" src={previewUrl}>Your browser does not support audio playback.</audio>
                  <p>Eight-bar instrumental rendered by generic procedural synthesis—not authentic instrument recordings or a trained BicoX model.</p>
                </section>}
                <button className="generate-button" type="submit" disabled={!canSubmit}>
                  {submitting ? <span className="button-spinner" /> : <Icon name="sparkle" size={19} />}
                  {submitting ? "Composing preview…" : "Create procedural preview"}
                  {!submitting && <Icon name="arrow" size={19} />}
                </button>
                <p className="generate-footnote"><span>✦</span> Short instrumental demo only · Not AI-generated</p>
              </div>
            </form>

            <aside className="right-rail">
              <section className="model-card" id="model-status">
                <div className="model-card-top"><span className="model-orb"><Icon name="sparkle" size={19} /></span><span className="model-version">BICOX STUDIO · 0.1</span></div>
                <h3>{modelReady ? "BicoX is connected." : modelError ? "Studio connection needed." : "BicoX is not connected yet."}</h3>
                <p>{modelReady ? modelMessage : modelError ? modelError : "You can make a procedural preview below. Trained BicoX AI inference is not configured."}</p>
                <div className={`model-status-row ${modelReady ? "is-ready" : ""}`}><span className="status-dot" />{modelReady ? `Connected · ${model.model_name}` : "Model inference unavailable"}</div>
                {modelError && <button className="retry-button" type="button" onClick={() => void refreshModelStatus()}>Retry connection <Icon name="arrow" size={15} /></button>}
                <div className="model-divider" />
                <div className="honesty-note"><span className="info-mark">i</span><span>The preview uses procedural synthesis, not AI. Full BicoX generation still requires a trained model.</span></div>
              </section>

              <section className="tip-card">
                <div className="tip-heading"><span className="tip-icon"><Icon name="sparkle" size={16} /></span><span>MAKE IT YOURS</span></div>
                <h3>A little detail goes a long way.</h3>
                <p>Describe a moment, a place, or an instrument that matters. Specificity helps shape your creative brief.</p>
                <div className="tip-tags"><span>story</span><span>instruments</span><span>feeling</span></div>
              </section>

              <section className="rights-card">
                <span className="rights-icon"><Icon name="music" size={17} /></span>
                <div><strong>Built with care</strong><p>No model or training data is bundled. BicoX is intended to use rights-cleared sources.</p></div>
              </section>

              <div className="rail-footer"><span>© BICO MUSIC</span><span>CREATIVITY, WITH ROOTS.</span></div>
            </aside>
          </div>
          <footer className="page-footer"><span>Have a story to tell? Start with a feeling.</span><span>BUILT FOR ORIGINAL MUSIC · KIGALI</span></footer>
        </div>
      </section>
    </main>
  );
}
