"use client";
import { useEffect, useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import {
  RefreshCw, CheckCircle2, Clock, XCircle, ImageIcon,
  Eye, RotateCcw, Trash2, X, AlertTriangle, ChevronRight,
} from "lucide-react";
import { toast } from "sonner";

interface JobStep { step: number; label: string; url: string; }
interface Job {
  id: string;
  userId: string;
  userName: string;
  status: "completed" | "processing" | "failed";
  steps: number;
  createdAt: string;
  results?: JobStep[];
}

const DEMO_JOBS: Job[] = [
  {
    id: "job-001", userId: "admin-1", userName: "Admin",
    status: "completed", steps: 6,
    createdAt: new Date(Date.now() - 3600000).toISOString(),
    results: [
      { step: 1, label: "Original Image",       url: "https://picsum.photos/seed/10/300/200" },
      { step: 2, label: "Resized & Normalized",  url: "https://picsum.photos/seed/20/300/200" },
      { step: 3, label: "Background Removed",    url: "https://picsum.photos/seed/30/300/200" },
      { step: 4, label: "Face Detected",         url: "https://picsum.photos/seed/40/300/200" },
      { step: 5, label: "Body Segmented",        url: "https://picsum.photos/seed/50/300/200" },
      { step: 6, label: "Color Palette",         url: "https://picsum.photos/seed/60/300/200" },
    ],
  },
  {
    id: "job-002", userId: "admin-1", userName: "Admin",
    status: "failed", steps: 3,
    createdAt: new Date(Date.now() - 7200000).toISOString(),
  },
];

const STATUS_CFG = {
  completed:  { icon: CheckCircle2, label: "Completed",  cls: "badge-ok" },
  processing: { icon: Clock,        label: "Processing", cls: "badge-warn" },
  failed:     { icon: XCircle,      label: "Failed",     cls: "badge-err" },
};

export default function JobsMonitorPage() {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [selected, setSelected] = useState<Job | null>(null);
  const [deleteId, setDeleteId] = useState<string | null>(null);

  const load = () => {
    const stored: Job[] = JSON.parse(localStorage.getItem("rsm_jobs") ?? "[]");
    const all = [...DEMO_JOBS, ...stored];
    const unique = all.filter((j, i, arr) => arr.findIndex((x) => x.id === j.id) === i);
    setJobs(unique.sort((a, b) => new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime()));
  };

  useEffect(() => { load(); }, []);

  const handleRetry = (job: Job) => {
    const stored: Job[] = JSON.parse(localStorage.getItem("rsm_jobs") ?? "[]");
    const updated = stored.map((j) => j.id === job.id ? { ...j, status: "processing" as const } : j);
    localStorage.setItem("rsm_jobs", JSON.stringify(updated));
    // Simulate retry completing after 3s
    toast.info(`Job ${job.id} restarted.`);
    setTimeout(() => {
      const latest: Job[] = JSON.parse(localStorage.getItem("rsm_jobs") ?? "[]");
      const done = latest.map((j) => j.id === job.id ? { ...j, status: "completed" as const, steps: 6 } : j);
      localStorage.setItem("rsm_jobs", JSON.stringify(done));
      load();
      toast.success(`Job ${job.id} completed.`);
    }, 3000);
    load();
  };

  const handleDelete = () => {
    if (!deleteId) return;
    // Remove from demo list too (in-memory)
    const stored: Job[] = JSON.parse(localStorage.getItem("rsm_jobs") ?? "[]");
    localStorage.setItem("rsm_jobs", JSON.stringify(stored.filter((j) => j.id !== deleteId)));
    toast.success("Job deleted.");
    setDeleteId(null);
    if (selected?.id === deleteId) setSelected(null);
    load();
  };

  const counts = {
    total:      jobs.length,
    completed:  jobs.filter((j) => j.status === "completed").length,
    processing: jobs.filter((j) => j.status === "processing").length,
    failed:     jobs.filter((j) => j.status === "failed").length,
  };

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-xl font-bold mb-1" style={{ color: "var(--text)" }}>Jobs Monitor</h2>
          <p className="text-sm" style={{ color: "var(--text-3)" }}>All preprocessing pipeline runs</p>
        </div>
        <button
          onClick={load}
          className="flex items-center gap-1.5 px-3 py-2 rounded-lg text-sm font-medium"
          style={{ background: "var(--input-bg)", color: "var(--text-2)" }}
        >
          <RefreshCw size={14} /> Refresh
        </button>
      </div>

      {/* Stats */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        {[
          { label: "Total Jobs",  value: counts.total,      color: "var(--accent)" },
          { label: "Completed",   value: counts.completed,  color: "var(--ok)" },
          { label: "Processing",  value: counts.processing, color: "#d97706" },
          { label: "Failed",      value: counts.failed,     color: "var(--err)" },
        ].map((s, i) => (
          <motion.div key={s.label} initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.06 }} className="card p-4">
            <p className="text-xs font-medium mb-1" style={{ color: "var(--text-3)" }}>{s.label}</p>
            <p className="text-2xl font-bold" style={{ color: s.color }}>{s.value}</p>
          </motion.div>
        ))}
      </div>

      {/* Jobs Table */}
      <motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.2 }} className="card overflow-hidden">
        <div className="px-5 py-4 border-b flex items-center gap-2" style={{ borderColor: "var(--card-border)" }}>
          <ImageIcon size={15} style={{ color: "var(--accent)" }} />
          <h3 className="text-sm font-semibold" style={{ color: "var(--text)" }}>Processing Jobs</h3>
        </div>
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b" style={{ borderColor: "var(--card-border)", background: "var(--input-bg)" }}>
              {["Job ID", "User", "Status", "Steps", "Started", "Actions"].map((h) => (
                <th key={h} className="text-left px-4 py-3 text-xs font-semibold uppercase tracking-wider" style={{ color: "var(--text-3)" }}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {jobs.length === 0 ? (
              <tr><td colSpan={6} className="text-center py-12 text-sm" style={{ color: "var(--text-3)" }}>No jobs yet.</td></tr>
            ) : jobs.map((job) => {
              const cfg = STATUS_CFG[job.status];
              return (
                <tr key={job.id} className="border-b last:border-0" style={{ borderColor: "var(--card-border)" }}>
                  <td className="px-4 py-3 font-mono text-xs" style={{ color: "var(--text-3)" }}>{job.id}</td>
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-2">
                      <div className="w-6 h-6 rounded-full flex items-center justify-center text-xs font-bold text-white bg-grad">
                        {job.userName[0].toUpperCase()}
                      </div>
                      <span style={{ color: "var(--text)" }}>{job.userName}</span>
                    </div>
                  </td>
                  <td className="px-4 py-3">
                    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-semibold ${cfg.cls}`}>
                      <cfg.icon size={11} /> {cfg.label}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-sm" style={{ color: "var(--text-2)" }}>{job.steps} / 6</td>
                  <td className="px-4 py-3 text-xs" style={{ color: "var(--text-3)" }}>{new Date(job.createdAt).toLocaleString()}</td>
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-1">
                      {/* View Details */}
                      <button
                        onClick={() => setSelected(job)}
                        className="w-7 h-7 rounded-lg flex items-center justify-center transition-colors hover:opacity-80"
                        style={{ background: "var(--accent-light)", color: "var(--accent)" }}
                        title="View details"
                      >
                        <Eye size={13} />
                      </button>
                      {/* Retry (only for failed) */}
                      {job.status === "failed" && (
                        <button
                          onClick={() => handleRetry(job)}
                          className="w-7 h-7 rounded-lg flex items-center justify-center transition-colors hover:opacity-80 badge-warn"
                          title="Retry job"
                        >
                          <RotateCcw size={13} />
                        </button>
                      )}
                      {/* Delete */}
                      <button
                        onClick={() => setDeleteId(job.id)}
                        className="w-7 h-7 rounded-lg flex items-center justify-center transition-colors hover-err"
                        style={{ color: "var(--err)" }}
                        title="Delete job"
                      >
                        <Trash2 size={13} />
                      </button>
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </motion.div>

      {/* ── Job Details Modal ─────────────────────────── */}
      <AnimatePresence>
        {selected && (
          <motion.div
            initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
            className="fixed inset-0 z-50 flex items-center justify-center px-4"
            data-backdrop=""
            onClick={() => setSelected(null)}
          >
            <motion.div
              initial={{ scale: 0.95, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} exit={{ scale: 0.95, opacity: 0 }}
              className="card w-full max-w-2xl max-h-[85vh] overflow-y-auto"
              onClick={(e) => e.stopPropagation()}
            >
              {/* Modal header */}
              <div className="flex items-center justify-between px-6 py-4 border-b sticky top-0" style={{ borderColor: "var(--card-border)", background: "var(--card)" }}>
                <div>
                  <h3 className="font-semibold" style={{ color: "var(--text)" }}>Job Details</h3>
                  <p className="text-xs font-mono mt-0.5" style={{ color: "var(--text-3)" }}>{selected.id}</p>
                </div>
                <button onClick={() => setSelected(null)} style={{ color: "var(--text-3)" }}><X size={18} /></button>
              </div>

              <div className="p-6 space-y-5">
                {/* Meta */}
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                  {[
                    { label: "User",    value: selected.userName },
                    { label: "Status",  value: STATUS_CFG[selected.status].label },
                    { label: "Steps",   value: `${selected.steps} / 6` },
                    { label: "Started", value: new Date(selected.createdAt).toLocaleString() },
                  ].map((m) => (
                    <div key={m.label} className="p-3 rounded-lg" style={{ background: "var(--input-bg)" }}>
                      <p className="text-xs mb-1" style={{ color: "var(--text-3)" }}>{m.label}</p>
                      <p className="text-sm font-semibold" style={{ color: "var(--text)" }}>{m.value}</p>
                    </div>
                  ))}
                </div>

                {/* Step results */}
                {selected.results && selected.results.length > 0 ? (
                  <div>
                    <p className="text-xs font-semibold uppercase tracking-wider mb-3" style={{ color: "var(--text-3)" }}>Step Results</p>
                    <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
                      {selected.results.map((r) => (
                        <div key={r.step} className="rounded-lg overflow-hidden border" style={{ borderColor: "var(--card-border)" }}>
                          <div className="relative aspect-[4/3]" style={{ background: "var(--input-bg)" }}>
                            {/* eslint-disable-next-line @next/next/no-img-element */}
                            <img src={r.url} alt={r.label} className="w-full h-full object-cover" />
                            <span className="absolute top-1.5 left-1.5 px-1.5 py-0.5 rounded text-xs font-bold text-white bg-grad">
                              {r.step}
                            </span>
                          </div>
                          <p className="px-2 py-1.5 text-xs font-medium truncate" style={{ color: "var(--text-2)" }}>{r.label}</p>
                        </div>
                      ))}
                    </div>
                  </div>
                ) : (
                  <div className="py-8 text-center rounded-lg" style={{ background: "var(--input-bg)" }}>
                    <p className="text-sm" style={{ color: "var(--text-3)" }}>
                      {selected.status === "failed" ? "Job failed — no results available." : "No step results stored for this job."}
                    </p>
                    {selected.status === "failed" && (
                      <button
                        onClick={() => { handleRetry(selected); setSelected(null); }}
                        className="mt-3 inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-sm font-semibold badge-warn"
                      >
                        <RotateCcw size={14} /> Retry Job
                      </button>
                    )}
                  </div>
                )}

                {/* Actions */}
                <div className="flex gap-2 pt-2 border-t" style={{ borderColor: "var(--card-border)" }}>
                  {selected.status === "failed" && (
                    <button
                      onClick={() => { handleRetry(selected); setSelected(null); }}
                      className="flex items-center gap-1.5 px-4 py-2 rounded-lg text-sm font-semibold badge-warn"
                    >
                      <RotateCcw size={14} /> Retry
                    </button>
                  )}
                  <button
                    onClick={() => { setDeleteId(selected.id); setSelected(null); }}
                    className="flex items-center gap-1.5 px-4 py-2 rounded-lg text-sm font-semibold badge-err"
                  >
                    <Trash2 size={14} /> Delete Job
                  </button>
                  <button
                    onClick={() => setSelected(null)}
                    className="ml-auto flex items-center gap-1.5 px-4 py-2 rounded-lg text-sm font-medium border"
                    style={{ borderColor: "var(--card-border)", color: "var(--text-2)" }}
                  >
                    Close <ChevronRight size={14} />
                  </button>
                </div>
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* ── Delete Confirm Dialog ─────────────────────── */}
      <AnimatePresence>
        {deleteId && (
          <motion.div
            initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
            className="fixed inset-0 z-50 flex items-center justify-center px-4"
            data-backdrop=""
            onClick={() => setDeleteId(null)}
          >
            <motion.div
              initial={{ scale: 0.95, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} exit={{ scale: 0.95, opacity: 0 }}
              className="card p-6 w-full max-w-sm"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="flex items-start gap-3 mb-4">
                <div className="w-9 h-9 rounded-lg tile-err flex items-center justify-center flex-shrink-0">
                  <AlertTriangle size={18} className="text-err" />
                </div>
                <div>
                  <h3 className="font-semibold text-sm" style={{ color: "var(--text)" }}>Delete Job</h3>
                  <p className="text-xs mt-0.5" style={{ color: "var(--text-3)" }}>
                    This will delete the job and all its preprocessing results. Cannot be undone.
                  </p>
                </div>
              </div>
              <div className="flex gap-2">
                <button
                  onClick={() => setDeleteId(null)}
                  className="flex-1 py-2 rounded-lg text-sm font-medium border"
                  style={{ borderColor: "var(--card-border)", color: "var(--text-2)" }}
                >
                  Cancel
                </button>
                <button
                  onClick={handleDelete}
                  className="flex-1 py-2 rounded-lg text-sm font-semibold btn-danger transition-colors"
                >
                  Delete
                </button>
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
