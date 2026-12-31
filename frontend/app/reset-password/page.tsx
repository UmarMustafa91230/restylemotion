"use client";
import { useState, useEffect, Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import { motion } from "framer-motion";
import { Loader2, Eye, EyeOff, Zap, AlertTriangle, CheckCircle2 } from "lucide-react";
import { toast } from "sonner";

function ResetForm() {
  const router = useRouter();
  const params = useSearchParams();
  const token = params.get("token") ?? "";

  const [valid, setValid] = useState<boolean | null>(null); // null = checking
  const [tokenEmail, setTokenEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [loading, setLoading] = useState(false);
  const [done, setDone] = useState(false);

  useEffect(() => {
    if (!token) { setValid(false); return; }
    const resets = JSON.parse(localStorage.getItem("rsm_resets") ?? "{}");
    const entry = resets[token];
    if (!entry || Date.now() > entry.expires) { setValid(false); return; }
    setTokenEmail(entry.email);
    setValid(true);
  }, [token]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (password.length < 6) { toast.error("Password must be at least 6 characters."); return; }
    if (password !== confirm) { toast.error("Passwords do not match."); return; }
    setLoading(true);
    await new Promise((r) => setTimeout(r, 600));

    // Update password in localStorage
    const passwords: Record<string, string> = JSON.parse(localStorage.getItem("rsm_passwords") ?? "{}");
    passwords[tokenEmail] = password;
    localStorage.setItem("rsm_passwords", JSON.stringify(passwords));

    // Invalidate token
    const resets = JSON.parse(localStorage.getItem("rsm_resets") ?? "{}");
    delete resets[token];
    localStorage.setItem("rsm_resets", JSON.stringify(resets));

    setDone(true);
    setLoading(false);
    toast.success("Password reset successful!");
    setTimeout(() => router.push("/login"), 2000);
  };

  // Checking token
  if (valid === null) {
    return (
      <div className="flex items-center justify-center py-12">
        <div className="w-6 h-6 rounded-full border-2 animate-spin" style={{ borderColor: "var(--accent)", borderTopColor: "transparent" }} />
      </div>
    );
  }

  // Invalid / expired token
  if (!valid) {
    return (
      <div className="card p-7 text-center">
        <div className="inline-flex w-12 h-12 rounded-full items-center justify-center mb-4 tile-err">
          <AlertTriangle size={22} className="text-err" />
        </div>
        <h2 className="font-bold mb-2" style={{ color: "var(--text)" }}>Invalid or expired link</h2>
        <p className="text-sm mb-5" style={{ color: "var(--text-3)" }}>
          This reset link is invalid or has expired (15 min limit). Please request a new one.
        </p>
        <Link href="/forgot-password" className="btn-primary inline-flex items-center gap-2 px-5 py-2.5 rounded-lg font-semibold text-sm">
          Request new link
        </Link>
      </div>
    );
  }

  // Success state
  if (done) {
    return (
      <div className="card p-7 text-center">
        <div className="inline-flex w-12 h-12 rounded-full items-center justify-center mb-4 tile-ok">
          <CheckCircle2 size={22} className="text-ok" />
        </div>
        <h2 className="font-bold mb-2" style={{ color: "var(--text)" }}>Password reset!</h2>
        <p className="text-sm" style={{ color: "var(--text-3)" }}>Redirecting to login…</p>
      </div>
    );
  }

  return (
    <div className="card p-7">
      <p className="text-xs mb-4 px-3 py-2 rounded-lg" style={{ background: "var(--input-bg)", color: "var(--text-3)" }}>
        Resetting password for <strong style={{ color: "var(--text)" }}>{tokenEmail}</strong>
      </p>
      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label className="block text-sm font-medium mb-1.5" style={{ color: "var(--text-2)" }}>New Password</label>
          <div className="relative">
            <input
              type={showPw ? "text" : "password"} value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Min. 6 characters" className="input-base !pr-10"
            />
            <button type="button" onClick={() => setShowPw(!showPw)} className="absolute right-3 top-1/2 -translate-y-1/2" style={{ color: "var(--text-3)" }}>
              {showPw ? <EyeOff size={15} /> : <Eye size={15} />}
            </button>
          </div>
        </div>
        <div>
          <label className="block text-sm font-medium mb-1.5" style={{ color: "var(--text-2)" }}>Confirm Password</label>
          <input
            type="password" value={confirm} onChange={(e) => setConfirm(e.target.value)}
            placeholder="Repeat password" className="input-base"
          />
        </div>
        <button type="submit" disabled={loading} className="btn-primary w-full py-2.5 rounded-lg font-semibold flex items-center justify-center gap-2">
          {loading ? <><Loader2 size={16} className="animate-spin" /> Resetting…</> : "Reset Password"}
        </button>
      </form>
    </div>
  );
}

export default function ResetPasswordPage() {
  return (
    <div className="min-h-screen flex items-center justify-center px-4 pt-16">
      <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} className="w-full max-w-sm">
        <div className="text-center mb-8">
          <div className="inline-flex w-12 h-12 rounded-2xl items-center justify-center mb-3 bg-grad animate-float" style={{ boxShadow: "var(--glow)" }}>
            <Zap size={22} className="text-white" />
          </div>
          <h1 className="text-2xl font-bold" style={{ color: "var(--text)" }}>Reset password</h1>
          <p className="text-sm mt-1" style={{ color: "var(--text-3)" }}>Enter your new password below.</p>
        </div>
        <Suspense fallback={<div className="card p-7 text-center text-sm" style={{ color: "var(--text-3)" }}>Loading…</div>}>
          <ResetForm />
        </Suspense>
      </motion.div>
    </div>
  );
}
