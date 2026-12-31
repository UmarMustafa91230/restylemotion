"use client";
import { useState, useRef } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { motion, AnimatePresence } from "framer-motion";
import { Loader2, Eye, EyeOff, Zap, Mail, ArrowLeft, RefreshCw } from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { toast } from "sonner";
import { isValidEmail, normalizeEmail, INVALID_EMAIL } from "@/lib/email";

type Step = "form" | "otp";

export default function SignupPage() {
  const router = useRouter();
  const { registerOnly } = useAuth();

  // Step 1 — form
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPw, setShowPw] = useState(false);

  // Step 2 — OTP
  const [step, setStep] = useState<Step>("form");
  const [otp, setOtp] = useState(["", "", "", "", "", ""]);
  const inputRefs = useRef<(HTMLInputElement | null)[]>([]);

  const [loading, setLoading] = useState(false);
  const [resendCooldown, setResendCooldown] = useState(0);

  // ── Step 1: send OTP ──────────────────────────────────
  const handleSendOtp = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name || !email || !password) { toast.error("Please fill in all fields."); return; }
    if (!isValidEmail(email)) { toast.error(INVALID_EMAIL); return; }
    setEmail(normalizeEmail(email));
    if (password.length < 6) { toast.error("Password must be at least 6 characters."); return; }

    setLoading(true);
    try {
      const res = await fetch("/api/auth/send-otp", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, purpose: "signup", name, password }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error);

      toast.success(`Verification code sent to ${email}`);
      setStep("otp");
      startCooldown();
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : "Failed to send code.");
    } finally {
      setLoading(false);
    }
  };

  // ── Step 2: verify OTP ────────────────────────────────
  const handleVerifyOtp = async () => {
    const code = otp.join("");
    if (code.length < 6) { toast.error("Enter the full 6-digit code."); return; }

    setLoading(true);
    try {
      const res = await fetch("/api/auth/verify-otp", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, otp: code }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error);
      // Registration already done server-side in verify-otp route
      toast.success("Account created! Please log in.");
      router.push("/login");
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : "Verification failed.");
      setOtp(["", "", "", "", "", ""]);
      inputRefs.current[0]?.focus();
    } finally {
      setLoading(false);
    }
  };

  // ── Resend OTP ────────────────────────────────────────
  const handleResend = async () => {
    if (resendCooldown > 0) return;
    setLoading(true);
    try {
      const res = await fetch("/api/auth/send-otp", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, purpose: "signup", name, password }),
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

  // ── OTP input handlers ────────────────────────────────
  const handleOtpChange = (i: number, val: string) => {
    if (!/^\d*$/.test(val)) return;
    const next = [...otp];
    next[i] = val.slice(-1);
    setOtp(next);
    if (val && i < 5) inputRefs.current[i + 1]?.focus();
    if (next.every((d) => d !== "") && next.join("").length === 6) {
      // Auto-submit when all 6 digits entered
      setTimeout(() => handleVerifyOtpWithCode(next.join("")), 100);
    }
  };

  const handleOtpKeyDown = (i: number, e: React.KeyboardEvent) => {
    if (e.key === "Backspace" && !otp[i] && i > 0) inputRefs.current[i - 1]?.focus();
  };

  const handleOtpPaste = (e: React.ClipboardEvent) => {
    const pasted = e.clipboardData.getData("text").replace(/\D/g, "").slice(0, 6);
    if (pasted.length === 6) {
      setOtp(pasted.split(""));
      inputRefs.current[5]?.focus();
      setTimeout(() => handleVerifyOtpWithCode(pasted), 100);
    }
  };

  const handleVerifyOtpWithCode = async (code: string) => {
    setLoading(true);
    try {
      const res = await fetch("/api/auth/verify-otp", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, otp: code }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error);
      toast.success("Account created! Please log in.");
      router.push("/login");
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : "Verification failed.");
      setOtp(["", "", "", "", "", ""]);
      inputRefs.current[0]?.focus();
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center px-4 pt-16">
      <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} className="w-full max-w-sm">

        {/* Logo */}
        <div className="text-center mb-8">
          <div className="inline-flex w-12 h-12 rounded-2xl items-center justify-center mb-3 bg-grad animate-float" style={{ boxShadow: "var(--glow)" }}>
            <Zap size={22} className="text-white" />
          </div>
          <h1 className="text-2xl font-bold" style={{ color: "var(--text)" }}>
            {step === "form" ? "Create account" : "Verify your email"}
          </h1>
          <p className="text-sm mt-1" style={{ color: "var(--text-3)" }}>
            {step === "form" ? "Join ReStyleMotion today" : `Enter the 6-digit code sent to ${email}`}
          </p>
        </div>

        <AnimatePresence mode="wait">

          {/* ── Step 1: Registration Form ── */}
          {step === "form" && (
            <motion.div key="form" initial={{ opacity: 0, x: -20 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: -20 }} className="card p-7">
              <form noValidate onSubmit={handleSendOtp} className="space-y-4">
                <div>
                  <label className="block text-sm font-medium mb-1.5" style={{ color: "var(--text-2)" }}>Full Name</label>
                  <input type="text" value={name} onChange={(e) => setName(e.target.value)} placeholder="John Doe" className="input-base" autoComplete="name" />
                </div>
                <div>
                  <label className="block text-sm font-medium mb-1.5" style={{ color: "var(--text-2)" }}>Email</label>
                  <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" className="input-base" autoComplete="email" />
                </div>
                <div>
                  <label className="block text-sm font-medium mb-1.5" style={{ color: "var(--text-2)" }}>Password</label>
                  <div className="relative">
                    <input
                      type={showPw ? "text" : "password"} value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="Min. 6 characters" className="input-base !pr-10" autoComplete="new-password"
                    />
                    <button type="button" onClick={() => setShowPw(!showPw)} className="absolute right-3 top-1/2 -translate-y-1/2" style={{ color: "var(--text-3)" }}>
                      {showPw ? <EyeOff size={15} /> : <Eye size={15} />}
                    </button>
                  </div>
                </div>
                <button type="submit" disabled={loading} className="btn-primary w-full py-2.5 rounded-lg font-semibold flex items-center justify-center gap-2 mt-2">
                  {loading
                    ? <><Loader2 size={16} className="animate-spin" /> Sending code…</>
                    : <><Mail size={16} /> Send Verification Code</>}
                </button>
              </form>
              <div className="mt-5 pt-5 border-t text-center text-sm" style={{ borderColor: "var(--card-border)", color: "var(--text-3)" }}>
                Already have an account?{" "}
                <Link href="/login" className="font-semibold" style={{ color: "var(--accent)" }}>Sign in</Link>
              </div>
            </motion.div>
          )}

          {/* ── Step 2: OTP Verification ── */}
          {step === "otp" && (
            <motion.div key="otp" initial={{ opacity: 0, x: 20 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: 20 }} className="card p-7">
              {/* Email badge */}
              <div className="flex items-center gap-2 px-3 py-2 rounded-lg mb-6" style={{ background: "var(--input-bg)" }}>
                <Mail size={14} style={{ color: "var(--accent)" }} />
                <span className="text-sm truncate" style={{ color: "var(--text-2)" }}>{email}</span>
                <button onClick={() => setStep("form")} className="ml-auto text-xs flex-shrink-0" style={{ color: "var(--accent)" }}>
                  Change
                </button>
              </div>

              {/* 6-digit OTP inputs */}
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
                    style={{
                      borderColor: digit ? "var(--accent)" : "var(--input-border)",
                      background: "var(--input-bg)",
                      color: "var(--text)",
                    }}
                    autoFocus={i === 0}
                  />
                ))}
              </div>

              <button
                onClick={handleVerifyOtp}
                disabled={loading || otp.join("").length < 6}
                className="btn-primary w-full py-2.5 rounded-lg font-semibold flex items-center justify-center gap-2 mb-4"
              >
                {loading ? <><Loader2 size={16} className="animate-spin" /> Verifying…</> : "Verify & Create Account"}
              </button>

              {/* Resend */}
              <div className="text-center text-sm" style={{ color: "var(--text-3)" }}>
                Didn&apos;t receive it?{" "}
                <button
                  onClick={handleResend}
                  disabled={resendCooldown > 0 || loading}
                  className="font-semibold inline-flex items-center gap-1 disabled:opacity-50"
                  style={{ color: "var(--accent)" }}
                >
                  <RefreshCw size={12} />
                  {resendCooldown > 0 ? `Resend in ${resendCooldown}s` : "Resend code"}
                </button>
              </div>

              <button onClick={() => setStep("form")} className="mt-4 w-full flex items-center justify-center gap-1.5 text-sm" style={{ color: "var(--text-3)" }}>
                <ArrowLeft size={13} /> Back to form
              </button>
            </motion.div>
          )}

        </AnimatePresence>
      </motion.div>
    </div>
  );
}
