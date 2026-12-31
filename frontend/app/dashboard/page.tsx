"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { motion, AnimatePresence } from "framer-motion";
import Link from "next/link";
import Image from "next/image";
import {
  FolderOpen, Clock, BarChart2, Plus, Trash2, Eye,
  AlertTriangle, X, ImageIcon, CheckCircle2, Clapperboard, CalendarDays,
} from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { toast } from "sonner";

interface ResultItem { step: number; label: string; url: string; }
interface Project {
  id: string;
  name: string;
  status: "saved";
  results: ResultItem[];
  savedAt: string;
}

type Tab = "projects" | "history" | "stats";

export default function DashboardPage() {
  const { user, loading } = useAuth();
  const router = useRouter();
  const [tab, setTab] = useState<Tab>("projects");
  const [projects, setProjects] = useState<Project[]>([]);
  const [deleteId, setDeleteId] = useState<string | null>(null);
  const [viewProject, setViewProject] = useState<Project | null>(null);

  useEffect(() => {
    if (loading) return;
    if (!user) { router.replace("/login"); return; }
    loadProjects();
  }, [user, loading, router]);

  const loadProjects = () => {
    const session = localStorage.getItem("rsm_session");
    const u = session ? JSON.parse(session) : null;
    if (!u) return;
    const key = `rsm_projects_${u.id}`;
    setProjects(JSON.parse(localStorage.getItem(key) ?? "[]"));
  };

  const handleDelete = () => {
    if (!deleteId || !user) return;
    const key = `rsm_projects_${user.id}`;
    const updated = projects.filter((p) => p.id !== deleteId);
    localStorage.setItem(key, JSON.stringify(updated));
    setProjects(updated);
    toast.success("Project deleted.");
    setDeleteId(null);
  };

  if (loading || !user) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <div className="w-6 h-6 rounded-full border-2 animate-spin" style={{ borderColor: "var(--accent)", borderTopColor: "transparent" }} />
      </div>
    );
  }

  const TABS = [
    { id: "projects" as Tab, icon: FolderOpen, label: "Projects" },
    { id: "history"  as Tab, icon: Clock,      label: "History" },
    { id: "stats"    as Tab, icon: BarChart2,   label: "Stats" },
  ];

  return (
    <div className="pt-20 min-h-screen px-4 pb-16">
      <div className="max-w-6xl mx-auto">
        {/* Header */}
        <motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.45 }}
          className="hero-panel p-6 sm:p-8 mb-6">
          <div className="relative z-10 flex flex-col sm:flex-row sm:items-center justify-between gap-5">
            <div>
              <p className="text-xs font-semibold uppercase tracking-wider text-white/75 mb-1">Dashboard</p>
              <h1 className="text-2xl sm:text-3xl font-extrabold mb-1 text-white">Welcome back, {user.name}</h1>
              <p className="text-sm text-white/85">Your saved projects and what you have made so far.</p>
            </div>
            <div className="flex flex-wrap gap-2">
              <Link href="/ads"
                className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl font-semibold text-sm bg-white text-[#16132b] transition-transform hover:-translate-y-0.5 hover:shadow-xl">
                <Clapperboard size={16} /> New advertisement
              </Link>
              <Link href="/studio"
                className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl font-semibold text-sm text-white border border-white/40 bg-white/10 transition-colors hover:bg-white/20">
                <Plus size={16} /> New try-on
              </Link>
            </div>
          </div>
        </motion.div>

        {/* Quick stats row */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 mb-8">
          {[
            { label: "Total projects", value: projects.length, icon: FolderOpen },
            { label: "Images saved",   value: projects.reduce((n, p) => n + p.results.length, 0), icon: ImageIcon },
            { label: "This month",     value: projects.filter((p) => { const d = new Date(p.savedAt), now = new Date(); return d.getMonth() === now.getMonth() && d.getFullYear() === now.getFullYear(); }).length, icon: CalendarDays },
          ].map((s, i) => (
            <motion.div key={s.label} initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.1 + i * 0.07 }}
              className="card card-hover p-5 flex items-center gap-4">
              <span className="icon-tile w-11 h-11 shrink-0"><s.icon size={20} /></span>
              <div>
                <p className="text-2xl font-extrabold font-display leading-none mb-1" style={{ color: "var(--text)" }}>{s.value}</p>
                <p className="text-xs" style={{ color: "var(--text-3)" }}>{s.label}</p>
              </div>
            </motion.div>
          ))}
        </div>

        {/* Tabs */}
        <div className="flex gap-1 mb-6 p-1 rounded-xl w-fit" style={{ background: "var(--input-bg)" }}>
          {TABS.map((t) => (
            <button
              key={t.id}
              onClick={() => setTab(t.id)}
              className="relative flex items-center gap-1.5 px-4 py-2 rounded-lg text-sm font-medium transition-colors"
              style={{ color: tab === t.id ? "var(--accent)" : "var(--text-3)" }}
            >
              {tab === t.id && (
                <motion.span layoutId="dash-tab" className="absolute inset-0 rounded-lg"
                  style={{ background: "var(--card)", boxShadow: "var(--shadow-sm)" }}
                  transition={{ type: "spring", stiffness: 420, damping: 34 }} />
              )}
              <span className="relative flex items-center gap-1.5"><t.icon size={15} /> {t.label}</span>
            </button>
          ))}
        </div>

        {/* ── Projects Tab ─────────────────────────────── */}
        {tab === "projects" && (
          <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }}>
            {projects.length === 0 ? (
              <div className="card p-12 sm:p-16 text-center">
                <span className="icon-tile w-16 h-16 mb-4 animate-float" style={{ borderRadius: "1rem" }}><FolderOpen size={28} /></span>
                <h3 className="font-semibold mb-2" style={{ color: "var(--text)" }}>No projects yet</h3>
                <p className="text-sm mb-6" style={{ color: "var(--text-3)" }}>
                  Go to Studio, process images, and save your project here.
                </p>
                <Link href="/studio" className="btn-primary inline-flex items-center gap-2 px-5 py-2.5 rounded-xl font-semibold text-sm">
                  <Plus size={16} /> Create First Project
                </Link>
              </div>
            ) : (
              <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-5">
                {projects.map((p, i) => (
                  <motion.div
                    key={p.id}
                    initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.06 }}
                    whileHover={{ y: -3, transition: { duration: 0.18 } }}
                    className="card overflow-hidden group"
                  >
                    {/* Thumbnail grid */}
                    <div className="grid grid-cols-3 gap-0.5 aspect-video overflow-hidden" style={{ background: "var(--input-bg)" }}>
                      {p.results.slice(0, 3).map((r) => (
                        <div key={r.step} className="relative overflow-hidden">
                          <Image src={r.url} alt={r.label} fill className="object-cover" unoptimized={r.url.startsWith("data:")} />
                        </div>
                      ))}
                      {p.results.length === 0 && (
                        <div className="col-span-3 flex items-center justify-center">
                          <ImageIcon size={24} style={{ color: "var(--text-3)" }} />
                        </div>
                      )}
                    </div>
                    <div className="p-4">
                      <div className="flex items-start justify-between gap-2 mb-2">
                        <div>
                          <h3 className="font-semibold text-sm" style={{ color: "var(--text)" }}>{p.name}</h3>
                          <p className="text-xs mt-0.5" style={{ color: "var(--text-3)" }}>
                            {new Date(p.savedAt).toLocaleDateString()} · {p.results.length} steps
                          </p>
                        </div>
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-semibold badge-ok flex-shrink-0">
                          <CheckCircle2 size={10} /> Saved
                        </span>
                      </div>
                      <div className="flex gap-2 mt-3">
                        <button
                          onClick={() => setViewProject(p)}
                          className="flex-1 flex items-center justify-center gap-1.5 py-1.5 rounded-lg text-xs font-medium border transition-colors"
                          style={{ borderColor: "var(--card-border)", color: "var(--text-2)" }}
                        >
                          <Eye size={13} /> View
                        </button>
                        <button
                          onClick={() => setDeleteId(p.id)}
                          className="w-8 h-8 rounded-lg flex items-center justify-center transition-colors hover-err flex-shrink-0"
                          style={{ color: "var(--err)" }}
                        >
                          <Trash2 size={13} />
                        </button>
                      </div>
                    </div>
                  </motion.div>
                ))}
              </div>
            )}
          </motion.div>
        )}

        {/* ── History Tab ──────────────────────────────── */}
        {tab === "history" && (
          <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="card overflow-hidden">
            {projects.length === 0 ? (
              <div className="py-14 text-center">
                <Clock size={36} className="mx-auto mb-3 opacity-20" style={{ color: "var(--text-3)" }} />
                <p className="text-sm" style={{ color: "var(--text-3)" }}>No processing history yet.</p>
              </div>
            ) : (
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b" style={{ borderColor: "var(--card-border)", background: "var(--input-bg)" }}>
                    {["Project", "Steps", "Status", "Date", ""].map((h) => (
                      <th key={h} className="text-left px-5 py-3 text-xs font-semibold uppercase tracking-wider" style={{ color: "var(--text-3)" }}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {[...projects].reverse().map((p) => (
                    <tr key={p.id} className="table-row border-b last:border-0" style={{ borderColor: "var(--card-border)" }}>
                      <td className="px-5 py-3 font-medium" style={{ color: "var(--text)" }}>{p.name}</td>
                      <td className="px-5 py-3" style={{ color: "var(--text-2)" }}>{p.results.length} / 6</td>
                      <td className="px-5 py-3">
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-semibold badge-ok">
                          <CheckCircle2 size={10} /> Saved
                        </span>
                      </td>
                      <td className="px-5 py-3 text-xs" style={{ color: "var(--text-3)" }}>{new Date(p.savedAt).toLocaleString()}</td>
                      <td className="px-5 py-3">
                        <button onClick={() => setViewProject(p)} className="text-xs font-medium" style={{ color: "var(--accent)" }}>View →</button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </motion.div>
        )}

        {/* ── Stats Tab ────────────────────────────────── */}
        {tab === "stats" && (
          <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="grid sm:grid-cols-2 gap-5">
            <div className="card p-6">
              <h3 className="text-sm font-semibold mb-4" style={{ color: "var(--text)" }}>Processing Summary</h3>
              <div className="space-y-3">
                {[
                  { label: "Total Projects",    value: projects.length },
                  { label: "Images Processed",  value: projects.reduce((s, p) => s + p.results.length, 0) },
                  { label: "Avg Steps / Project", value: projects.length ? (projects.reduce((s, p) => s + p.results.length, 0) / projects.length).toFixed(1) : "—" },
                  { label: "Account Created",   value: new Date(user.createdAt).toLocaleDateString() },
                ].map((s) => (
                  <div key={s.label} className="flex items-center justify-between py-2 border-b last:border-0" style={{ borderColor: "var(--card-border)" }}>
                    <span className="text-sm" style={{ color: "var(--text-2)" }}>{s.label}</span>
                    <span className="text-sm font-semibold" style={{ color: "var(--text)" }}>{s.value}</span>
                  </div>
                ))}
              </div>
            </div>
            <div className="card p-6">
              <h3 className="text-sm font-semibold mb-4" style={{ color: "var(--text)" }}>Account Info</h3>
              <div className="space-y-3">
                {[
                  { label: "Name",  value: user.name },
                  { label: "Email", value: user.email },
                  { label: "Role",  value: user.role },
                  { label: "User ID", value: user.id },
                ].map((s) => (
                  <div key={s.label} className="flex items-center justify-between py-2 border-b last:border-0" style={{ borderColor: "var(--card-border)" }}>
                    <span className="text-sm" style={{ color: "var(--text-2)" }}>{s.label}</span>
                    <span className="text-sm font-semibold font-mono truncate max-w-[180px]" style={{ color: "var(--text)" }}>{s.value}</span>
                  </div>
                ))}
              </div>
            </div>
          </motion.div>
        )}
      </div>

      {/* ── View Project Modal ───────────────────────── */}
      <AnimatePresence>
        {viewProject && (
          <motion.div
            initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
            className="fixed inset-0 z-50 flex items-center justify-center px-4"
            data-backdrop=""
            onClick={() => setViewProject(null)}
          >
            <motion.div
              initial={{ scale: 0.95, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} exit={{ scale: 0.95, opacity: 0 }}
              className="card w-full max-w-2xl max-h-[85vh] overflow-y-auto"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="flex items-center justify-between px-6 py-4 border-b sticky top-0" style={{ borderColor: "var(--card-border)", background: "var(--card)" }}>
                <div>
                  <h3 className="font-semibold" style={{ color: "var(--text)" }}>{viewProject.name}</h3>
                  <p className="text-xs mt-0.5" style={{ color: "var(--text-3)" }}>Saved {new Date(viewProject.savedAt).toLocaleString()}</p>
                </div>
                <button onClick={() => setViewProject(null)} style={{ color: "var(--text-3)" }}><X size={18} /></button>
              </div>
              <div className="p-6">
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
                  {viewProject.results.map((r) => (
                    <div key={r.step} className="rounded-lg overflow-hidden border" style={{ borderColor: "var(--card-border)" }}>
                      <div className="relative aspect-[4/3]" style={{ background: "var(--input-bg)" }}>
                        <Image src={r.url} alt={r.label} fill className="object-cover" unoptimized={r.url.startsWith("data:")} />
                        <span className="absolute top-1.5 left-1.5 px-1.5 py-0.5 rounded text-xs font-bold text-white bg-grad">{r.step}</span>
                      </div>
                      <p className="px-2 py-1.5 text-xs font-medium truncate" style={{ color: "var(--text-2)" }}>{r.label}</p>
                    </div>
                  ))}
                </div>
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* ── Delete Confirm ───────────────────────────── */}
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
                  <h3 className="font-semibold text-sm" style={{ color: "var(--text)" }}>Delete Project</h3>
                  <p className="text-xs mt-0.5" style={{ color: "var(--text-3)" }}>This action cannot be undone.</p>
                </div>
              </div>
              <div className="flex gap-2">
                <button onClick={() => setDeleteId(null)} className="flex-1 py-2 rounded-lg text-sm font-medium border" style={{ borderColor: "var(--card-border)", color: "var(--text-2)" }}>
                  Cancel
                </button>
                <button onClick={handleDelete} className="flex-1 py-2 rounded-lg text-sm font-semibold btn-danger transition-colors">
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
