"use client";
// Ad Studio: one short action prompt -> five Wan 2.2 clips -> one advertisement.
import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { motion } from "framer-motion";
import { toast } from "sonner";
import {
  Clapperboard, Loader2, Wand2, Download, RotateCcw, History, Info, CheckCircle2, AlertCircle,
} from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import {
  API, ACTIVE, adsApi, mediaUrl, lipSyncHealth, type AdJob, type HistoryItem, type LipSyncHealth, type PlanResult,
} from "@/lib/adsApi";
import { Label, Segmented, FileInput, Notice } from "@/components/ads/ui";
import ProgressPanel from "@/components/ads/ProgressPanel";
import ClipCard from "@/components/ads/ClipCard";

const POLL_MS = 3000;

type CharSource = "result" | "tryon" | "photos";
type BgMode = "auto" | "preset" | "upload" | "multi";
const CLIPS = [1, 2, 3, 4, 5];
type ResultItem = { id: string; tryon_url?: string; thumb_url?: string; garment_desc: string; status: string; created_at: string };
type Scene = { id: string; label: string; image_url: string };

const EXAMPLES = [
  "A girl is sitting on the road.",
  "A man is walking on the road while watching his phone.",
  "A woman walks through a garden while talking on her phone.",
  "A woman poses confidently and smiles at the camera.",
];

export default function AdStudioPage() {
  const { user, loading: authLoading } = useAuth();
  const uid = user?.id ?? "";

  // character
  const [charSource, setCharSource] = useState<CharSource>("result");
  const [results, setResults] = useState<ResultItem[]>([]);
  const [resultId, setResultId] = useState<string | null>(null);
  const [tryonFile, setTryonFile] = useState<File | null>(null);
  const [personFile, setPersonFile] = useState<File | null>(null);
  const [garmentFile, setGarmentFile] = useState<File | null>(null);
  const [category, setCategory] = useState("upper");
  const [subject, setSubject] = useState("man");
  const [garmentDesc, setGarmentDesc] = useState("");
  // action + background
  const [prompt, setPrompt] = useState("");
  const [bgMode, setBgMode] = useState<BgMode>("auto");
  const [scenes, setScenes] = useState<Scene[]>([]);
  const [presetId, setPresetId] = useState("road");
  const [bgFile, setBgFile] = useState<File | null>(null);
  const [bgFiles, setBgFiles] = useState<(File | null)[]>([null, null, null, null, null]);
  const [sceneText, setSceneText] = useState("");
  // settings
  const [aspect, setAspect] = useState<"16:9" | "9:16">("16:9");
  const [quality, setQuality] = useState<"draft" | "final">("final");
  const [bgMotion, setBgMotion] = useState<"moving" | "still">("moving");
  const [continuity, setContinuity] = useState<"anchor" | "chain">("anchor");
  const [allowFallback, setAllowFallback] = useState(true);
  const [voiceScript, setVoiceScript] = useState("");
  const [voiceLang, setVoiceLang] = useState<"en" | "ur">("en");
  const [musicFile, setMusicFile] = useState<File | null>(null);
  const [lipSync, setLipSync] = useState<LipSyncHealth | null>(null);
  const hasScript = voiceScript.trim().length > 0;
  // Ask once, when a script is first typed, whether the lip-sync GPU can be used.
  useEffect(() => {
    if (hasScript) lipSyncHealth().then(setLipSync);
  }, [hasScript]);
  // previews (object URLs)
  const [previews, setPreviews] = useState<Record<string, string>>({});
  // plan / job
  const [plan, setPlan] = useState<PlanResult | null>(null);
  const [planning, setPlanning] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [jobId, setJobId] = useState<string | null>(null);
  const [job, setJob] = useState<AdJob | null>(null);
  const [actionBusy, setActionBusy] = useState(false);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const pollRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const setFile = (key: string, f: File, setter: (f: File) => void) => {
    setter(f);
    setPreviews((p) => ({ ...p, [key]: URL.createObjectURL(f) }));
  };

  const loadHistory = useCallback(() => {
    if (!uid) return;
    adsApi.history(uid).then((d) => setHistory(d.items)).catch(() => {});
  }, [uid]);

  useEffect(() => {
    fetch(`${API}/api/scenes`).then((r) => r.json()).then(setScenes).catch(() => {});
  }, []);

  useEffect(() => {
    if (!uid) return;
    fetch(`${API}/api/results?page=1&page_size=24`, { headers: { "x-user-id": uid } })
      .then((r) => r.json())
      .then((d) => {
        const items: ResultItem[] = (d.items ?? []).filter((r: ResultItem) => r.tryon_url);
        setResults(items);
        if (items.length === 0) setCharSource("photos");
      })
      .catch(() => {});
    loadHistory();
  }, [uid, loadHistory]);

  // ── polling: real job state from the backend ──
  const poll = useCallback(async (id: string) => {
    try {
      const d = await adsApi.detail(uid, id);
      setJob(d);
      if (ACTIVE.includes(d.status) || d.running) {
        pollRef.current = setTimeout(() => poll(id), POLL_MS);
      } else {
        loadHistory();
        if (d.status === "completed") toast.success("Your advertisement is ready.");
        else if (d.status === "failed") toast.error(d.error?.message ?? "The advertisement could not be made.");
        else toast.warning("Some clips need attention. You can regenerate them individually.");
      }
    } catch (e) {
      pollRef.current = setTimeout(() => poll(id), POLL_MS * 2);
      console.warn(e);
    }
  }, [uid, loadHistory]);

  useEffect(() => {
    if (pollRef.current) clearTimeout(pollRef.current);
    if (jobId && uid) poll(jobId);
    return () => { if (pollRef.current) clearTimeout(pollRef.current); };
  }, [jobId, uid, poll]);

  const restartPolling = (d: AdJob) => {
    setJob(d);
    if (pollRef.current) clearTimeout(pollRef.current);
    pollRef.current = setTimeout(() => poll(d.id), 800);
  };

  // ── form ──
  const backgroundFields = (form: FormData) => {
    form.append("background_mode", bgMode);
    if (bgMode === "preset") form.append("background_preset", presetId);
    if (bgMode === "upload" && bgFile) form.append("background_file", bgFile);
    // Different background per clip: sent in clip order (background 1 -> clip 1, ...).
    if (bgMode === "multi") bgFiles.forEach((f) => { if (f) form.append("background_files", f); });
    if ((bgMode === "auto" || bgMode === "upload") && sceneText.trim()) form.append("scene_text", sceneText.trim());
  };

  const previewScenes = async () => {
    if (!prompt.trim()) { toast.error("Describe what the character should do."); return; }
    if (bgMode === "upload" && !bgFile) { toast.error("Upload a background image or choose another option."); return; }
    setPlanning(true);
    const form = new FormData();
    form.append("prompt", prompt);
    form.append("subject", subject);
    form.append("garment_desc", garmentDesc);
    form.append("quality", quality);
    backgroundFields(form);
    try { setPlan(await adsApi.plan(uid, form)); }
    catch (e) { toast.error((e as Error).message); }
    finally { setPlanning(false); }
  };

  const generate = async () => {
    if (!prompt.trim()) { toast.error("Describe what the character should do."); return; }
    if (charSource === "result" && !resultId) { toast.error("Choose one of your try-on results."); return; }
    if (charSource === "tryon" && !tryonFile) { toast.error("Upload a try-on image."); return; }
    if (charSource === "photos" && (!personFile || !garmentFile)) { toast.error("Upload a person photo and a garment photo."); return; }
    if (bgMode === "upload" && !bgFile) { toast.error("Upload a background image or choose another option."); return; }
    if (bgMode === "multi" && bgFiles.some((f) => !f)) { toast.error("Upload all 5 backgrounds, one for each clip."); return; }
    setSubmitting(true);
    const form = new FormData();
    form.append("prompt", prompt);
    form.append("subject", subject);
    form.append("garment_desc", garmentDesc);
    form.append("category", category);
    if (charSource === "result" && resultId) form.append("tryon_result_id", resultId);
    if (charSource === "tryon" && tryonFile) form.append("tryon_file", tryonFile);
    if (charSource === "photos" && personFile && garmentFile) {
      form.append("person", personFile);
      form.append("garment", garmentFile);
    }
    backgroundFields(form);
    form.append("aspect", aspect);
    form.append("quality", quality);
    form.append("continuity", continuity);
    form.append("background_motion", bgMotion);
    form.append("allow_fallback", String(allowFallback));
    form.append("voice_script", voiceScript);
    form.append("voice_lang", voiceLang);
    if (musicFile) form.append("music_file", musicFile);
    try {
      const r = await adsApi.generate(uid, form);
      if (r.duplicate) toast.info("This advertisement is already being made – showing its progress.");
      setJob(null);
      setJobId(r.job_id);
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setSubmitting(false);
    }
  };

  const act = async (fn: () => Promise<AdJob>, ok: string) => {
    setActionBusy(true);
    try { restartPolling(await fn()); toast.success(ok); }
    catch (e) { toast.error((e as Error).message); }
    finally { setActionBusy(false); }
  };

  if (authLoading) return null;
  if (!user) {
    return (
      <div className="pt-28 min-h-screen px-4 text-center">
        <Clapperboard size={32} className="mx-auto mb-3" style={{ color: "var(--accent)" }} />
        <p className="text-sm mb-3" style={{ color: "var(--text-2)" }}>Log in to create five-scene advertisements.</p>
        <Link href="/login" className="btn-primary px-4 py-2 rounded-lg text-sm font-semibold">Log in</Link>
      </div>
    );
  }

  const running = !!job && (ACTIVE.includes(job.status) || job.running);
  const refReady = job?.stages.reference.status === "completed";
  const allClipsDone = !!job && job.clips.every((c) => c.status === "completed");

  return (
    <div className="pt-20 min-h-screen px-4 pb-16">
      <div className="max-w-6xl mx-auto">
        <motion.div initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} className="mb-6 text-center">
          <h1 className="text-3xl font-black mb-1" style={{ color: "var(--text)" }}>Ad Studio</h1>
          <p className="text-sm" style={{ color: "var(--text-3)" }}>
            One sentence → five connected scenes → one advertisement
          </p>
        </motion.div>

        <div className="grid lg:grid-cols-[340px_1fr] gap-5">
          {/* ── Left: inputs ── */}
          <motion.div initial={{ opacity: 0, x: -14 }} animate={{ opacity: 1, x: 0 }} className="card p-5 space-y-5 h-fit">
            <section>
              <Label>Character</Label>
              <Segmented value={charSource} onChange={setCharSource}
                options={[{ id: "result", label: "My try-ons" }, { id: "tryon", label: "Try-on image" }, { id: "photos", label: "Person + garment" }]} />
              <div className="mt-2">
                {charSource === "result" && (
                  results.length ? (
                    <div className="grid grid-cols-3 gap-1.5 max-h-56 overflow-y-auto">
                      {results.map((r) => (
                        <button key={r.id} type="button" onClick={() => { setResultId(r.id); if (!garmentDesc && r.garment_desc !== "a garment") setGarmentDesc(r.garment_desc); }}
                          className={`relative rounded-lg overflow-hidden aspect-[3/4] transition-all ${resultId === r.id ? "ring-2 ring-offset-2 ring-offset-[var(--card)] ring-[var(--accent)]" : "opacity-75 hover:opacity-100"}`}
                          title={r.garment_desc}>
                          {/* eslint-disable-next-line @next/next/no-img-element */}
                          <img src={`${API}${r.tryon_url}`} alt="try-on" className="absolute inset-0 w-full h-full object-cover" />
                        </button>
                      ))}
                    </div>
                  ) : (
                    <p className="text-xs" style={{ color: "var(--text-3)" }}>
                      No try-on results yet. Make one in the <Link href="/studio" className="underline">Studio</Link> or use the other options.
                    </p>
                  )
                )}
                {charSource === "tryon" && (
                  <FileInput label="Upload a try-on result (full body)" preview={previews.tryon}
                    onFile={(f) => setFile("tryon", f, setTryonFile)} />
                )}
                {charSource === "photos" && (
                  <div className="space-y-2">
                    <div className="grid grid-cols-2 gap-2">
                      <FileInput label="Person photo" preview={previews.person} onFile={(f) => setFile("person", f, setPersonFile)} />
                      <FileInput label="Garment photo" preview={previews.garment} onFile={(f) => setFile("garment", f, setGarmentFile)} />
                    </div>
                    <select value={category} onChange={(e) => setCategory(e.target.value)} className="input-base text-xs">
                      <option value="upper">Upper body (IDM-VTON)</option>
                      <option value="lower">Lower body (OOTDiffusion)</option>
                      <option value="dress">Full dress (OOTDiffusion)</option>
                    </select>
                    <p className="text-[11px]" style={{ color: "var(--text-3)" }}>The existing try-on runs first.</p>
                  </div>
                )}
              </div>
            </section>

            <section className="grid grid-cols-2 gap-3">
              <div>
                <Label>Model</Label>
                <select value={subject} onChange={(e) => setSubject(e.target.value)} className="input-base">
                  <option value="man">Man</option><option value="woman">Woman</option><option value="person">Person</option>
                </select>
              </div>
              <div>
                <Label>Aspect</Label>
                <select value={aspect} onChange={(e) => setAspect(e.target.value as "16:9" | "9:16")} className="input-base">
                  <option value="16:9">16:9 wide</option><option value="9:16">9:16 vertical</option>
                </select>
              </div>
            </section>

            <section>
              <Label>Outfit description (helps keep the clothes the same)</Label>
              <input value={garmentDesc} onChange={(e) => setGarmentDesc(e.target.value)} className="input-base"
                placeholder="e.g. a black printed T-shirt and blue jeans" maxLength={120} />
              <p className="text-[11px] mt-1" style={{ color: "var(--text-3)" }}>
                Must match the reference image exactly – a wrong colour here can make the video change the clothes.
                Leave it empty if unsure.
              </p>
            </section>

            <section>
              <Label>What should the character do?</Label>
              <textarea value={prompt} onChange={(e) => { setPrompt(e.target.value); setPlan(null); }} rows={3} maxLength={300}
                className="input-base resize-none" placeholder={EXAMPLES[0]} />
              <div className="flex flex-wrap gap-1 mt-1.5">
                {EXAMPLES.map((ex) => (
                  <button key={ex} type="button" onClick={() => { setPrompt(ex); setPlan(null); }}
                    className="text-[10px] px-1.5 py-0.5 rounded" style={{ background: "var(--input-bg)", color: "var(--text-3)" }}>
                    {ex.length > 38 ? ex.slice(0, 38) + "…" : ex}
                  </button>
                ))}
              </div>
              <p className="text-[11px] mt-1.5" style={{ color: "var(--text-3)" }}>
                One short sentence is enough: the five scene prompts are written for you.
              </p>
            </section>

            <section>
              <Label>Background</Label>
              <Segmented value={bgMode} onChange={(m) => { setBgMode(m); setPlan(null); }}
                options={[{ id: "auto", label: "Auto" }, { id: "preset", label: "Preset" }, { id: "upload", label: "Same" }, { id: "multi", label: "5 different" }]} />
              <div className="mt-2">
                {bgMode === "auto" && (
                  <div className="space-y-2">
                    <input value={sceneText} onChange={(e) => { setSceneText(e.target.value); setPlan(null); }} className="input-base text-xs"
                      placeholder="Optional: describe the background (e.g. a quiet road at sunset)" maxLength={200} />
                    <p className="text-[11px]" style={{ color: "var(--text-3)" }}>
                      No upload needed: the background is generated from the place in your sentence
                      (e.g. “sitting on the road” → a road) or from the description above, and used in all five clips.
                      If no place is mentioned, a preset is picked.
                    </p>
                  </div>
                )}
                {bgMode === "preset" && (
                  <div className="grid grid-cols-3 gap-1.5">
                    {scenes.map((s) => (
                      <button key={s.id} type="button" onClick={() => { setPresetId(s.id); setPlan(null); }}
                        className={`relative rounded-lg overflow-hidden aspect-video transition-all ${presetId === s.id ? "ring-2 ring-offset-2 ring-offset-[var(--card)] ring-[var(--accent)]" : "opacity-75 hover:opacity-100"}`}>
                        {/* eslint-disable-next-line @next/next/no-img-element */}
                        <img src={`${API}${s.image_url}`} alt={s.label} className="absolute inset-0 w-full h-full object-cover" />
                        <span className="absolute bottom-0 inset-x-0 bg-black/50 text-white text-[9px] font-semibold py-0.5">{s.label}</span>
                      </button>
                    ))}
                  </div>
                )}
                {bgMode === "multi" && (
                  <div className="space-y-2">
                    <div className="grid grid-cols-2 gap-2">
                      {CLIPS.map((n) => (
                        <FileInput key={n} label={`Clip ${n} background`} preview={previews[`bg${n}`]}
                          onFile={(f) => {
                            setFile(`bg${n}`, f, (file) => setBgFiles((prev) => prev.map((p, i) => (i === n - 1 ? file : p))));
                            setPlan(null);
                          }} />
                      ))}
                    </div>
                    <p className="text-[11px]" style={{ color: "var(--text-3)" }}>
                      Upload 5 backgrounds: clip 1 uses the first, clip 2 the second, and so on. Each clip is
                      generated on its own Hugging Face account and the five are joined into one video.
                    </p>
                  </div>
                )}
                {bgMode === "upload" && (
                  <div className="space-y-2">
                    <FileInput label="One background for all 5 clips (kept exactly)" preview={previews.bg}
                      onFile={(f) => { setFile("bg", f, setBgFile); setPlan(null); }} />
                    <input value={sceneText} onChange={(e) => setSceneText(e.target.value)} className="input-base text-xs"
                      placeholder="Optional: what is in the photo? (e.g. a lake with trees)" maxLength={200} />
                  </div>
                )}
              </div>
            </section>

            <section className="space-y-2">
              <Label>Generation</Label>
              <Segmented value={quality} onChange={(q) => { setQuality(q); setPlan(null); }}
                options={[{ id: "draft", label: "Draft · 3 s clips" }, { id: "final", label: "Final · 5 s clips" }]} />
              <Segmented value={bgMotion} onChange={setBgMotion}
                options={[{ id: "moving", label: "Moving background" }, { id: "still", label: "Still background" }]} />
              {bgMode !== "multi" && bgMotion === "still" && (
                <Segmented value={continuity} onChange={setContinuity}
                  options={[{ id: "anchor", label: "Same start frame" }, { id: "chain", label: "Chain clips" }]} />
              )}
              <p className="text-[11px]" style={{ color: "var(--text-3)" }}>
                {bgMotion === "moving"
                  ? "Your background photo moves behind the character like a following camera. The place itself is not changed."
                  : bgMode === "multi"
                  ? "Every clip starts from your try-on placed on its own background."
                  : continuity === "anchor"
                  ? "Every clip starts from your try-on reference: best identity and outfit preservation."
                  : "Each clip starts from the last frame of the previous one: smoother cuts, but drift can build up."}
              </p>
              <label className="flex items-center gap-2 text-xs" style={{ color: "var(--text-2)" }}>
                <input type="checkbox" checked={allowFallback} onChange={(e) => setAllowFallback(e.target.checked)} />
                If AI video is unavailable, use a static zoom clip (marked as “not AI”)
              </label>
            </section>

            <section>
              <Label>Voice-over script (optional)</Label>
              <textarea value={voiceScript} onChange={(e) => setVoiceScript(e.target.value)} rows={2} maxLength={1000}
                className="input-base resize-none text-xs" dir={voiceLang === "ur" ? "rtl" : "ltr"}
                placeholder={voiceLang === "ur" ? "مثال: نئی سمر کلیکشن، آج ہی آزمائیں" : "e.g. The new summer collection. Try it on today."} />
              <div className="mt-2">
                <Segmented value={voiceLang} onChange={setVoiceLang}
                  options={[{ id: "en", label: "English" }, { id: "ur", label: "اردو Urdu" }]} />
              </div>
              {hasScript && lipSync?.enabled && (
                <p className="text-[11px] mt-2 flex items-start gap-1.5" style={{ color: "var(--text-3)" }}>
                  <span className={`mt-1 w-1.5 h-1.5 rounded-full shrink-0 ${lipSync.ok ? (lipSync.busy ? "bg-amber-500" : "bg-green-500") : "bg-red-500"}`} />
                  {lipSync.ok
                    ? lipSync.busy
                      ? "Lip-sync GPU is busy right now. Your clips will wait for it."
                      : `Lip-sync GPU is online${lipSync.gpu_name ? ` (${lipSync.gpu_name})` : ""}. Clips with speech will be lip-synced.`
                    : `Lip-sync GPU is not available${lipSync.fallback ? ", so the advertisement will be made with the voice-over but without lip-sync" : ""}. ${lipSync.error ?? ""}`}
                </p>
              )}
            </section>

            <section>
              <Label>Background music (optional)</Label>
              <FileInput label="MP3 / WAV / M4A" accept="audio/*" fileName={musicFile?.name}
                onFile={(f) => setMusicFile(f)} />
            </section>
          </motion.div>

          {/* ── Right: plan, progress, clips, result ── */}
          <motion.div initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.1 }} className="space-y-5 min-w-0">
            <div className="card p-5 space-y-3">
              <div className="grid sm:grid-cols-2 gap-2">
                <button onClick={previewScenes} disabled={planning}
                  className="py-3 rounded-lg font-semibold text-sm flex items-center justify-center gap-2 border"
                  style={{ borderColor: "var(--card-border)", color: "var(--text)" }}>
                  {planning ? <Loader2 size={16} className="animate-spin" /> : <Wand2 size={16} />} Preview the 5 scenes
                </button>
                <button onClick={generate} disabled={submitting || running}
                  className="btn-primary py-3 rounded-lg font-bold text-sm flex items-center justify-center gap-2">
                  {submitting || running ? <><Loader2 size={16} className="animate-spin" />Working…</> : <><Clapperboard size={16} />Generate advertisement</>}
                </button>
              </div>
              <div className="flex items-start gap-1.5 rounded-lg p-2 text-xs" style={{ background: "var(--accent-light)", color: "var(--accent)" }}>
                <Info size={13} className="mt-0.5 shrink-0" />
                Five clips are generated with Wan 2.2 at the same time, one per connected Hugging Face account,
                then joined into one advertisement (Final: 5 × 5 s). Each clip can take a few minutes on the free GPU queue.
                Character consistency is encouraged but not guaranteed – check each clip and regenerate any that drift.
              </div>
            </div>

            {plan && !job && (
              <div className="card p-5 space-y-3">
                <p className="text-xs font-semibold uppercase tracking-wider" style={{ color: "var(--text-3)" }}>Scene plan</p>
                <p className="text-xs" style={{ color: "var(--text-2)" }}>
                  Main action: <b>{plan.analysis.primary}</b>
                  {plan.analysis.supporting && <> · supporting: <b>{plan.analysis.supporting.replace("_", " ")}</b></>}
                  {plan.analysis.follow_up && <> · then: <b>{plan.analysis.follow_up}</b></>}
                  {" "}· background: <b>{plan.background.label}</b>
                </p>
                {plan.notices.length > 0 && <Notice>{plan.notices.map((n, i) => <p key={i}>{n}</p>)}</Notice>}
                <ol className="space-y-2">
                  {plan.scenes.map((s) => (
                    <li key={s.number} className="text-xs rounded-lg p-2.5" style={{ background: "var(--input-bg)", color: "var(--text-2)" }}>
                      <b style={{ color: "var(--text)" }}>Clip {s.number} · {s.purpose}.</b> {s.action}
                    </li>
                  ))}
                </ol>
                <details className="text-[11px]" style={{ color: "var(--text-3)" }}>
                  <summary className="cursor-pointer">Shared preservation & negative instructions (added to every clip)</summary>
                  <p className="mt-1"><b>Shared:</b> {plan.shared_instructions}</p>
                  <p className="mt-1"><b>Negative:</b> {plan.negative_prompt}</p>
                </details>
              </div>
            )}

            {job && (
              <>
                <div className="card p-5 space-y-4">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-sm font-semibold truncate" style={{ color: "var(--text)" }}>“{job.input.prompt}”</p>
                    <div className="flex gap-2 shrink-0">
                      {!running && (job.status === "needs_attention" || job.status === "failed") && (
                        <button disabled={actionBusy} onClick={() => act(() => adsApi.resume(uid, job.id), "Resuming…")}
                          className="flex items-center gap-1 text-xs font-semibold px-2.5 py-1 rounded-lg"
                          style={{ background: "var(--accent-light)", color: "var(--accent)" }}>
                          <RotateCcw size={12} /> Resume
                        </button>
                      )}
                      {!running && allClipsDone && !job.final.video_url &&
                        (job.stages.assembly.status === "failed" || job.stages.lip_sync?.status === "failed") && (
                        <button disabled={actionBusy} onClick={() => act(() => adsApi.assemble(uid, job.id), "Assembling again…")}
                          className="flex items-center gap-1 text-xs font-semibold px-2.5 py-1 rounded-lg"
                          style={{ background: "var(--accent-light)", color: "var(--accent)" }}>
                          <RotateCcw size={12} /> Retry assembly
                        </button>
                      )}
                    </div>
                  </div>
                  <ProgressPanel job={job} />
                  {job.error && (
                    <div className="flex items-start gap-2 text-sm text-err"><AlertCircle size={16} className="mt-0.5 shrink-0" />{job.error.message}</div>
                  )}
                  {job.notices.length > 0 && <Notice>{job.notices.map((n, i) => <p key={i}>{n}</p>)}</Notice>}
                </div>

                {job.final.video_url && (
                  <div className="card p-5 space-y-3">
                    <div className="flex items-center justify-between">
                      <p className="text-xs font-semibold uppercase tracking-wider flex items-center gap-1.5" style={{ color: "var(--text-3)" }}>
                        <CheckCircle2 size={14} className="text-ok" /> Final advertisement
                        {job.final.duration ? ` · ${job.final.duration.toFixed(1)} s` : ""}
                        {job.final.voiceover ? " · voice-over" : ""}{job.final.music ? " · music" : ""}
                      </p>
                      <button onClick={() => adsApi.download(uid, job.id).catch((e) => toast.error(e.message))}
                        className="flex items-center gap-1 text-xs font-semibold px-2.5 py-1 rounded-lg"
                        style={{ background: "var(--accent-light)", color: "var(--accent)" }}>
                        <Download size={12} /> Download
                      </button>
                    </div>
                    <video key={job.final.video_url} src={mediaUrl(job.final.video_url)} controls playsInline
                      className="w-full rounded-lg" style={{ maxHeight: 520, background: "#000" }} />
                    {(job.final.fallback_clips ?? 0) > 0 && (
                      <Notice>{job.final.fallback_clips} of 5 clips are static zoom fallbacks, not AI animation. Regenerate them when the AI provider is available.</Notice>
                    )}
                  </div>
                )}

                <div className="grid sm:grid-cols-2 xl:grid-cols-3 gap-3">
                  {job.clips.map((c) => (
                    <ClipCard key={c.number} clip={c} busy={actionBusy} canRegenerate={refReady}
                      onRegenerate={(n) => act(() => adsApi.regenerate(uid, job.id, n), `Regenerating clip ${n}…`)} />
                  ))}
                </div>

                {job.reference_frame_url && (
                  <div className="card p-4">
                    <p className="text-xs font-semibold mb-2" style={{ color: "var(--text-3)" }}>Reference frame used for the clips</p>
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={mediaUrl(job.reference_frame_url)} alt="reference frame" className="rounded-lg max-h-64 w-auto" />
                  </div>
                )}
              </>
            )}

            {!job && !plan && (
              <div className="card p-8 text-center" style={{ color: "var(--text-3)" }}>
                <Clapperboard size={28} className="mx-auto mb-2 opacity-40" />
                <p className="text-sm">Choose a character, write one sentence, then preview or generate.</p>
              </div>
            )}

            {history.length > 0 && (
              <div className="card p-5">
                <p className="text-xs font-semibold uppercase tracking-wider mb-3 flex items-center gap-1.5" style={{ color: "var(--text-3)" }}>
                  <History size={13} /> Your advertisements
                </p>
                <div className="space-y-2">
                  {history.map((h) => (
                    <button key={h.id} type="button" onClick={() => { setPlan(null); setJob(null); setJobId(h.id); }}
                      className={`w-full flex items-center gap-3 rounded-lg p-2 text-left transition-colors ${jobId === h.id ? "ring-1 ring-[var(--accent)]" : ""}`}
                      style={{ background: "var(--input-bg)" }}>
                      {h.thumb_url ? (
                        // eslint-disable-next-line @next/next/no-img-element
                        <img src={mediaUrl(h.thumb_url)} alt="" className="w-16 h-10 object-cover rounded" />
                      ) : <div className="w-16 h-10 rounded" style={{ background: "var(--card-border)" }} />}
                      <div className="flex-1 min-w-0">
                        <p className="text-xs font-medium truncate" style={{ color: "var(--text)" }}>{h.prompt}</p>
                        <p className="text-[11px]" style={{ color: "var(--text-3)" }}>
                          {new Date(h.created_at).toLocaleString()} · {h.background} · {h.clips_completed}/5 clips
                          {h.fallback_clips > 0 ? ` · ${h.fallback_clips} fallback` : ""}
                        </p>
                      </div>
                      <span className="text-[11px] font-semibold" style={{
                        color: h.status === "completed" ? "var(--ok)" : h.status === "failed" ? "var(--err)" : "var(--accent)",
                      }}>
                        {h.status.replace("_", " ")}
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            )}
          </motion.div>
        </div>
      </div>
    </div>
  );
}
