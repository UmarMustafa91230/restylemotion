"use client";
// Real backend progress: every row is a stage or clip status reported by GET /api/ads/{id}.
import type { AdJob } from "@/lib/adsApi";
import { StatusIcon, StatusText } from "./ui";

export default function ProgressPanel({ job }: { job: AdJob }) {
  const s = job.stages;
  const rows: { key: string; label: string; status: string; detail?: string; error?: string | null }[] = [
    { key: "analysis", label: "Prompt analysis", status: s.analysis.status },
    { key: "scenes", label: "Scene prompt generation", status: s.scenes.status },
    { key: "reference", label: "Character & background reference", status: s.reference.status,
      detail: s.reference.detail, error: s.reference.error },
    ...job.clips.map((c) => ({
      key: `clip${c.number}`, label: `Clip ${c.number} generation`, status: c.status,
      detail: c.status === "processing" ? c.detail : undefined,
      error: c.status === "failed" ? c.error?.message : null,
    })),
    // Only shown when the server ran (or is going to run) lip-sync for this advertisement.
    ...(s.lip_sync && s.lip_sync.status !== "skipped"
      ? [{ key: "lip_sync", label: "Lip-sync (speaking clips)", status: s.lip_sync.status,
           detail: s.lip_sync.detail, error: s.lip_sync.error }]
      : []),
    { key: "assembly", label: "Final video assembly", status: s.assembly.status,
      detail: s.assembly.detail, error: s.assembly.error },
    { key: "voiceover", label: "Voice-over & music", status: s.voiceover.status,
      detail: s.voiceover.detail, error: s.voiceover.status === "failed" ? s.voiceover.error : null },
  ];
  const pct = job.progress.percent;
  return (
    <div className="space-y-3">
      <div>
        <div className="flex justify-between text-xs mb-1" style={{ color: "var(--text-3)" }}>
          <span>{job.progress.clips_completed} of {job.progress.clips_total} clips ready</span>
          <span className="font-semibold" style={{ color: "var(--text)" }}>{pct}%</span>
        </div>
        <div className="h-2 rounded-full overflow-hidden" style={{ background: "var(--input-bg)" }}>
          <div className="h-full rounded-full transition-all duration-700 progress-fill" style={{ width: `${pct}%` }} />
        </div>
        <p className="text-[11px] mt-1" style={{ color: "var(--text-3)" }}>
          Progress counts finished steps only, as reported by the server.
        </p>
      </div>
      <ol className="space-y-1.5">
        {rows.map((r) => (
          <li key={r.key} className="text-sm">
            <div className="flex items-center gap-2" style={{ color: r.status === "pending" ? "var(--text-3)" : "var(--text)" }}>
              <StatusIcon status={r.status} />
              <span className="flex-1">{r.label}</span>
              <span className="text-[11px]" style={{ color: "var(--text-3)" }}><StatusText status={r.status} /></span>
            </div>
            {r.detail && r.status === "processing" && (
              <p className="text-[11px] pl-6" style={{ color: "var(--text-3)" }}>{r.detail}</p>
            )}
            {r.error && <p className="text-[11px] pl-6 text-err">{r.error}</p>}
          </li>
        ))}
      </ol>
    </div>
  );
}
