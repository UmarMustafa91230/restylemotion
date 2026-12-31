"use client";
import { useState } from "react";
import { RefreshCw, ChevronDown, ChevronUp, AlertTriangle } from "lucide-react";
import { mediaUrl, type AdClip } from "@/lib/adsApi";
import { StatusIcon, StatusText } from "./ui";

export default function ClipCard({ clip, canRegenerate, onRegenerate, busy }: {
  clip: AdClip; canRegenerate: boolean; onRegenerate: (n: number) => void; busy: boolean;
}) {
  const [showPrompt, setShowPrompt] = useState(false);
  const warnings = clip.validation?.warnings ?? [];
  const working = clip.status === "processing" || clip.status === "regeneration_requested";
  const badge = clip.source === "ai"
    ? { bg: "var(--ok-bg)", color: "var(--ok)" }
    : clip.source ? { bg: "#fef3c7", color: "#92400e" } : null;

  return (
    <div className="card p-3 space-y-2">
      <div className="flex items-center gap-2">
        <StatusIcon status={clip.status} />
        <p className="text-sm font-semibold flex-1" style={{ color: "var(--text)" }}>
          Clip {clip.number} <span className="font-normal" style={{ color: "var(--text-3)" }}>· {clip.purpose}</span>
        </p>
        <span className="text-[11px]" style={{ color: "var(--text-3)" }}><StatusText status={clip.status} /></span>
      </div>

      <div className="relative rounded-lg overflow-hidden aspect-video flex items-center justify-center" style={{ background: "#000" }}>
        {!clip.video_url && clip.reference_url && (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={mediaUrl(clip.reference_url)} alt="" className="absolute inset-0 w-full h-full object-cover opacity-50" />
        )}
        {clip.video_url ? (
          <video key={clip.video_url} src={mediaUrl(clip.video_url)} controls loop muted playsInline preload="metadata"
            className="w-full h-full object-contain" />
        ) : (
          <span className="relative text-xs text-white/80 px-3 text-center">
            {working ? (clip.detail || "Generating…") : clip.status === "failed" ? "No video" : "Waiting"}
          </span>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
        {badge && clip.source_label && (
          <span className="px-1.5 py-0.5 rounded font-semibold" style={{ background: badge.bg, color: badge.color }}>
            {clip.source_label}
          </span>
        )}
        {clip.provider && <span style={{ color: "var(--text-3)" }}>provider: {clip.provider}</span>}
        {clip.attempt > 1 && <span style={{ color: "var(--text-3)" }}>take {clip.attempt}</span>}
        {clip.input_frame === "previous_clip_last_frame" && (
          <span style={{ color: "var(--text-3)" }}>continues from an earlier clip</span>
        )}
      </div>

      {clip.status === "failed" && clip.error && <p className="text-xs text-err">{clip.error.message}</p>}
      {warnings.length > 0 && clip.status === "completed" && (
        <div className="flex items-start gap-1.5 text-[11px] rounded p-2"
          style={{ background: "var(--warn-bg)", color: "var(--warn-text)" }}>
          <AlertTriangle size={12} className="mt-0.5 shrink-0" />
          <div>
            <p className="font-semibold">Check this clip (automatic colour/motion check, not face recognition):</p>
            {warnings.map((w, i) => <p key={i}>{w}</p>)}
          </div>
        </div>
      )}

      <div className="flex items-center justify-between gap-2">
        {clip.prompt ? (
          <button type="button" onClick={() => setShowPrompt((v) => !v)}
            className="flex items-center gap-1 text-[11px] font-semibold" style={{ color: "var(--accent)" }}>
            {showPrompt ? <ChevronUp size={12} /> : <ChevronDown size={12} />} Prompt
          </button>
        ) : <span />}
        <button type="button" disabled={!canRegenerate || working || busy} onClick={() => onRegenerate(clip.number)}
          className="flex items-center gap-1 text-[11px] font-semibold px-2 py-1 rounded-lg disabled:opacity-40"
          style={{ background: "var(--accent-light)", color: "var(--accent)" }}>
          <RefreshCw size={11} /> Regenerate
        </button>
      </div>
      {showPrompt && clip.prompt && (
        <div className="text-[11px] space-y-1 rounded p-2" style={{ background: "var(--input-bg)", color: "var(--text-2)" }}>
          <p><b>Action:</b> {clip.action}</p>
          <p><b>Full prompt ({clip.word_count} words):</b> {clip.prompt}</p>
        </div>
      )}
    </div>
  );
}
