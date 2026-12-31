"use client";
import { useState } from "react";
import { motion } from "framer-motion";
import { toast } from "sonner";
import { Save, RefreshCw, Loader2 } from "lucide-react";

export default function AdminSettingsPage() {
  const [colabUrl, setColabUrl] = useState(
    typeof window !== "undefined" ? localStorage.getItem("rsm_colab_url") ?? "" : ""
  );
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);

  const saveColabUrl = async () => {
    if (!colabUrl.startsWith("https://")) { toast.error("URL must start with https://"); return; }
    setSaving(true);
    try {
      // Update FastAPI at runtime
      const res = await fetch(`http://localhost:8000/update-colab-url?url=${encodeURIComponent(colabUrl)}`, {
        method: "POST",
      });
      if (res.ok) {
        localStorage.setItem("rsm_colab_url", colabUrl);
        toast.success("Colab URL updated in FastAPI — no restart needed.");
      } else {
        toast.warning("FastAPI not reachable. URL saved locally only.");
        localStorage.setItem("rsm_colab_url", colabUrl);
      }
    } catch {
      toast.warning("FastAPI not reachable. URL saved locally only.");
      localStorage.setItem("rsm_colab_url", colabUrl);
    } finally {
      setSaving(false);
    }
  };

  const testColab = async () => {
    setTesting(true);
    try {
      const res = await fetch("http://localhost:8000/health");
      const data = await res.json();
      if (data.colab?.status === "running") {
        toast.success("Colab is reachable and running!");
      } else {
        toast.error(`Colab response: ${JSON.stringify(data.colab)}`);
      }
    } catch {
      toast.error("FastAPI not reachable. Make sure uvicorn is running on port 8000.");
    } finally {
      setTesting(false);
    }
  };

  return (
    <div className="space-y-5 max-w-2xl">
      <div>
        <h2 className="text-xl font-bold mb-1" style={{ color: "var(--text)" }}>Settings</h2>
        <p className="text-sm" style={{ color: "var(--text-3)" }}>System configuration for ReStyleMotion</p>
      </div>

      {/* Colab URL */}
      <motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} className="card p-6 space-y-4">
        <div>
          <h3 className="text-sm font-semibold mb-0.5" style={{ color: "var(--text)" }}>Google Colab ngrok URL</h3>
          <p className="text-xs" style={{ color: "var(--text-3)" }}>
            Update this every time your Colab restarts and gets a new ngrok URL.
          </p>
        </div>
        <div className="flex gap-2">
          <input
            type="url" value={colabUrl} onChange={(e) => setColabUrl(e.target.value)}
            placeholder="https://xxxx.ngrok-free.app"
            className="input-base flex-1"
          />
          <button
            onClick={saveColabUrl} disabled={saving}
            className="btn-primary px-4 py-2 rounded-lg text-sm font-semibold flex items-center gap-1.5 flex-shrink-0"
          >
            {saving ? <Loader2 size={14} className="animate-spin" /> : <Save size={14} />}
            Save
          </button>
        </div>
        <button
          onClick={testColab} disabled={testing}
          className="flex items-center gap-1.5 text-sm font-medium transition-colors"
          style={{ color: "var(--accent)" }}
        >
          {testing ? <Loader2 size={14} className="animate-spin" /> : <RefreshCw size={14} />}
          Test connection
        </button>
      </motion.div>

      {/* API Info */}
      <motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.1 }} className="card p-6">
        <h3 className="text-sm font-semibold mb-4" style={{ color: "var(--text)" }}>API Endpoints</h3>
        <div className="space-y-2">
          {[
            { method: "GET",  path: "http://localhost:8000/",             desc: "FastAPI health" },
            { method: "GET",  path: "http://localhost:8000/health",       desc: "Check Colab reachability" },
            { method: "POST", path: "http://localhost:8000/process-image",desc: "Send images to Colab" },
            { method: "POST", path: "http://localhost:8000/update-colab-url", desc: "Update ngrok URL at runtime" },
            { method: "GET",  path: "http://localhost:8000/docs",         desc: "Swagger UI" },
          ].map((e) => (
            <div key={e.path} className="flex items-start gap-3 py-2 border-b last:border-0 text-xs" style={{ borderColor: "var(--card-border)" }}>
              <span className={`px-1.5 py-0.5 rounded font-mono font-bold flex-shrink-0 ${e.method === "GET" ? "badge-ok" : "badge-info"}`}>
                {e.method}
              </span>
              <span className="font-mono flex-1 break-all" style={{ color: "var(--text-2)" }}>{e.path}</span>
              <span style={{ color: "var(--text-3)" }}>{e.desc}</span>
            </div>
          ))}
        </div>
      </motion.div>
    </div>
  );
}
