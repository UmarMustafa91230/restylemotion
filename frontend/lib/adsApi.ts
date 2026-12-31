// Client for the five-scene advertisement API (restylemotion-api/routes/ads.py).
export const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

// Status of the remote lip-sync GPU, from GET /api/ads/lipsync/health (never contains the address or key).
export interface LipSyncHealth {
  enabled: boolean;
  fallback?: boolean;
  ok: boolean;
  reachable: boolean;
  cuda_available: boolean | null;
  gpu_name: string | null;
  busy: boolean | null;
  error: string | null;
}

export async function lipSyncHealth(): Promise<LipSyncHealth | null> {
  try {
    const res = await fetch(`${API}/api/ads/lipsync/health`);
    return res.ok ? await res.json() : null;
  } catch {
    return null;
  }
}

export type ClipStatus = "pending" | "processing" | "completed" | "failed" | "regeneration_requested";
export type StageStatus = "pending" | "processing" | "completed" | "failed" | "skipped";
export type JobStatus = "queued" | "processing" | "completed" | "needs_attention" | "failed";

export interface AdClip {
  number: number;
  purpose: string;
  status: ClipStatus;
  attempt: number;
  provider: string | null;
  source: "ai" | "fallback" | "demo" | null;
  source_label: string | null;
  is_ai: boolean;
  error: { message: string; kind?: string } | null;
  detail: string;
  input_frame: string | null;
  validation: { ok: boolean; warnings: string[]; errors: string[]; metrics: Record<string, number> } | null;
  video_url: string | null;
  reference_url?: string | null;   // this clip's own start frame (different background per clip)
  history: { attempt: number; source: string; provider: string | null; video_url: string | null }[];
  prompt?: string;
  action?: string;
  negative_prompt?: string;
  word_count?: number;
}

export interface AdStage { status: StageStatus; detail: string; error: string | null }

export interface AdJob {
  id: string;
  status: JobStatus;
  created_at: string;
  completed_at: string | null;
  running: boolean;
  progress: { percent: number; clips_completed: number; clips_total: number; current_stage: string | null };
  stages: Record<"analysis" | "scenes" | "reference" | "assembly" | "voiceover", AdStage> & { lip_sync?: AdStage };
  clips: AdClip[];
  notices: string[];
  error: { message: string; stage?: string; detail?: string } | null;
  input: {
    prompt: string; subject: string; aspect: string; quality: string; continuity: string;
    background: { mode: string; label: string; preset_id: string | null; auto_selected: boolean };
    voice: { script: string; lang: string }; music: boolean;
  };
  reference_frame_url: string | null;
  tryon_url: string | null;
  final: { video_url: string | null; duration: number | null; voiceover: boolean; music: boolean;
           fallback_clips?: number; stale: boolean };
  enhancement?: {
    analysis: { primary: string; supporting: string | null; follow_up: string | null; location: string | null;
                confidence: string };
    shared_instructions: string;
    negative_prompt: string;
    issues: { clip: number; code: string; severity: string; message: string; fixed: boolean }[];
  };
}

export interface PlanScene { number: number; purpose: string; action: string; prompt: string; word_count: number;
                             plan: { primary: string; supporting: string | null } }
export interface PlanResult {
  analysis: { primary: string; supporting: string | null; follow_up: string | null; location: string | null;
              subject: string; confidence: string; notices: string[] };
  background: { mode: string; label: string; preset_id: string | null; ambient: string[]; auto_selected: boolean };
  scenes: PlanScene[];
  issues: { clip: number; code: string; severity: string; message: string; fixed: boolean }[];
  notices: string[];
  shared_instructions: string;
  negative_prompt: string;
}

export interface HistoryItem {
  id: string; created_at: string; status: JobStatus; prompt: string; background: string;
  clips_completed: number; fallback_clips: number; thumb_url: string | null; final_url: string | null;
}

export const ACTIVE: JobStatus[] = ["queued", "processing"];

export const mediaUrl = (u: string | null | undefined) => (u ? `${API}${u}` : "");

async function call<T>(path: string, userId: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(`${API}${path}`, { ...init, headers: { ...(init.headers ?? {}), "x-user-id": userId } });
  let data: unknown = null;
  try { data = await res.json(); } catch { /* empty body */ }
  if (!res.ok) {
    const detail = (data as { detail?: unknown })?.detail;
    throw new Error(typeof detail === "string" ? detail : `Request failed (${res.status}).`);
  }
  return data as T;
}

export const adsApi = {
  plan: (userId: string, form: FormData) => call<PlanResult>("/api/ads/plan", userId, { method: "POST", body: form }),
  generate: (userId: string, form: FormData) =>
    call<{ job_id: string; duplicate: boolean }>("/api/ads/generate", userId, { method: "POST", body: form }),
  detail: (userId: string, id: string) => call<AdJob>(`/api/ads/${id}`, userId),
  history: (userId: string) => call<{ items: HistoryItem[] }>("/api/ads/history", userId),
  regenerate: (userId: string, id: string, n: number) =>
    call<AdJob>(`/api/ads/${id}/clips/${n}/regenerate`, userId, { method: "POST" }),
  resume: (userId: string, id: string) => call<AdJob>(`/api/ads/${id}/resume`, userId, { method: "POST" }),
  assemble: (userId: string, id: string) => call<AdJob>(`/api/ads/${id}/assemble`, userId, { method: "POST" }),
  async download(userId: string, id: string) {
    const res = await fetch(`${API}/api/ads/${id}/download`, { headers: { "x-user-id": userId } });
    if (!res.ok) throw new Error("The advertisement is not ready to download.");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(await res.blob());
    a.download = `restylemotion_ad_${id}.mp4`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 10_000);
  },
};
