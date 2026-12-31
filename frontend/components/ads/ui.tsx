"use client";
// Small UI pieces for the Ad Studio, matching the styles used in app/studio/page.tsx.
import { useRef } from "react";
import { Upload, CheckCircle2, AlertCircle, Loader2, Circle, RefreshCw, MinusCircle, AlertTriangle } from "lucide-react";

export function Label({ children }: { children: React.ReactNode }) {
  return (
    <p className="text-xs font-semibold uppercase tracking-wider mb-1.5" style={{ color: "var(--text-3)" }}>
      {children}
    </p>
  );
}

export function Segmented<T extends string>({ value, options, onChange }: {
  value: T; options: { id: T; label: string }[]; onChange: (v: T) => void;
}) {
  return (
    <div className="grid gap-1 rounded-xl p-1"
      style={{ background: "var(--input-bg)", gridTemplateColumns: `repeat(${options.length}, minmax(0, 1fr))` }}>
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

export function FileInput({ label, preview, onFile, accept = "image/*", fileName }: {
  label: string; preview?: string | null; onFile: (f: File) => void; accept?: string; fileName?: string | null;
}) {
  const ref = useRef<HTMLInputElement>(null);
  return (
    <div
      onClick={() => ref.current?.click()}
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) onFile(f); }}
      className="dropzone relative rounded-xl border-2 border-dashed cursor-pointer overflow-hidden"
      style={{ borderColor: "var(--input-border)", background: "var(--input-bg)", height: preview ? "10rem" : "5.5rem" }}
    >
      <input ref={ref} type="file" accept={accept} className="hidden"
        onChange={(e) => { const f = e.target.files?.[0]; if (f) onFile(f); e.target.value = ""; }} />
      {preview ? (
        <>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={preview} alt={label} className="absolute inset-0 w-full h-full object-cover" />
          <div className="absolute inset-0 bg-black/30 flex items-center justify-center opacity-0 hover:opacity-100 transition-opacity">
            <span className="text-white text-xs bg-black/50 px-2 py-1 rounded">Change</span>
          </div>
        </>
      ) : (
        <div className="flex flex-col items-center justify-center h-full gap-1 px-2 text-center" style={{ color: "var(--text-3)" }}>
          <Upload size={18} style={{ color: "var(--accent)" }} />
          <span className="text-xs font-medium">{fileName ?? label}</span>
          {!fileName && <span className="text-[11px]">Drag & drop or click</span>}
        </div>
      )}
    </div>
  );
}

export function Notice({ children, tone = "warn" }: { children: React.ReactNode; tone?: "warn" | "info" }) {
  const style = tone === "warn"
    ? { background: "var(--warn-bg)", borderColor: "var(--warn-border)", color: "var(--warn-text)" }
    : { background: "var(--accent-light)", borderColor: "transparent", color: "var(--accent)" };
  return (
    <div className="flex items-start gap-2 rounded-lg p-3 text-xs border" style={style}>
      <AlertTriangle size={14} className="mt-0.5 shrink-0" />
      <div className="space-y-1">{children}</div>
    </div>
  );
}

const STATUS_TEXT: Record<string, string> = {
  pending: "Waiting", processing: "Working", completed: "Done", failed: "Failed",
  regeneration_requested: "Queued again", skipped: "Skipped", queued: "Queued",
  needs_attention: "Needs attention",
};

export function StatusIcon({ status, size = 15 }: { status: string; size?: number }) {
  if (status === "completed") return <CheckCircle2 size={size} className="text-ok shrink-0" />;
  if (status === "failed") return <AlertCircle size={size} className="text-err shrink-0" />;
  if (status === "processing") return <Loader2 size={size} className="animate-spin shrink-0" style={{ color: "var(--accent)" }} />;
  if (status === "regeneration_requested") return <RefreshCw size={size} className="shrink-0" style={{ color: "var(--accent)" }} />;
  if (status === "skipped") return <MinusCircle size={size} className="shrink-0" style={{ color: "var(--text-3)" }} />;
  return <Circle size={size} className="shrink-0" style={{ color: "var(--text-3)" }} />;
}

export function StatusText({ status }: { status: string }) {
  return <>{STATUS_TEXT[status] ?? status}</>;
}
