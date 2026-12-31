"use client";
import { useEffect, useState, useCallback } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { motion, AnimatePresence } from "framer-motion";
import {
  Loader2, Trash2, Download, X, AlertCircle, Sparkles,
  Image as ImageIcon, Info, ChevronDown,
} from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { toast } from "sonner";

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
const PAGE_SIZE = 12;

interface ResultItem {
  id: string;
  created_at: string;
  category: string;
  garment_desc: string;
  background_label: string;
  status: string;
  is_demo: boolean;
  thumb_url?: string;
  ai_video_error?: string;
  tryon_url?: string;
  composed_url?: string;
  ai_video_url?: string;
  error_message?: string;
  motion_prompt?: string;
}

function categoryColor(cat: string) {
  if (cat === "upper") return { bg: "var(--accent-light)", color: "var(--accent)" };
  if (cat === "lower") return { bg: "var(--ok-bg)", color: "var(--ok)" };
  return { bg: "color-mix(in srgb, var(--accent-2) 16%, transparent)", color: "var(--accent-2)" };
}

function fmt(iso: string) {
  return new Date(iso).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
}

function authHeaders(userId: string): Record<string, string> {
  return { "x-user-id": userId };
}

function SkeletonCard() {
  return (
    <div className="card overflow-hidden">
      <div className="aspect-[3/4] skeleton" />
      <div className="p-3 space-y-2">
        <div className="h-3 rounded w-2/3 skeleton" />
        <div className="h-3 rounded w-1/2 skeleton" />
      </div>
    </div>
  );
}

function DetailModal({ item, userId, onClose, onDeleted }: {
  item: ResultItem; userId: string; onClose: () => void; onDeleted: (id: string) => void;
}) {
  const [full, setFull] = useState<ResultItem | null>(null);
  const [loadingFull, setLoadingFull] = useState(true);
  const [deleting, setDeleting] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);

  useEffect(() => {
    fetch(`${API}/api/results/${item.id}`, { headers: authHeaders(userId) })
      .then((r) => r.json())
      .then((d) => setFull(d))
      .catch(() => setFull(item))
      .finally(() => setLoadingFull(false));
  }, [item, userId]);

  const handleDelete = async () => {
    setDeleting(true);
    try {
      const res = await fetch(`${API}/api/results/${item.id}`, {
        method: "DELETE",
        headers: authHeaders(userId),
      });
      if (!res.ok) throw new Error();
      toast.success("Result deleted.");
      onDeleted(item.id);
      onClose();
    } catch {
      toast.error("Could not delete result.");
      setDeleting(false);
    }
  };

  const download = async (url: string, name: string) => {
    try {
      const res = await fetch(`${API}${url}`);
      const blob = await res.blob();
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = name;
      a.click();
    } catch { window.open(`${API}${url}`, "_blank"); }
  };

  const data = full ?? item;

  return (
    <motion.div
      initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
      className="fixed inset-0 z-50 flex items-start justify-center px-4 py-10 overflow-y-auto"
      data-backdrop=""
      onClick={onClose}
    >
      <motion.div
        initial={{ scale: 0.95, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} exit={{ scale: 0.95, opacity: 0 }}
        className="card w-full max-w-3xl p-6 space-y-5 relative my-auto"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 className="font-bold text-lg" style={{ color: "var(--text)" }}>
              {data.garment_desc || "Result"}
            </h2>
            <p className="text-xs mt-0.5" style={{ color: "var(--text-3)" }}>
              {fmt(data.created_at)} · {data.category} · {data.background_label}
              {data.is_demo && (
                <span className="ml-2 px-1.5 py-0.5 rounded text-[10px] font-semibold badge-warn">DEMO</span>
              )}
            </p>
          </div>
          <button onClick={onClose} style={{ color: "var(--text-3)" }}><X size={18} /></button>
        </div>

        {loadingFull ? (
          <div className="flex justify-center py-12">
            <Loader2 size={24} className="animate-spin" style={{ color: "var(--accent)" }} />
          </div>
        ) : (
          <>
            {/* Images */}
            {(data.tryon_url || data.composed_url) && (
              <div className="grid grid-cols-2 gap-4">
                {data.tryon_url && (
                  <div>
                    <p className="text-xs font-semibold mb-1.5" style={{ color: "var(--text-3)" }}>Try-on</p>
                    <div className="rounded-lg overflow-hidden aspect-[3/4]" style={{ background: "var(--input-bg)" }}>
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img src={`${API}${data.tryon_url}`} alt="Try-on" className="w-full h-full object-cover" />
                    </div>
                    <button onClick={() => download(data.tryon_url!, "tryon.jpg")}
                      className="mt-1.5 flex items-center gap-1 text-xs" style={{ color: "var(--accent)" }}>
                      <Download size={12} /> Download
                    </button>
                  </div>
                )}
                {data.composed_url && (
                  <div>
                    <p className="text-xs font-semibold mb-1.5" style={{ color: "var(--text-3)" }}>With background</p>
                    <div className="rounded-lg overflow-hidden aspect-[3/4]" style={{ background: "var(--input-bg)" }}>
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img src={`${API}${data.composed_url}`} alt="Composed" className="w-full h-full object-cover" />
                    </div>
                    <button onClick={() => download(data.composed_url!, "composed.jpg")}
                      className="mt-1.5 flex items-center gap-1 text-xs" style={{ color: "var(--accent)" }}>
                      <Download size={12} /> Download
                    </button>
                  </div>
                )}
              </div>
            )}

            {/* AI video error notice */}
            {data.ai_video_error && (
              <div className="flex items-start gap-2 rounded-lg p-3 text-xs"
                style={{ background: "var(--accent-light)", color: "var(--accent)" }}>
                <Info size={13} className="mt-0.5 shrink-0" />
                {data.ai_video_error}
              </div>
            )}

            {/* AI video */}
            {data.ai_video_url && (
              <div>
                <p className="text-xs font-semibold mb-1.5" style={{ color: "var(--text-3)" }}>✨ AI motion video</p>
                <video src={`${API}${data.ai_video_url}`} controls autoPlay loop muted playsInline
                  className="w-full rounded-lg" style={{ maxHeight: 400, background: "#000" }} />
                <button onClick={() => download(data.ai_video_url!, "ai_video.mp4")}
                  className="mt-1.5 flex items-center gap-1 text-xs" style={{ color: "var(--accent)" }}>
                  <Download size={12} /> Download
                </button>
              </div>
            )}

            {/* Error message */}
            {data.status === "error" && data.error_message && (
              <div className="flex items-start gap-2 rounded-lg p-3 text-sm"
                style={{ background: "var(--err-bg)", color: "var(--err)" }}>
                <AlertCircle size={15} className="mt-0.5 shrink-0" />
                {data.error_message}
              </div>
            )}
          </>
        )}

        {/* Delete */}
        <div className="pt-3 border-t flex justify-end" style={{ borderColor: "var(--card-border)" }}>
          {!confirmDelete ? (
            <button onClick={() => setConfirmDelete(true)}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-sm font-medium"
              style={{ color: "var(--err)", background: "var(--err-bg)" }}>
              <Trash2 size={14} /> Delete
            </button>
          ) : (
            <div className="flex items-center gap-2">
              <span className="text-sm" style={{ color: "var(--text-2)" }}>Delete this result?</span>
              <button onClick={() => setConfirmDelete(false)}
                className="px-3 py-1.5 rounded-lg text-sm border"
                style={{ borderColor: "var(--card-border)", color: "var(--text-2)" }}>
                Cancel
              </button>
              <button onClick={handleDelete} disabled={deleting}
                className="px-3 py-1.5 rounded-lg text-sm font-semibold btn-danger flex items-center gap-1.5">
                {deleting ? <Loader2 size={13} className="animate-spin" /> : <Trash2 size={13} />} Delete
              </button>
            </div>
          )}
        </div>
      </motion.div>
    </motion.div>
  );
}

export default function ResultPage() {
  const router = useRouter();
  const { user, loading: authLoading } = useAuth();
  const [items, setItems] = useState<ResultItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [fetching, setFetching] = useState(false);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<ResultItem | null>(null);

  useEffect(() => {
    if (!authLoading && !user) router.push("/login");
  }, [authLoading, user, router]);

  const fetchPage = useCallback(async (p: number, replace = false) => {
    if (!user) return;
    setFetching(true);
    setError("");
    try {
      const res = await fetch(
        `${API}/api/results?page=${p}&page_size=${PAGE_SIZE}`,
        { headers: authHeaders(user.id) }
      );
      if (!res.ok) throw new Error(`Server error ${res.status}`);
      const data = await res.json();
      setTotal(data.total);
      setItems((prev) => replace ? data.items : [...prev, ...data.items]);
      setPage(p);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Failed to load results.");
    } finally {
      setFetching(false);
    }
  }, [user]);

  useEffect(() => {
    if (user) fetchPage(1, true);
  }, [user, fetchPage]);

  const handleDeleted = (id: string) => {
    setItems((prev) => prev.filter((i) => i.id !== id));
    setTotal((t) => t - 1);
  };

  if (authLoading) return (
    <div className="min-h-screen flex items-center justify-center">
      <Loader2 size={24} className="animate-spin" style={{ color: "var(--accent)" }} />
    </div>
  );

  if (!user) return null;

  const hasMore = items.length < total;

  return (
    <div className="pt-20 min-h-screen px-4 pb-16">
      <div className="max-w-6xl mx-auto">

        <motion.div initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }}
          className="mb-8 flex flex-col sm:flex-row sm:items-end justify-between gap-4">
          <div>
            <h1 className="text-3xl font-extrabold mb-1" style={{ color: "var(--text)" }}>
              My <span className="text-gradient">Results</span>
            </h1>
            <p className="text-sm" style={{ color: "var(--text-3)" }}>
              {total > 0 ? `${total} saved generation${total !== 1 ? "s" : ""}` : "Your saved generations appear here"}
            </p>
          </div>
          <Link href="/studio" className="btn-primary self-start sm:self-auto px-4 py-2.5 rounded-xl font-semibold text-sm inline-flex items-center gap-2">
            <Sparkles size={15} /> New generation
          </Link>
        </motion.div>

        {/* Error state */}
        {error && (
          <div className="card p-5 flex items-center gap-3 mb-6" style={{ borderColor: "color-mix(in srgb, var(--err) 35%, var(--card-border))" }}>
            <span className="w-10 h-10 rounded-xl tile-err flex items-center justify-center shrink-0">
              <AlertCircle size={20} className="text-err" />
            </span>
            <div>
              <p className="font-semibold text-sm" style={{ color: "var(--text)" }}>Could not load results</p>
              <p className="text-xs mt-0.5" style={{ color: "var(--text-3)" }}>{error}</p>
            </div>
            <button onClick={() => fetchPage(1, true)}
              className="ml-auto btn-primary px-4 py-1.5 rounded-lg text-sm font-semibold">
              Retry
            </button>
          </div>
        )}

        {/* Skeletons */}
        {fetching && items.length === 0 && (
          <div className="grid sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-4">
            {Array.from({ length: 8 }).map((_, i) => <SkeletonCard key={i} />)}
          </div>
        )}

        {/* Empty state */}
        {!fetching && !error && items.length === 0 && (
          <motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }}
            className="card p-16 text-center">
            <div className="inline-flex w-16 h-16 rounded-2xl items-center justify-center mb-4 animate-float"
              style={{ background: "var(--accent-light)" }}>
              <Sparkles size={28} style={{ color: "var(--accent)" }} />
            </div>
            <h2 className="text-xl font-bold mb-2" style={{ color: "var(--text)" }}>No results yet</h2>
            <p className="text-sm mb-6" style={{ color: "var(--text-3)" }}>
              Run a generation in the Studio and it will appear here.
            </p>
            <Link href="/studio"
              className="btn-primary px-6 py-2.5 rounded-xl font-semibold text-sm inline-flex items-center gap-2">
              <Sparkles size={15} /> Go to Studio
            </Link>
          </motion.div>
        )}

        {/* Grid */}
        {items.length > 0 && (
          <div className="grid sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-4">
            <AnimatePresence>
              {items.map((item, i) => {
                const catStyle = categoryColor(item.category);
                return (
                  <motion.div
                    key={item.id}
                    initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0, scale: 0.95 }} transition={{ delay: i * 0.03 }}
                    className="card card-hover overflow-hidden cursor-pointer group"
                    onClick={() => setSelected(item)}
                  >
                    <div className="relative aspect-[3/4] overflow-hidden" style={{ background: "var(--input-bg)" }}>
                      {item.thumb_url ? (
                        // eslint-disable-next-line @next/next/no-img-element
                        <img src={`${API}${item.thumb_url}`} alt={item.garment_desc}
                          className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-500" />
                      ) : (
                        <div className="flex items-center justify-center h-full">
                          <ImageIcon size={32} style={{ color: "var(--text-3)" }} />
                        </div>
                      )}
                      {item.status === "error" && (
                        <span className="absolute top-2 right-2 px-2 py-0.5 rounded text-[10px] font-bold bg-red-500 text-white">
                          Error
                        </span>
                      )}
                      {item.is_demo && (
                        <span className="absolute top-2 left-2 px-2 py-0.5 rounded text-[10px] font-bold badge-warn">
                          DEMO
                        </span>
                      )}
                    </div>

                    <div className="p-3 space-y-1.5">
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold"
                          style={{ background: catStyle.bg, color: catStyle.color }}>
                          {item.category}
                        </span>
                        <span className="flex items-center gap-0.5 text-[10px]" style={{ color: "var(--text-3)" }}>
                          <Sparkles size={9} /> AI
                        </span>
                      </div>
                      <p className="text-xs font-medium truncate" style={{ color: "var(--text)" }}>
                        {item.garment_desc || "—"}
                      </p>
                      <p className="text-[10px]" style={{ color: "var(--text-3)" }}>{fmt(item.created_at)}</p>
                      {item.ai_video_error && (
                        <p className="text-[10px] flex items-center gap-1" style={{ color: "var(--accent)" }}>
                          <Info size={9} /> AI video unavailable
                        </p>
                      )}
                    </div>
                  </motion.div>
                );
              })}
            </AnimatePresence>
          </div>
        )}

        {/* Load more */}
        {hasMore && !fetching && (
          <div className="flex justify-center mt-8">
            <button onClick={() => fetchPage(page + 1)}
              className="btn-ghost flex items-center gap-2 px-6 py-2.5 rounded-xl font-semibold text-sm">
              <ChevronDown size={15} /> Load more
            </button>
          </div>
        )}

        {fetching && items.length > 0 && (
          <div className="flex justify-center mt-6">
            <Loader2 size={20} className="animate-spin" style={{ color: "var(--accent)" }} />
          </div>
        )}
      </div>

      <AnimatePresence>
        {selected && (
          <DetailModal
            item={selected}
            userId={user.id}
            onClose={() => setSelected(null)}
            onDeleted={handleDeleted}
          />
        )}
      </AnimatePresence>
    </div>
  );
}
