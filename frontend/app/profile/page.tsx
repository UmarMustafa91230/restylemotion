"use client";
import { useEffect, useRef, useState, Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { motion, AnimatePresence } from "framer-motion";
import {
  User, KeyRound, Settings, Loader2, Eye, EyeOff,
  Mail, RefreshCw, CheckCircle2, Pencil, Save, X,
} from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { toast } from "sonner";

type PwStep = "idle" | "otp-sent" | "otp-verified";

function ProfileContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { user, loading, updateProfile, logout, changePassword } = useAuth();

  const [tab, setTab] = useState<"profile" | "password" | "settings">(
    (searchParams.get("tab") as "profile" | "password" | "settings") ?? "profile"
  );

  // ── Edit profile ──────────────────────────────────────
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (user) { setName(user.name); setEmail(user.email); }
  }, [user]);

  const handleSaveProfile = async () => {
    if (!name.trim()) { toast.error("Name cannot be empty."); return; }
    setSaving(true);
    await new Promise((r) => setTimeout(r, 300));
    updateProfile(user!.id, { name: name.trim() });
    toast.success("Profile updated!");
    setEditing(false);
    setSaving(false);
  };

  // ── Change password (OTP flow) ────────────────────────
  const [pwStep, setPwStep] = useState<PwStep>("idle");
  const [otp, setOtp] = useState(["", "", "", "", "", ""]);
  const inputRefs = useRef<(HTMLInputElement | null)[]>([]);
  const [resendCooldown, setResendCooldown] = useState(0);
  const [newPw, setNewPw] = useState("");
  const [confirmPw, setConfirmPw] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [pwLoading, setPwLoading] = useState(false);

  const startCooldown = () => {
    setResendCooldown(60);
    const t = setInterval(() => {
      setResendCooldown((c) => { if (c <= 1) { clearInterval(t); return 0; } return c - 1; });
    }, 1000);
  };

  const handleSendOtp = async () => {
    if (!user) return;
    setPwLoading(true);
    try {
      const res = await fetch("/api/auth/send-reset", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: user.email }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error);
      toast.success(`Verification code sent to ${user.email}`);
      setPwStep("otp-sent");
      startCooldown();
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : "Failed to send code.");
    } finally {
      setPwLoading(false);
    }
  };

  const handleVerifyOtp = async (code?: string) => {
    const finalCode = code ?? otp.join("");
    if (finalCode.length < 6) { toast.error("Enter the full 6-digit code."); return; }
    setPwLoading(true);
    try {
      const res = await fetch("/api/auth/verify-otp", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: user!.email, otp: finalCode }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error);
      setPwStep("otp-verified");
      toast.success("Code verified! Set your new password.");
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : "Invalid code.");
      setOtp(["", "", "", "", "", ""]);
      inputRefs.current[0]?.focus();
    } finally {
      setPwLoading(false);
    }
  };

  const handleSetPassword = async (e: React.FormEvent) => {
    e.preventDefault();
    if (newPw.length < 6) { toast.error("Password must be at least 6 characters."); return; }
    if (newPw !== confirmPw) { toast.error("Passwords do not match."); return; }
    setPwLoading(true);
    try {
      await changePassword(user!.email, newPw);
      toast.success("Password changed! Please log in again.");
      logout();
      router.push("/login");
    } catch {
      toast.error("Failed to change password.");
    } finally {
      setPwLoading(false);
    }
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

  // ── Auth guard ────────────────────────────────────────
  if (loading) return (
    <div className="min-h-screen flex items-center justify-center">
      <Loader2 size={24} className="animate-spin" style={{ color: "var(--accent)" }} />
    </div>
  );

  if (!user) { router.push("/login"); return null; }

  const TABS = [
    { id: "profile",  label: "Profile",  icon: User },
    { id: "password", label: "Password", icon: KeyRound },
    { id: "settings", label: "Settings", icon: Settings },
  ] as const;

  return (
    <div className="min-h-screen pt-20 pb-12 px-4">
      <div className="max-w-2xl mx-auto">

        {/* Header */}
        <div className="card p-5 flex items-center gap-4 mb-6 animate-fade-up">
          <div
            className="w-16 h-16 rounded-2xl flex items-center justify-center text-2xl font-bold text-white flex-shrink-0 bg-grad"
            style={{ boxShadow: "var(--glow)" }}
          >
            {user.name[0].toUpperCase()}
          </div>
          <div>
            <h1 className="text-2xl font-bold" style={{ color: "var(--text)" }}>{user.name}</h1>
            <p className="text-sm mt-0.5" style={{ color: "var(--text-3)" }}>{user.email}</p>
            <span
              className="inline-block mt-1 px-2 py-0.5 rounded-full text-xs font-semibold"
              style={{ background: "var(--accent-light)", color: "var(--accent)" }}
            >
              {user.role}
            </span>
          </div>
        </div>

        {/* Tabs */}
        <div className="flex gap-1 mb-6 p-1 rounded-xl" style={{ background: "var(--input-bg)" }}>
          {TABS.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              onClick={() => setTab(id)}
              className="flex-1 flex items-center justify-center gap-2 py-2 rounded-lg text-sm font-medium transition-all"
              style={
                tab === id
                  ? { background: "var(--card)", color: "var(--accent)", boxShadow: "0 1px 4px rgba(0,0,0,0.08)" }
                  : { color: "var(--text-3)" }
              }
            >
              <Icon size={14} /> {label}
            </button>
          ))}
        </div>

        <AnimatePresence mode="wait">

          {/* ── Profile Tab ── */}
          {tab === "profile" && (
            <motion.div key="profile" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: 12 }} className="card p-6 space-y-5">
              <div className="flex items-center justify-between">
                <h2 className="font-semibold" style={{ color: "var(--text)" }}>Personal Information</h2>
                {!editing ? (
                  <button
                    onClick={() => setEditing(true)}
                    className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-sm font-medium transition-colors"
                    style={{ background: "var(--accent-light)", color: "var(--accent)" }}
                  >
                    <Pencil size={13} /> Edit
                  </button>
                ) : (
                  <div className="flex gap-2">
                    <button
                      onClick={() => { setEditing(false); setName(user.name); }}
                      className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-sm border transition-colors"
                      style={{ borderColor: "var(--card-border)", color: "var(--text-3)" }}
                    >
                      <X size={13} /> Cancel
                    </button>
                    <button
                      onClick={handleSaveProfile}
                      disabled={saving}
                      className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-sm font-medium text-white transition-colors bg-grad"
                    >
                      {saving ? <Loader2 size={13} className="animate-spin" /> : <Save size={13} />} Save
                    </button>
                  </div>
                )}
              </div>

              <div className="space-y-4">
                <div>
                  <label className="block text-xs font-medium mb-1.5 uppercase tracking-wider" style={{ color: "var(--text-3)" }}>Full Name</label>
                  {editing ? (
                    <input
                      type="text" value={name} onChange={(e) => setName(e.target.value)}
                      className="input-base" autoFocus
                    />
                  ) : (
                    <p className="text-sm font-medium py-2.5 px-3 rounded-lg" style={{ background: "var(--input-bg)", color: "var(--text)" }}>{user.name}</p>
                  )}
                </div>

                <div>
                  <label className="block text-xs font-medium mb-1.5 uppercase tracking-wider" style={{ color: "var(--text-3)" }}>Email Address</label>
                  <p className="text-sm py-2.5 px-3 rounded-lg flex items-center gap-2" style={{ background: "var(--input-bg)", color: "var(--text-2)" }}>
                    <Mail size={13} style={{ color: "var(--text-3)" }} /> {user.email}
                    <span className="ml-auto text-xs" style={{ color: "var(--text-3)" }}>Cannot change</span>
                  </p>
                </div>

                <div>
                  <label className="block text-xs font-medium mb-1.5 uppercase tracking-wider" style={{ color: "var(--text-3)" }}>Member Since</label>
                  <p className="text-sm py-2.5 px-3 rounded-lg" style={{ background: "var(--input-bg)", color: "var(--text-2)" }}>
                    {new Date(user.createdAt).toLocaleDateString("en-US", { year: "numeric", month: "long", day: "numeric" })}
                  </p>
                </div>

                <div>
                  <label className="block text-xs font-medium mb-1.5 uppercase tracking-wider" style={{ color: "var(--text-3)" }}>Account Role</label>
                  <p className="text-sm py-2.5 px-3 rounded-lg capitalize" style={{ background: "var(--input-bg)", color: "var(--text-2)" }}>{user.role}</p>
                </div>
              </div>
            </motion.div>
          )}

          {/* ── Password Tab ── */}
          {tab === "password" && (
            <motion.div key="password" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: 12 }} className="card p-6">
              <h2 className="font-semibold mb-5" style={{ color: "var(--text)" }}>Change Password</h2>

              {/* Step: idle — request OTP */}
              {pwStep === "idle" && (
                <div className="space-y-4">
                  <p className="text-sm" style={{ color: "var(--text-3)" }}>
                    We&apos;ll send a 6-digit verification code to <span className="font-medium" style={{ color: "var(--text-2)" }}>{user.email}</span> to confirm it&apos;s you.
                  </p>
                  <button
                    onClick={handleSendOtp}
                    disabled={pwLoading}
                    className="btn-primary w-full py-2.5 rounded-lg font-semibold flex items-center justify-center gap-2"
                  >
                    {pwLoading ? <><Loader2 size={16} className="animate-spin" /> Sending…</> : <><Mail size={15} /> Send Verification Code</>}
                  </button>
                </div>
              )}

              {/* Step: otp-sent — enter OTP */}
              {pwStep === "otp-sent" && (
                <div className="space-y-5">
                  <div className="flex items-center gap-2 px-3 py-2 rounded-lg" style={{ background: "var(--input-bg)" }}>
                    <Mail size={14} style={{ color: "var(--accent)" }} />
                    <span className="text-sm" style={{ color: "var(--text-2)" }}>{user.email}</span>
                  </div>

                  <div className="flex gap-2 justify-center" onPaste={handleOtpPaste}>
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

                  <button
                    onClick={() => handleVerifyOtp()}
                    disabled={pwLoading || otp.join("").length < 6}
                    className="btn-primary w-full py-2.5 rounded-lg font-semibold flex items-center justify-center gap-2"
                  >
                    {pwLoading ? <><Loader2 size={16} className="animate-spin" /> Verifying…</> : "Verify Code"}
                  </button>

                  <div className="text-center text-sm" style={{ color: "var(--text-3)" }}>
                    Didn&apos;t receive it?{" "}
                    <button
                      onClick={handleSendOtp}
                      disabled={resendCooldown > 0 || pwLoading}
                      className="font-semibold inline-flex items-center gap-1 disabled:opacity-50"
                      style={{ color: "var(--accent)" }}
                    >
                      <RefreshCw size={12} />
                      {resendCooldown > 0 ? `Resend in ${resendCooldown}s` : "Resend"}
                    </button>
                  </div>
                </div>
              )}

              {/* Step: otp-verified — set new password */}
              {pwStep === "otp-verified" && (
                <div className="space-y-4">
                  <div className="flex items-center gap-2 px-3 py-2 rounded-lg mb-2" style={{ background: "var(--ok-bg)" }}>
                    <CheckCircle2 size={14} className="text-ok" />
                    <span className="text-sm text-ok font-medium">Identity verified</span>
                  </div>
                  <form onSubmit={handleSetPassword} className="space-y-4">
                    <div>
                      <label className="block text-sm font-medium mb-1.5" style={{ color: "var(--text-2)" }}>New Password</label>
                      <div className="relative">
                        <input
                          type={showPw ? "text" : "password"} value={newPw}
                          onChange={(e) => setNewPw(e.target.value)}
                          placeholder="Min. 6 characters" className="input-base !pr-10" autoFocus
                        />
                        <button type="button" onClick={() => setShowPw(!showPw)} className="absolute right-3 top-1/2 -translate-y-1/2" style={{ color: "var(--text-3)" }}>
                          {showPw ? <EyeOff size={15} /> : <Eye size={15} />}
                        </button>
                      </div>
                    </div>
                    <div>
                      <label className="block text-sm font-medium mb-1.5" style={{ color: "var(--text-2)" }}>Confirm New Password</label>
                      <input type="password" value={confirmPw} onChange={(e) => setConfirmPw(e.target.value)} placeholder="Repeat password" className="input-base" />
                    </div>
                    <button type="submit" disabled={pwLoading} className="btn-primary w-full py-2.5 rounded-lg font-semibold flex items-center justify-center gap-2">
                      {pwLoading ? <><Loader2 size={16} className="animate-spin" /> Saving…</> : "Set New Password"}
                    </button>
                  </form>
                </div>
              )}
            </motion.div>
          )}

          {/* ── Settings Tab ── */}
          {tab === "settings" && (
            <motion.div key="settings" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: 12 }} className="card p-6 space-y-4">
              <h2 className="font-semibold" style={{ color: "var(--text)" }}>Account Settings</h2>
              <div className="rounded-xl p-4 border" style={{ borderColor: "#fca5a5", background: "#fff1f2" }}>
                <p className="text-sm font-semibold text-err mb-1">Danger Zone</p>
                <p className="text-xs text-err mb-3">Logging out will end your current session.</p>
                <button
                  onClick={() => { logout(); router.push("/"); }}
                  className="px-4 py-2 rounded-lg text-sm font-semibold btn-danger transition-colors"
                >
                  Logout
                </button>
              </div>
            </motion.div>
          )}

        </AnimatePresence>
      </div>
    </div>
  );
}

export default function ProfilePage() {
  return (
    <Suspense>
      <ProfileContent />
    </Suspense>
  );
}
