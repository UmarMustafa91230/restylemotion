"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { motion } from "framer-motion";
import { Loader2, Eye, EyeOff, Zap } from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { toast } from "sonner";
import { isValidEmail, normalizeEmail, INVALID_EMAIL } from "@/lib/email";

export default function LoginPage() {
  const router = useRouter();
  const { login } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!email || !password) { toast.error("Please fill in all fields."); return; }
    if (!isValidEmail(email)) { toast.error(INVALID_EMAIL); return; }
    setLoading(true);
    try {
      await login(normalizeEmail(email), password);
      toast.success("Welcome back!");
      // Admin → admin dashboard, user → studio
      const session = localStorage.getItem("rsm_session");
      const parsed = session ? JSON.parse(session) : null;
      router.push(parsed?.role === "admin" ? "/admin" : "/studio");
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : "Login failed.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center px-4 pt-16">
      <motion.div
        initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }}
        className="w-full max-w-sm"
      >
        {/* Logo */}
        <div className="text-center mb-8">
          <div className="inline-flex w-12 h-12 rounded-2xl items-center justify-center mb-3 bg-grad animate-float" style={{ boxShadow: "var(--glow)" }}>
            <Zap size={22} className="text-white" />
          </div>
          <h1 className="text-2xl font-bold" style={{ color: "var(--text)" }}>Welcome back</h1>
          <p className="text-sm mt-1" style={{ color: "var(--text-3)" }}>Sign in to your ReStyleMotion account</p>
        </div>

        <div className="card p-7">
          <form noValidate onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="block text-sm font-medium mb-1.5" style={{ color: "var(--text-2)" }}>Email</label>
              <input
                type="email" value={email} onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com" className="input-base" autoComplete="email"
              />
            </div>
            <div>
              <div className="flex items-center justify-between mb-1.5">
                <label className="text-sm font-medium" style={{ color: "var(--text-2)" }}>Password</label>
                <Link href="/forgot-password" className="text-xs" style={{ color: "var(--accent)" }}>Forgot password?</Link>
              </div>
              <div className="relative">
                <input
                  type={showPw ? "text" : "password"} value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••" className="input-base !pr-10" autoComplete="current-password"
                />
                <button type="button" onClick={() => setShowPw(!showPw)}
                  className="absolute right-3 top-1/2 -translate-y-1/2" style={{ color: "var(--text-3)" }}>
                  {showPw ? <EyeOff size={15} /> : <Eye size={15} />}
                </button>
              </div>
            </div>
            <button type="submit" disabled={loading} className="btn-primary w-full py-2.5 rounded-lg font-semibold flex items-center justify-center gap-2 mt-2">
              {loading ? <><Loader2 size={16} className="animate-spin" /> Signing in…</> : "Sign In"}
            </button>
          </form>

          <div className="mt-5 pt-5 border-t text-center text-sm" style={{ borderColor: "var(--card-border)", color: "var(--text-3)" }}>
            Don&apos;t have an account?{" "}
            <Link href="/signup" className="font-semibold" style={{ color: "var(--accent)" }}>Sign up</Link>
          </div>
        </div>

        {/* Demo credentials hint */}
        <div className="mt-4 card p-4 text-xs" style={{ color: "var(--text-3)" }}>
          <p className="font-semibold mb-1" style={{ color: "var(--text-2)" }}>Demo admin credentials</p>
          <p>Email: <span className="font-mono" style={{ color: "var(--text)" }}>admin@restylemotion.com</span></p>
          <p>Password: <span className="font-mono" style={{ color: "var(--text)" }}>admin123</span></p>
        </div>
      </motion.div>
    </div>
  );
}
