"use client";
import { useState, useRef, useEffect } from "react";
import { motion } from "framer-motion";
import { toast } from "sonner";
import {
  Loader2, Sparkles, Upload, CheckCircle2, AlertCircle, Info, AlertTriangle,
  Download, RotateCcw, Circle, Megaphone, Shirt,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useAuth } from "@/context/AuthContext";

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

const PRESETS = [
  { id: "studio", label: "Studio", color: "from-gray-700 to-gray-500" },
  { id: "sunset", label: "Sunset", color: "from-orange-500 to-pink-600" },
  { id: "garden", label: "Garden", color: "from-green-500 to-green-800" },
  { id: "city",   label: "City",   color: "from-blue-900 to-blue-500" },
];

const STAGE_LABELS: Record<string, string> = {
  tryon:      "Dressing the person",
  background: "Applying background",
  scene:      "Placing the person in the scene",
  ai_video:   "Creating the AI video",
  ad_video:   "Creating the walking video",
  voiceover:  "Adding the voice-over",
  done:       "Done",
};

const CLASSIC_STAGES = ["tryon", "background", "ai_video", "done"];
const AD_STAGES      = ["tryon", "scene", "ad_video", "done"];

const DIRECTIONS = [
  { id: "toward_camera", label: "Toward camera" },
  { id: "left_to_right", label: "Left to right →" },
  { id: "right_to_left", label: "Right to left ←" },
];

// Polling: never give up before 12 minutes (the backend ends every job: try-on ≤ 5 min, video ≤ 10 min).
const MAX_WAIT_MS   = 20 * 60 * 1000;
const POLL_MS       = 3000;
const MAX_POLL_FAIL = 20; // ~1 minute of consecutive failed polls

type Mode = "classic" | "ad";

type JobResult = {
  status: "queued" | "running" | "done" | "error";
  stage: string;
  stage_detail?: string;
  mode?: Mode;
  error?: string;
  tryon_url?: string;
  composed_url?: string;
  ai_video_url?: string;
  ai_video_error?: string;
  notices?: string[];
  prompt?: string;
  result_id?: string;
};

type Scene = { id: string; label: string; description: string; image_url: string };

function FileInput({ label, preview, onFile, height = "8rem" }: {
  label: string; preview: string | null; onFile: (f: File) => void; height?: string;
}) {
  const ref = useRef<HTMLInputElement>(null);
  return (
    <div
      onClick={() => ref.current?.click()}
      className="dropzone relative rounded-xl border-2 border-dashed cursor-pointer overflow-hidden"
      style={{ borderColor: "var(--input-border)", background: "var(--input-bg)", height: preview ? "11rem" : height }}
    >
      <input ref={ref} type="file" accept="image/*" className="hidden"
        onChange={(e) => { const f = e.target.files?.[0]; if (f) onFile(f); }} />
      {preview ? (
        <>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={preview} alt={label} className="absolute inset-0 w-full h-full object-cover" />
          <div className="absolute inset-0 bg-black/30 flex items-center justify-center opacity-0 hover:opacity-100 transition-opacity">
            <span className="text-white text-xs bg-black/50 px-2 py-1 rounded">Change</span>
          </div>
        </>
      ) : (
        <div className="flex flex-col items-center justify-center h-full gap-1" style={{ color: "var(--text-3)" }}>
          <Upload size={20} style={{ color: "var(--accent)" }} />
          <span className="text-sm font-medium">{label}</span>
          <span className="text-xs">Drag & drop or click</span>
        </div>
      )}
    </div>
  );
}

function Label({ children }: { children: React.ReactNode }) {
  return (
    <p className="text-xs font-semibold uppercase tracking-wider mb-1.5" style={{ color: "var(--text-3)" }}>
      {children}
    </p>
  );
}

function Segmented<T extends string>({ value, options, onChange }: {
  value: T; options: { id: T; label: string }[]; onChange: (v: T) => void;
}) {
  return (
    <div className="grid gap-1 rounded-xl p-1" style={{ background: "var(--input-bg)", gridTemplateColumns: `repeat(${options.length}, minmax(0, 1fr))` }}>
      {options.map((o) => (
        <button key={o.id} type="button" onClick={() => onChange(o.id)}
          className="rounded-lg px-2 py-1.5 text-xs font-semibold transition-all duration-200 hover:text-[var(--accent)]"
          style={value === o.id
            ? { background: "var(--card)", color: "var(--accent)", boxShadow: "var(--shadow-sm)" }
            : { color: "var(--text-3)" }}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

function ResultImg({ src, label, wide = false }: { src: string; label: string; wide?: boolean }) {
  return (
    <div>
      <p className="text-xs font-semibold mb-1" style={{ color: "var(--text-3)" }}>{label}</p>
      <div className={`rounded-lg overflow-hidden ${wide ? "" : "aspect-[3/4]"}`} style={{ background: "var(--input-bg)" }}>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={src} alt={label} className={`w-full ${wide ? "h-auto" : "h-full object-cover"}`} />
      </div>
    </div>
  );
}

function Notice({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex items-start gap-2 rounded-lg p-3 text-xs border"
      style={{ background: "var(--warn-bg)", borderColor: "var(--warn-border)", color: "var(--warn-text)" }}>
      <AlertTriangle size={14} className="mt-0.5 shrink-0" />
      <div>{children}</div>
    </div>
  );
}

async function downloadFile(url: string, name: string) {
  try {
    const res = await fetch(url);
    const blob = await res.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = name;
    a.click();
  } catch { window.open(url, "_blank"); }
}

export default function StudioPage() {
  const { user } = useAuth();
  const [mode, setMode]                 = useState<Mode>("classic");
  const router = useRouter();
  const [quality, setQuality]           = useState<"draft" | "final">("draft");
  const [personFile, setPersonFile]     = useState<File | null>(null);
  const [garmentFile, setGarmentFile]   = useState<File | null>(null);
  const [personPrev, setPersonPrev]     = useState<string | null>(null);
  const [garmentPrev, setGarmentPrev]   = useState<string | null>(null);
  const [category, setCategory]         = useState("upper");
  const [desc, setDesc]                 = useState("");
  // classic
  const [preset, setPreset]             = useState("studio");
  const [bgFile, setBgFile]             = useState<File | null>(null);
  const [bgPrev, setBgPrev]             = useState<string | null>(null);
  const [classicDefault, setClassicDefault] = useState("");
  // advertisement
  const [scenes, setScenes]             = useState<Scene[]>([]);
  const [sceneSource, setSceneSource]   = useState<"preset" | "upload" | "text">("preset");
  const [sceneId, setSceneId]           = useState("road");
  const [sceneFile, setSceneFile]       = useState<File | null>(null);
  const [scenePrev, setScenePrev]       = useState<string | null>(null);
  const [sceneText, setSceneText]       = useState("");
  const [direction, setDirection]       = useState("toward_camera");
  const [subject, setSubject]           = useState("woman");
  const [aspect, setAspect]             = useState<"16:9" | "9:16">("16:9");
  const [adDefault, setAdDefault]       = useState("");
  const [adScript, setAdScript]         = useState("");
  const [voiceLang, setVoiceLang]       = useState<"en" | "ur">("en");
  // shared
  const [prompt, setPrompt]             = useState("");
  const [promptEdited, setPromptEdited] = useState(false);
  const [aiDuration, setAiDuration]     = useState(3);
  const [usage, setUsage]               = useState<Record<string, number>>({});
  const [loading, setLoading]           = useState(false);
  const [job, setJob]                   = useState<JobResult | null>(null);
  const [result, setResult]             = useState<JobResult | null>(null);

  const handlePerson  = (f: File) => { setPersonFile(f);  setPersonPrev(URL.createObjectURL(f)); };
  const handleGarment = (f: File) => { setGarmentFile(f); setGarmentPrev(URL.createObjectURL(f)); };
  const handleBg      = (f: File) => { setBgFile(f);      setBgPrev(URL.createObjectURL(f)); };
  const handleScene   = (f: File) => { setSceneFile(f); setScenePrev(URL.createObjectURL(f)); setSceneSource("upload"); };

  const loadUsage = () =>
    fetch(`${API}/api/usage/today`).then((r) => r.json()).then((d) => setUsage(d.calls ?? {})).catch(() => {});

  useEffect(() => {
    fetch(`${API}/api/scenes`).then((r) => r.json()).then(setScenes).catch(() => {});
    fetch(`${API}/api/defaults`).then((r) => r.json()).then((d) => setClassicDefault(d.classic_prompt ?? "")).catch(() => {});
    loadUsage();
  }, []);

  // Rebuild the default ad prompt whenever the scene / direction / subject changes.
  useEffect(() => {
    const params = new URLSearchParams({
      scene_id: sceneSource === "preset" ? sceneId : "",
      scene_text: sceneSource === "preset" ? "" : sceneText,
      direction, subject,
    });
    const t = setTimeout(() => {
      fetch(`${API}/api/ad/prompt?${params}`).then((r) => r.json())
        .then((d) => setAdDefault(d.prompt ?? "")).catch(() => {});
    }, 250);
    return () => clearTimeout(t);
  }, [sceneSource, sceneId, sceneText, direction, subject]);

  const defaultPrompt = mode === "ad" ? adDefault : classicDefault;
  useEffect(() => { if (!promptEdited) setPrompt(defaultPrompt); }, [defaultPrompt, promptEdited]);

  const resetPrompt = () => { setPromptEdited(false); setPrompt(defaultPrompt); };

  const poll = (jobId: string) => {
    let failures = 0;
    const started = Date.now();
    const iv = setInterval(async () => {
      if (Date.now() - started > MAX_WAIT_MS) {
        clearInterval(iv);
        setLoading(false);
        toast.error("The job is taking unusually long. Check My Results later.");
        return;
      }
      try {
        const headers: Record<string, string> = {};
        if (user?.id) headers["x-user-id"] = user.id;
        const r = await fetch(`${API}/api/jobs/${jobId}`, { headers });
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        const data: JobResult = await r.json();
        failures = 0;
        setJob(data);
        if (data.status === "done" || data.status === "error") {
          clearInterval(iv);
          setLoading(false);
          setResult(data);
          loadUsage();
          if (data.status === "error") toast.error(data.error ?? "Job failed.");
          else if (data.result_id) {
            toast.success(
              <span>
                Done! <Link href="/result" className="underline font-semibold">View in My Results →</Link>
              </span>
            );
          } else toast.success("Done!");
        }
      } catch {
        if (++failures < MAX_POLL_FAIL) return;
        clearInterval(iv);
        setLoading(false);
        toast.error("Lost connection to backend.");
      }
    }, POLL_MS);
  };

  const handleGenerate = async () => {
    if (!personFile || !garmentFile) {
      toast.error("Please upload both a person photo and a garment photo.");
      return;
    }
    if (mode === "ad" && sceneSource === "upload" && !sceneFile) {
      toast.error("Please upload a scene photo or pick a preset.");
      return;
    }
    if (mode === "ad" && sceneSource === "text" && !sceneText.trim()) {
      toast.error("Please describe the scene.");
      return;
    }
    setLoading(true);
    setResult(null);
    setJob({ status: "queued", stage: "", stage_detail: "Submitting…" });

    const form = new FormData();
    form.append("person", personFile);
    form.append("garment", garmentFile);
    form.append("category", category);
    form.append("desc", desc || "a garment");
    form.append("mode", mode);
    form.append("quality", quality);
    form.append("motion_prompt", prompt);
    form.append("ai_duration", String(aiDuration));
    if (mode === "ad") {
      if (sceneSource === "upload" && sceneFile) {
        form.append("scene_file", sceneFile);
        if (sceneText.trim()) form.append("scene_text", sceneText);
      } else if (sceneSource === "text") form.append("scene_text", sceneText);
      else form.append("scene_preset", sceneId);
      form.append("direction", direction);
      form.append("aspect", aspect);
    } else {
      if (bgFile) form.append("background_file", bgFile);
      else form.append("background_preset", preset);
    }
    // Optional voice-over, for the single try-on clip as well as the advertisement.
    form.append("subject", subject);
    form.append("ad_script", adScript);
    form.append("voice_lang", voiceLang);

    const headers: Record<string, string> = {};
    if (user?.id) headers["x-user-id"] = user.id;

    try {
      const res = await fetch(`${API}/api/generate`, { method: "POST", body: form, headers });
      const data = await res.json();
      if (!res.ok) { setLoading(false); setJob(null); toast.error(data.detail ?? "Failed to start job."); return; }
      setJob({ status: "queued", stage: "", stage_detail: "Queued…" });
      poll(data.job_id);
    } catch {
      setLoading(false);
      setJob(null);
      toast.error("Cannot reach backend. Is uvicorn running?");
    }
  };

  const stageList = (() => {
    const base = mode === "ad" ? AD_STAGES : CLASSIC_STAGES;
    if (adScript.trim()) return [...base.slice(0, 3), "voiceover", "done"];
    return base;
  })();
  const currentIdx = job ? stageList.indexOf(job.stage) : -1;
  const videoSeconds = quality === "draft" ? 3 : aiDuration;

  return (
    <div className="pt-20 min-h-screen px-4 pb-16">
      <div className="max-w-5xl mx-auto">
        <motion.div initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} className="mb-6 text-center">
          <h1 className="text-3xl font-black mb-1" style={{ color: "var(--text)" }}>AI Studio</h1>
          <p className="text-sm" style={{ color: "var(--text-3)" }}>Virtual try-on · scene · walking advertisement video</p>
        </motion.div>

        <div className="max-w-md mx-auto mb-6">
          <Segmented<Mode> value={mode} onChange={(m) => {
            // The 5-clip (about 25 s) advertisement is made in Ad Studio; this page only makes one short clip.
            if (m === "ad") { router.push("/ads"); return; }
            setMode(m); setPromptEdited(false);
          }}
            options={[{ id: "ad", label: "Advertisement (5 clips, ~25 s)" }, { id: "classic", label: "Try-on video (1 clip, 5 s)" }]} />
        </div>

        <div className="grid lg:grid-cols-[300px_1fr] gap-5">
          {/* ── Left panel ── */}
          <motion.div initial={{ opacity: 0, x: -14 }} animate={{ opacity: 1, x: 0 }} className="card p-5 space-y-5 h-fit">

            <section>
              <Label>Person Photo</Label>
              <FileInput label="Upload Person" preview={personPrev} onFile={handlePerson} />
            </section>

            <section>
              <Label>Garment Photo</Label>
              <FileInput label="Upload Garment" preview={garmentPrev} onFile={handleGarment} />
            </section>

            <section>
              <Label>Category</Label>
              <select value={category} onChange={(e) => setCategory(e.target.value)} className="input-base">
                <option value="upper">Upper body (IDM-VTON)</option>
                <option value="lower">Lower body (OOTDiffusion)</option>
                <option value="dress">Full dress (OOTDiffusion)</option>
              </select>
            </section>

            <section>
              <Label>Garment description</Label>
              <input value={desc} onChange={(e) => setDesc(e.target.value)}
                placeholder="e.g. a white linen shirt" className="input-base" />
            </section>

            <section>
              <Label>Quality</Label>
              <Segmented value={quality} onChange={setQuality}
                options={[{ id: "draft", label: "Draft" }, { id: "final", label: "Final" }]} />
              <p className="text-[11px] mt-1.5" style={{ color: "var(--text-3)" }}>
                {quality === "draft"
                  ? "Draft saves GPU quota: fewer steps and a 3-second video."
                  : "Final uses the full step count and your chosen duration."}
              </p>
            </section>

            {mode === "classic" ? (
              <section>
                <Label>Background</Label>
                <div className="grid grid-cols-4 gap-1.5 mb-2">
                  {PRESETS.map((p) => (
                    <button key={p.id}
                      onClick={() => { setPreset(p.id); setBgFile(null); setBgPrev(null); }}
                      className={`rounded-lg h-12 bg-gradient-to-b ${p.color} text-white text-[10px] font-semibold transition-all ${preset === p.id && !bgFile ? "ring-2 ring-offset-2 ring-offset-[var(--card)] ring-[var(--accent)]" : "opacity-70 hover:opacity-100"}`}>
                      {p.label}
                    </button>
                  ))}
                </div>
                <FileInput label="Or upload background" preview={bgPrev} onFile={handleBg} />
              </section>
            ) : (
              <>
                <Link href="/ads" className="block rounded-lg p-2.5 text-xs font-medium"
                  style={{ background: "var(--accent-light)", color: "var(--accent)" }}>
                  New: describe an action in one sentence and get a five-scene advertisement in the Ad Studio →
                </Link>
                <section>
                  <Label>Scene</Label>
                  <Segmented value={sceneSource} onChange={setSceneSource}
                    options={[{ id: "preset", label: "Preset" }, { id: "upload", label: "Upload" }, { id: "text", label: "Describe" }]} />
                  <div className="mt-2">
                    {sceneSource === "preset" && (
                      <div className="grid grid-cols-2 gap-1.5">
                        {scenes.map((s) => (
                          <button key={s.id} type="button" onClick={() => setSceneId(s.id)} title={s.description}
                            className={`relative rounded-lg overflow-hidden aspect-video transition-all ${sceneId === s.id ? "ring-2 ring-offset-2 ring-offset-[var(--card)] ring-[var(--accent)]" : "opacity-75 hover:opacity-100"}`}>
                            {/* eslint-disable-next-line @next/next/no-img-element */}
                            <img src={`${API}${s.image_url}`} alt={s.label} className="absolute inset-0 w-full h-full object-cover" />
                            <span className="absolute bottom-0 inset-x-0 bg-black/50 text-white text-[10px] font-semibold py-0.5">{s.label}</span>
                          </button>
                        ))}
                        {scenes.length === 0 && (
                          <p className="col-span-2 text-xs" style={{ color: "var(--text-3)" }}>Loading scenes…</p>
                        )}
                      </div>
                    )}
                    {sceneSource === "upload" && (
                      <div className="space-y-2">
                        <FileInput label="Upload a 16:9 scene photo" preview={scenePrev} onFile={handleScene} />
                        <input value={sceneText} onChange={(e) => setSceneText(e.target.value)}
                          placeholder="Optional: describe the photo for the prompt" className="input-base text-xs" />
                      </div>
                    )}
                    {sceneSource === "text" && (
                      <div className="space-y-1">
                        <input value={sceneText} onChange={(e) => setSceneText(e.target.value)}
                          placeholder="e.g. a rainy night market with neon signs" className="input-base" />
                        <p className="text-[11px]" style={{ color: "var(--text-3)" }}>
                          No image is generated: the first frame uses a neutral background and the text goes into the prompt.
                        </p>
                      </div>
                    )}
                  </div>
                </section>

                <section>
                  <Label>Walking direction</Label>
                  <select value={direction} onChange={(e) => setDirection(e.target.value)} className="input-base">
                    {DIRECTIONS.map((d) => <option key={d.id} value={d.id}>{d.label}</option>)}
                  </select>
                </section>

                <section className="grid grid-cols-2 gap-3">
                  <div>
                    <Label>Model</Label>
                    <select value={subject} onChange={(e) => setSubject(e.target.value)} className="input-base">
                      <option value="woman">Woman</option>
                      <option value="man">Man</option>
                      <option value="person">Person</option>
                    </select>
                  </div>
                  <div>
                    <Label>Aspect</Label>
                    <select value={aspect} onChange={(e) => setAspect(e.target.value as "16:9" | "9:16")} className="input-base">
                      <option value="16:9">16:9 wide</option>
                      <option value="9:16">9:16 vertical</option>
                    </select>
                  </div>
                </section>
              </>
            )}

            {/* ── Video options ── */}
            <section>
              <div className="flex items-center justify-between mb-1.5">
                <p className="text-xs font-semibold uppercase tracking-wider" style={{ color: "var(--text-3)" }}>Video prompt</p>
                <button type="button" onClick={resetPrompt} disabled={!promptEdited}
                  className="flex items-center gap-1 text-[11px] font-semibold disabled:opacity-40"
                  style={{ color: "var(--accent)" }}>
                  <RotateCcw size={11} /> Reset
                </button>
              </div>
              <div className="space-y-2">
                <textarea value={prompt} onChange={(e) => { setPrompt(e.target.value); setPromptEdited(true); }}
                  rows={6} className="input-base resize-none text-xs" placeholder="Describe the motion…" />
                <div className="flex items-center justify-between">
                  <span className="text-xs" style={{ color: "var(--text-3)" }}>
                    Duration: {videoSeconds}s{quality === "draft" && " (Draft)"}
                  </span>
                  <input type="range" min={2} max={5} step={1} value={aiDuration} disabled={quality === "draft"}
                    onChange={(e) => setAiDuration(Number(e.target.value))}
                    className="w-28 accent-[var(--accent)] disabled:opacity-40" />
                </div>
                <div className="flex items-start gap-1.5 rounded-lg p-2 text-xs" style={{ background: "var(--accent-light)", color: "var(--accent)" }}>
                  <Info size={13} className="mt-0.5 shrink-0" />
                  The video can take up to 10 minutes, longer if the Space queue is busy.
                </div>
              </div>
            </section>

            <section>
              <Label>Voice-over script (optional)</Label>
              <textarea value={adScript} onChange={(e) => setAdScript(e.target.value)} rows={3} maxLength={1000}
                className="input-base resize-none text-xs"
                placeholder={voiceLang === "ur" ? "مثال: نئی سمر کلیکشن، آج ہی آزمائیں" : "e.g. The new summer collection. Try it on today."}
                dir={voiceLang === "ur" ? "rtl" : "ltr"} />
              <div className="mt-2 space-y-2">
                <Segmented value={voiceLang} onChange={setVoiceLang}
                  options={[{ id: "en", label: "English" }, { id: "ur", label: "اردو Urdu" }]} />
                {mode === "classic" && (
                  <Segmented value={subject} onChange={setSubject}
                    options={[{ id: "woman", label: "Female voice" }, { id: "man", label: "Male voice" }]} />
                )}
              </div>
              <p className="text-[11px] mt-1.5" style={{ color: "var(--text-3)" }}>
                Keep it short: about one sentence fits a {videoSeconds}-second clip. A longer script holds the last frame.
              </p>
            </section>

            <p className="text-xs leading-relaxed" style={{ color: "var(--text-3)" }}>
              Use a full-body, front-facing photo.
            </p>
          </motion.div>

          {/* ── Right panel ── */}
          <motion.div initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.1 }} className="space-y-5">

            <div className="card p-5 space-y-4">
              <button onClick={handleGenerate} disabled={loading}
                className="btn-primary w-full py-3 rounded-lg font-bold text-base flex items-center justify-center gap-2">
                {loading
                  ? <><Loader2 size={18} className="animate-spin" />Working…</>
                  : mode === "ad"
                    ? <><Megaphone size={18} />Generate advertisement</>
                    : <><Sparkles size={18} />Generate</>}
              </button>

              {job && (loading || result) && (
                <div className="space-y-2">
                  <ol className="space-y-1.5">
                    {stageList.map((s, i) => {
                      const finished = job.status === "done" || (currentIdx > i);
                      const active = !finished && currentIdx === i && job.status !== "error";
                      const failed = job.status === "error" && currentIdx === i;
                      return (
                        <li key={s} className="flex items-center gap-2 text-sm"
                          style={{ color: finished || active ? "var(--text)" : "var(--text-3)" }}>
                          {failed ? <AlertCircle size={15} className="text-err" />
                            : finished ? <CheckCircle2 size={15} className="text-ok" />
                            : active ? <Loader2 size={15} className="animate-spin" style={{ color: "var(--accent)" }} />
                            : <Circle size={15} />}
                          {STAGE_LABELS[s]}
                        </li>
                      );
                    })}
                  </ol>
                  {loading && job.stage_detail && (
                    <p className="text-xs pl-6" style={{ color: "var(--text-3)" }}>{job.stage_detail}</p>
                  )}
                </div>
              )}

              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] pt-1 border-t" style={{ color: "var(--text-3)", borderColor: "var(--card-border)" }}>
                <span className="font-semibold pt-2">Space calls today:</span>
                {Object.keys(usage).length === 0
                  ? <span className="pt-2">–</span>
                  : Object.entries(usage).map(([space, n]) => (
                    <span key={space} className="pt-2">{space.split("/")[1] ?? space}: <b>{n}</b></span>
                  ))}
              </div>
            </div>

            {result?.status === "error" && (
              <div className="card p-5 flex items-start gap-3">
                <AlertCircle size={20} className="text-err mt-0.5 shrink-0" />
                <p className="text-sm" style={{ color: "var(--text)" }}>{result.error}</p>
              </div>
            )}

            {result?.status === "done" && (
              <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className="card p-5 space-y-5">
                <p className="text-xs font-semibold uppercase tracking-wider flex items-center gap-1.5" style={{ color: "var(--text-3)" }}>
                  <CheckCircle2 size={14} className="text-ok" /> Results
                </p>

                {(result.notices?.length ?? 0) > 0 && (
                  <Notice>
                    {result.notices!.map((n, i) => <p key={i}>{n}</p>)}
                    {result.error && <p className="mt-1 opacity-75">Details: {result.error}</p>}
                  </Notice>
                )}

                {result.ai_video_url && (
                  <div>
                    <div className="flex items-center justify-between mb-2">
                      <p className="text-xs font-semibold" style={{ color: "var(--text-3)" }}>
                        {result.mode === "ad" ? "📣 Advertisement video" : "✨ AI motion video"}
                      </p>
                      <button onClick={() => downloadFile(`${API}${result.ai_video_url}`, result.mode === "ad" ? "advertisement.mp4" : "ai_video.mp4")}
                        className="flex items-center gap-1 text-xs font-semibold px-2.5 py-1 rounded-lg"
                        style={{ background: "var(--accent-light)", color: "var(--accent)" }}>
                        <Download size={12} /> Download
                      </button>
                    </div>
                    <video src={`${API}${result.ai_video_url}`} controls autoPlay loop playsInline
                      muted={!adScript.trim()}
                      className="w-full rounded-lg" style={{ maxHeight: "520px", background: "#000" }} />
                  </div>
                )}

                <div className={`grid gap-4 ${result.mode === "ad" ? "grid-cols-[1fr_2fr]" : "grid-cols-2"}`}>
                  {result.tryon_url    && <ResultImg src={`${API}${result.tryon_url}`} label="Try-on" />}
                  {result.composed_url && <ResultImg src={`${API}${result.composed_url}`}
                    label={result.mode === "ad" ? "First frame" : "With background"} wide={result.mode === "ad"} />}
                </div>
              </motion.div>
            )}

            {!result && !loading && (
              <div className="card p-8 text-center" style={{ color: "var(--text-3)" }}>
                <Shirt size={28} className="mx-auto mb-2 opacity-40" />
                <p className="text-sm">Upload a person and a garment, choose a scene, then generate.</p>
              </div>
            )}
          </motion.div>
        </div>
      </div>
    </div>
  );
}
