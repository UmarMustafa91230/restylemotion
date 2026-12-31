"use client";
import { useState, useRef } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { motion, AnimatePresence } from "framer-motion";
import { Loader2, Zap, Mail, ArrowLeft, Eye, EyeOff, RefreshCw, CheckCircle2 } from "lucide-react";
import { toast } from "sonner";
import { isValidEmail, normalizeEmail, INVALID_EMAIL } from "@/lib/email";

type Step = "email" | "otp" | "newpass" | "done";

export default function ForgotPasswordPage() {
  const router = useRouter();
  const [step, setStep] = useState<Step>("email");
  const [email, setEmail] = useState("");

  // OTP step
  const [otp, setOtp] = useState(["", "", "", "", "", ""]);
  const inputRefs = useRef<(HTMLInputElement | null)[]>([]);
  const [resendCooldown, setResendCooldown] = useState(0);

  // New password step
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [showPw, setShowPw] = useState(false);

  const [loading, setLoading] = useState(false);

  // ── Step 1: send OTP ──────────────────────────────────
  const handleSendOtp = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!email) { toast.error("Please enter your email."); return; }
    if (!isValidEmail(email)) { toast.error(INVALID_EMAIL); return; }
    setEmail(normalizeEmail(email));
    setLoading(true);
    try {
      const isAdmin = normalizeEmail(email) === "admin@restylemotion.com";
      if (!isAdmin) {
        const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
        const r = await fetch(`${API}/auth/users`);
        const users: { email: string }[] = await r.json();
        if (!users.find((u) => normalizeEmail(u.email) === normalizeEmail(email))) {
          throw new Error("No account found with this email address.");
        }
      }

      const res = await fetch("/api/auth/send-reset", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error);

      toast.success(`Reset code sent to ${email}`);
      setStep("otp");
      startCooldown();
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : "Failed to send code.");
    } finally {
      setLoading(false);
    }
  };

  // ── Step 2: verify OTP ────────────────────────────────
  const handleVerifyOtp = async (code?: string) => {
    const finalCode = code ?? otp.join("");
    if (finalCode.length < 6) { toast.error("Enter the full 6-digit code."); return; }
    setLoading(true);
    try {
      const res = await fetch("/api/auth/verify-otp", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, otp: finalCode }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error);
      setStep("newpass");
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : "Verification failed.");
      setOtp(["", "", "", "", "", ""]);
      inputRefs.current[0]?.focus();
    } finally {
      setLoading(false);
    }
  };

  // ── Step 3: set new password ──────────────────────────
  const handleResetPassword = async (e: React.FormEvent) => {
    e.preventDefault();
    if (password.length < 6) { toast.error("Password must be at least 6 characters."); return; }
    if (password !== confirm) { toast.error("Passwords do not match."); return; }
    setLoading(true);
    try {
      const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
      const res = await fetch(`${API}/auth/change-password`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, new_password: password }),
      });
      if (!res.ok) throw new Error("Failed to reset password.");
      setStep("done");
      toast.success("Password reset successfully!");
      setTimeout(() => router.push("/login"), 2000);
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : "Reset failed.");
    } finally {
      setLoading(false);
    }
  };

  // ── Resend ────────────────────────────────────────────
  const handleResend = async () => {
    if (resendCooldown > 0) return;
    setLoading(true);
    try {
      const res = await fetch("/api/auth/send-reset", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error);
      toast.success("New code sent!");
      setOtp(["", "", "", "", "", ""]);
      inputRefs.current[0]?.focus();
      startCooldown();
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : "Failed to resend.");
    } finally {
      setLoading(false);
    }
  };

  const startCooldown = () => {
    setResendCooldown(60);
    const t = setInterval(() => {
      setResendCooldown((c) => { if (c <= 1) { clearInterval(t); return 0; } return c - 1; });
    }, 1000);
  };

  const handleOtpChange = (i: number, val: string) => {
    if (!/^\d*$/.test(val)) return;
    const next = [...otp];
    next[i] = val.slice(-1);
    setOtp(next);
    if (val && i < 5) inputRefs.current[i + 1]?.focus();
    if (next.every((d) => d !== "")) setTimeout(() => handleVerifyOtp(next.join("")), 100);
  };

  const handleOtpKeyDown = (i: number, e: React.KeyboardEvent) => {
    if (e.key === "Backspace" && !otp[i] && i > 0) inputRefs.current[i - 1]?.focus();
  };

  const handleOtpPaste = (e: React.ClipboardEvent) => {
    const pasted = e.clipboardData.getData("text").replace(/\D/g, "").slice(0, 6);
    if (pasted.length === 6) {
      setOtp(pasted.split(""));
      inputRefs.current[5]?.focus();
      setTimeout(() => handleVerifyOtp(pasted), 100);
    }
  };

  const stepLabel = { email: "Forgot password?", otp: "Check your email", newpass: "Set new password", done: "Password reset!" };

  return (
    <div className="min-h-screen flex items-center justify-center px-4 pt-16">
      <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} className="w-full max-w-sm">

        {/* Logo */}
        <div className="text-center mb-8">
          <div className="inline-flex w-12 h-12 rounded-2xl items-center justify-center mb-3 bg-grad animate-float" style={{ boxShadow: "var(--glow)" }}>
            <Zap size={22} className="text-white" />
          </div>
          <h1 className="text-2xl font-bold" style={{ color: "var(--text)" }}>{stepLabel[step]}</h1>
          <p className="text-sm mt-1" style={{ color: "var(--text-3)" }}>
            {step === "email" && "Enter your email to receive a reset code."}
            {step === "otp" && `Enter the 6-digit code sent to ${email}`}
            {step === "newpass" && "Choose a strong new password."}
            {step === "done" && "Redirecting to login…"}
          </p>
        </div>

        {/* Progress dots */}
        <div className="flex justify-center gap-2 mb-6">
          {(["email", "otp", "newpass"] as Step[]).map((s, i) => (
            <div key={s} className="w-2 h-2 rounded-full transition-colors" style={{
              background: ["email", "otp", "newpass", "done"].indexOf(step) >= i ? "var(--accent)" : "var(--input-border)"
            }} />
          ))}
        </div>

        <AnimatePresence mode="wait">

          {/* ── Step 1: Email ── */}
          {step === "email" && (
            <motion.div key="email" initial={{ opacity: 0, x: -20 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: -20 }} className="card p-7">
              <form noValidate onSubmit={handleSendOtp} className="space-y-4">
                <div>
                  <label className="block text-sm font-medium mb-1.5" style={{ color: "var(--text-2)" }}>Email address</label>
                  <div className="relative">
                    <Mail size={15} className="absolute left-3 top-1/2 -translate-y-1/2" style={{ color: "var(--text-3)" }} />
                    <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" className="input-base !pl-9" autoComplete="email" />
                  </div>
                </div>
                <button type="submit" disabled={loading} className="btn-primary w-full py-2.5 rounded-lg font-semibold flex items-center justify-center gap-2">
                  {loading ? <><Loader2 size={16} className="animate-spin" /> Sending…</> : "Send Reset Code"}
                </button>
              </form>
              <div className="mt-5 pt-5 border-t text-center" style={{ borderColor: "var(--card-border)" }}>
                <Link href="/login" className="inline-flex items-center gap-1.5 text-sm font-medium" style={{ color: "var(--accent)" }}>
                  <ArrowLeft size={14} /> Back to login
                </Link>
              </div>
            </motion.div>
          )}

          {/* ── Step 2: OTP ── */}
          {step === "otp" && (
            <motion.div key="otp" initial={{ opacity: 0, x: 20 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: 20 }} className="card p-7">
              <div className="flex items-center gap-2 px-3 py-2 rounded-lg mb-6" style={{ background: "var(--input-bg)" }}>
                <Mail size={14} style={{ color: "var(--accent)" }} />
                <span className="text-sm truncate" style={{ color: "var(--text-2)" }}>{email}</span>
              </div>

              <div className="flex gap-2 justify-center mb-6" onPaste={handleOtpPaste}>
                {otp.map((digit, i) => (
                  <input
                    key={i}
                    ref={(el) => { inputRefs.current[i] = el; }}
                    type="text" inputMode="numeric" maxLength={1}
                    value={digit}
                    onChange={(e) => handleOtpChange(i, e.target.value)}
                    onKeyDown={(e) => handleOtpKeyDown(i, e)}
                    className="w-11 h-12 text-center text-xl font-bold rounded-lg border-2 outline-none transition-colors"
                    style={{ borderColor: digit ? "var(--accent)" : "var(--input-border)", background: "var(--input-bg)", color: "var(--text)" }}
                    autoFocus={i === 0}
                  />
                ))}
              </div>

              <button onClick={() => handleVerifyOtp()} disabled={loading || otp.join("").length < 6} className="btn-primary w-full py-2.5 rounded-lg font-semibold flex items-center justify-center gap-2 mb-4">
                {loading ? <><Loader2 size={16} className="animate-spin" /> Verifying…</> : "Verify Code"}
              </button>

              <div className="text-center text-sm" style={{ color: "var(--text-3)" }}>
                Didn&apos;t receive it?{" "}
                <button onClick={handleResend} disabled={resendCooldown > 0 || loading} className="font-semibold inline-flex items-center gap-1 disabled:opacity-50" style={{ color: "var(--accent)" }}>
                  <RefreshCw size={12} />
                  {resendCooldown > 0 ? `Resend in ${resendCooldown}s` : "Resend"}
                </button>
              </div>
            </motion.div>
          )}

          {/* ── Step 3: New Password ── */}
          {step === "newpass" && (
            <motion.div key="newpass" initial={{ opacity: 0, x: 20 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: 20 }} className="card p-7">
              <form onSubmit={handleResetPassword} className="space-y-4">
                <div>
                  <label className="block text-sm font-medium mb-1.5" style={{ color: "var(--text-2)" }}>New Password</label>
                  <div className="relative">
                    <input type={showPw ? "text" : "password"} value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Min. 6 characters" className="input-base !pr-10" />
                    <button type="button" onClick={() => setShowPw(!showPw)} className="absolute right-3 top-1/2 -translate-y-1/2" style={{ color: "var(--text-3)" }}>
                      {showPw ? <EyeOff size={15} /> : <Eye size={15} />}
                    </button>
                  </div>
                </div>
                <div>
                  <label className="block text-sm font-medium mb-1.5" style={{ color: "var(--text-2)" }}>Confirm Password</label>
                  <input type="password" value={confirm} onChange={(e) => setConfirm(e.target.value)} placeholder="Repeat password" className="input-base" />
                </div>
                <button type="submit" disabled={loading} className="btn-primary w-full py-2.5 rounded-lg font-semibold flex items-center justify-center gap-2">
                  {loading ? <><Loader2 size={16} className="animate-spin" /> Resetting…</> : "Reset Password"}
                </button>
              </form>
            </motion.div>
          )}

          {/* ── Step 4: Done ── */}
          {step === "done" && (
            <motion.div key="done" initial={{ opacity: 0, scale: 0.95 }} animate={{ opacity: 1, scale: 1 }} className="card p-10 text-center">
              <div className="inline-flex w-14 h-14 rounded-full items-center justify-center mb-4 tile-ok">
                <CheckCircle2 size={28} className="text-ok" />
              </div>
              <h2 className="font-bold mb-2" style={{ color: "var(--text)" }}>Password reset!</h2>
              <p className="text-sm" style={{ color: "var(--text-3)" }}>Redirecting to login…</p>
            </motion.div>
          )}

        </AnimatePresence>
      </motion.div>
    </div>
  );
}
