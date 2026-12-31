"use client";
import { useEffect, useState } from "react";
import { motion } from "framer-motion";
import { Users, ImageIcon, Activity, TrendingUp, UserCheck, RefreshCw, Loader2 } from "lucide-react";
import { User } from "@/context/AuthContext";
import Link from "next/link";

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

type SpaceHealth = {
  key: string; label: string; space: string; api_name: string;
  ok: boolean; reason: string; token_set: boolean;
};

function SpacesCard() {
  const [spaces, setSpaces] = useState<SpaceHealth[] | null>(null);
  const [usage, setUsage] = useState<Record<string, number>>({});
  const [checkedAt, setCheckedAt] = useState("");
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(false);

  const load = (force = false) => {
    setLoading(true);
    setFailed(false);
    Promise.all([
      fetch(`${API}/api/health/spaces${force ? "?force=true" : ""}`).then((r) => r.json()),
      fetch(`${API}/api/usage/today`).then((r) => r.json()),
    ])
      .then(([h, u]) => { setSpaces(h.spaces); setCheckedAt(h.checked_at); setUsage(u.calls ?? {}); })
      .catch(() => setFailed(true))
      .finally(() => setLoading(false));
  };

  useEffect(() => { load(); }, []);

  return (
    <motion.div
      initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.35 }}
      className="card p-5"
    >
      <div className="flex items-center justify-between mb-4">
        <div>
          <h3 className="text-sm font-semibold" style={{ color: "var(--text)" }}>Hugging Face Spaces</h3>
          <p className="text-xs" style={{ color: "var(--text-3)" }}>
            API check only, no GPU quota used{checkedAt && ` · checked ${new Date(checkedAt).toLocaleTimeString()}`}
          </p>
        </div>
        <button onClick={() => load(true)} disabled={loading}
          className="flex items-center gap-1 text-xs font-medium px-3 py-1.5 rounded-lg"
          style={{ background: "var(--accent-light)", color: "var(--accent)" }}>
          {loading ? <Loader2 size={12} className="animate-spin" /> : <RefreshCw size={12} />} Check
        </button>
      </div>
      {failed && <p className="text-xs text-err">Could not reach the FastAPI server.</p>}
      {!spaces && !failed && <p className="text-xs" style={{ color: "var(--text-3)" }}>Checking…</p>}
      {spaces && (
        <div className="grid sm:grid-cols-3 gap-3">
          {spaces.map((s) => (
            <div key={s.key} className="p-4 rounded-lg" style={{ background: "var(--input-bg)" }}>
              <p className="text-xs font-semibold mb-0.5" style={{ color: "var(--text)" }}>{s.label}</p>
              <p className="text-[11px] mb-2 break-all" style={{ color: "var(--text-3)" }}>{s.space} · {s.api_name}</p>
              <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${s.ok ? "badge-ok" : "badge-err"}`}>
                {s.ok ? "● OK" : "● Failed"}
              </span>
              <p className="text-[11px] mt-2 break-words" style={{ color: "var(--text-3)" }}>{s.reason}</p>
              <p className="text-[11px] mt-1" style={{ color: "var(--text-2)" }}>Calls today: <b>{usage[s.space] ?? 0}</b></p>
            </div>
          ))}
        </div>
      )}
    </motion.div>
  );
}

export default function AdminDashboard() {
  const [recentUsers, setRecentUsers] = useState<User[]>([]);
  const [jobCount, setJobCount] = useState(0);

  useEffect(() => {
    fetch(`${process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000"}/auth/users`)
      .then((r) => r.json())
      .then((users: User[]) => setRecentUsers(users))
      .catch(() => {});
    const jobs: unknown[] = JSON.parse(localStorage.getItem("rsm_jobs") ?? "[]");
    setJobCount(jobs.length);
  }, []);

  const totalUsers = recentUsers.length + 1; // +1 for admin

  const stats = [
    { label: "Total Users",      value: String(totalUsers), icon: Users,       sub: `${recentUsers.length} registered + 1 admin`, href: "/admin/users" },
    { label: "Processing Jobs",  value: String(jobCount),   icon: ImageIcon,   sub: "Preprocessing pipeline runs",                href: "/admin/jobs" },
    { label: "Active Sessions",  value: "1",                icon: Activity,    sub: "Current admin session",                      href: null },
    { label: "System Status",    value: "Live",             icon: TrendingUp,  sub: "Next.js running on :3000",                   href: "/admin/settings" },
  ];

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-bold mb-1" style={{ color: "var(--text)" }}>Dashboard</h2>
        <p className="text-sm" style={{ color: "var(--text-3)" }}>
          Welcome back, Admin. Here&apos;s an overview of ReStyleMotion.
        </p>
      </div>

      {/* Stats grid */}
      <div className="grid sm:grid-cols-2 xl:grid-cols-4 gap-4">
        {stats.map((s, i) => {
          const inner = (
            <motion.div
              key={s.label}
              initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.07 }}
              className="card card-hover p-5"
              style={{ cursor: s.href ? "pointer" : "default" }}
            >
              <div className="flex items-center justify-between mb-3">
                <p className="text-xs font-medium" style={{ color: "var(--text-3)" }}>{s.label}</p>
                <div className="w-8 h-8 rounded-lg flex items-center justify-center" style={{ background: "var(--accent-light)" }}>
                  <s.icon size={15} style={{ color: "var(--accent)" }} />
                </div>
              </div>
              <p className="text-2xl font-extrabold font-display" style={{ color: "var(--text)" }}>{s.value}</p>
              <p className="text-xs mt-1" style={{ color: "var(--text-3)" }}>{s.sub}</p>
            </motion.div>
          );
          return s.href ? <Link key={s.label} href={s.href}>{inner}</Link> : inner;
        })}
      </div>

      {/* All Users table */}
      <motion.div
        initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.3 }}
        className="card overflow-hidden"
      >
        <div className="flex items-center justify-between px-5 py-4 border-b" style={{ borderColor: "var(--card-border)" }}>
          <h3 className="text-sm font-semibold" style={{ color: "var(--text)" }}>All Registered Users</h3>
          <Link
            href="/admin/users"
            className="text-xs font-medium px-3 py-1.5 rounded-lg transition-colors"
            style={{ background: "var(--accent-light)", color: "var(--accent)" }}
          >
            Manage Users →
          </Link>
        </div>

        {recentUsers.length === 0 ? (
          <div className="py-12 text-center">
            <UserCheck size={32} className="mx-auto mb-3 opacity-30" style={{ color: "var(--text-3)" }} />
            <p className="text-sm" style={{ color: "var(--text-3)" }}>No users have signed up yet.</p>
            <p className="text-xs mt-1" style={{ color: "var(--text-3)" }}>Users will appear here after they register.</p>
          </div>
        ) : (
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b" style={{ borderColor: "var(--card-border)", background: "var(--input-bg)" }}>
                {["#", "Name", "Email", "Role", "Joined"].map((h) => (
                  <th key={h} className="text-left px-5 py-3 text-xs font-semibold uppercase tracking-wider" style={{ color: "var(--text-3)" }}>
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {/* Admin row always first */}
              <tr className="border-b" style={{ borderColor: "var(--card-border)" }}>
                <td className="px-5 py-3 text-xs" style={{ color: "var(--text-3)" }}>1</td>
                <td className="px-5 py-3">
                  <div className="flex items-center gap-2.5">
                    <div className="w-7 h-7 rounded-full flex items-center justify-center text-xs font-bold text-white bg-grad">A</div>
                    <span className="font-medium text-sm" style={{ color: "var(--text)" }}>Admin</span>
                  </div>
                </td>
                <td className="px-5 py-3 text-sm" style={{ color: "var(--text-2)" }}>admin@restylemotion.com</td>
                <td className="px-5 py-3">
                  <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-semibold badge-info">
                    admin
                  </span>
                </td>
                <td className="px-5 py-3 text-xs" style={{ color: "var(--text-3)" }}>System</td>
              </tr>
              {recentUsers.map((u, idx) => (
                <tr key={u.id} className="table-row border-b last:border-0" style={{ borderColor: "var(--card-border)" }}>
                  <td className="px-5 py-3 text-xs" style={{ color: "var(--text-3)" }}>{idx + 2}</td>
                  <td className="px-5 py-3">
                    <div className="flex items-center gap-2.5">
                      <div className="w-7 h-7 rounded-full flex items-center justify-center text-xs font-bold text-white bg-grad">
                        {u.name[0].toUpperCase()}
                      </div>
                      <span className="font-medium text-sm" style={{ color: "var(--text)" }}>{u.name}</span>
                    </div>
                  </td>
                  <td className="px-5 py-3 text-sm" style={{ color: "var(--text-2)" }}>{u.email}</td>
                  <td className="px-5 py-3">
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-semibold badge-muted">
                      user
                    </span>
                  </td>
                  <td className="px-5 py-3 text-xs" style={{ color: "var(--text-3)" }}>
                    {new Date(u.createdAt).toLocaleDateString()}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </motion.div>

      <SpacesCard />

      {/* System Status */}
      <motion.div
        initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.4 }}
        className="card p-5"
      >
        <h3 className="text-sm font-semibold mb-4" style={{ color: "var(--text)" }}>System Status</h3>
        <div className="grid sm:grid-cols-2 gap-3">
          {[
            { label: "Next.js Frontend", port: "3000",  status: "running" },
            { label: "FastAPI Server",   port: "8000",  status: "check" },
          ].map((item) => (
            <div key={item.label} className="p-4 rounded-lg" style={{ background: "var(--input-bg)" }}>
              <p className="text-xs font-semibold mb-1" style={{ color: "var(--text)" }}>{item.label}</p>
              <p className="text-xs mb-2" style={{ color: "var(--text-3)" }}>Port: {item.port}</p>
              <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${item.status === "running" ? "badge-ok" : "badge-warn"}`}>
                {item.status === "running" ? "● Running" : "○ Check"}
              </span>
            </div>
          ))}
        </div>
      </motion.div>
    </div>
  );
}
