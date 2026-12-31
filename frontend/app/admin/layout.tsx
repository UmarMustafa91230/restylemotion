"use client";
import { useEffect } from "react";
import { useRouter, usePathname } from "next/navigation";
import Link from "next/link";
import { useAuth } from "@/context/AuthContext";
import { useTheme } from "@/context/ThemeContext";
import {
  LayoutDashboard, Users, Settings, LogOut, Zap,
  Sun, Moon, ChevronRight, Briefcase,
} from "lucide-react";

const SIDEBAR_LINKS = [
  { href: "/admin",          icon: LayoutDashboard, label: "Dashboard" },
  { href: "/admin/users",    icon: Users,           label: "Manage Users" },
  { href: "/admin/jobs",     icon: Briefcase,       label: "Jobs Monitor" },
  { href: "/admin/settings", icon: Settings,        label: "Settings" },
];

export default function AdminLayout({ children }: { children: React.ReactNode }) {
  const { user, loading, logout } = useAuth();
  const { theme, toggle } = useTheme();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (loading) return;                              // wait for localStorage restore
    if (!user) { router.replace("/login"); return; }
    if (user.role !== "admin") router.replace("/");
  }, [user, loading, router]);

  // Spinner while auth resolves — prevents flash to /login
  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <div
          className="w-6 h-6 rounded-full border-2 animate-spin"
          style={{ borderColor: "var(--accent)", borderTopColor: "transparent" }}
        />
      </div>
    );
  }

  if (!user || user.role !== "admin") return null;

  return (
    <div className="flex min-h-screen">
      {/* ── Sidebar ─────────────────────────────────────── */}
      <aside
        className="w-56 flex-shrink-0 flex flex-col border-r fixed top-0 left-0 h-full z-40"
        style={{ background: "var(--sidebar)", borderColor: "var(--card-border)" }}
      >
        {/* Logo */}
        <div className="h-14 flex items-center gap-2 px-5 border-b flex-shrink-0" style={{ borderColor: "var(--card-border)" }}>
          <div className="w-7 h-7 rounded-lg flex items-center justify-center bg-grad" style={{ boxShadow: "var(--glow)" }}>
            <Zap size={14} className="text-white" />
          </div>
          <span className="font-bold text-sm font-display" style={{ color: "var(--text)" }}>
            ReStyle<span className="text-gradient">Motion</span>
          </span>
        </div>

        {/* Nav links */}
        <nav className="flex-1 p-3 space-y-0.5 overflow-y-auto">
          <p className="text-xs font-semibold uppercase tracking-wider px-3 py-2" style={{ color: "var(--text-3)" }}>
            Admin Panel
          </p>
          {SIDEBAR_LINKS.map((l) => {
            const active = pathname === l.href;
            return (
              <Link
                key={l.href}
                href={l.href}
                className={`relative flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${active ? "" : "nav-link"}`}
                style={{
                  background: active ? "var(--accent-light)" : undefined,
                  color: active ? "var(--accent)" : "var(--text-2)",
                }}
              >
                {active && <span className="absolute left-0 top-2 bottom-2 w-[3px] rounded-full bg-grad" />}
                <l.icon size={16} />
                {l.label}
                {active && <ChevronRight size={13} className="ml-auto" />}
              </Link>
            );
          })}
        </nav>

        {/* Bottom: user info + theme + logout */}
        <div className="p-3 border-t space-y-1 flex-shrink-0" style={{ borderColor: "var(--card-border)" }}>
          <div className="flex items-center gap-2 px-3 py-2 rounded-lg" style={{ background: "var(--input-bg)" }}>
            <div
              className="w-7 h-7 rounded-full flex items-center justify-center text-xs font-bold text-white flex-shrink-0 bg-grad"
            >
              {user.name[0].toUpperCase()}
            </div>
            <div className="flex-1 min-w-0">
              <p className="text-xs font-semibold truncate" style={{ color: "var(--text)" }}>{user.name}</p>
              <p className="text-xs" style={{ color: "var(--text-3)" }}>Administrator</p>
            </div>
          </div>

          <button
            onClick={toggle}
            className="flex items-center gap-2.5 w-full px-3 py-2 rounded-lg text-sm transition-colors hover:opacity-80"
            style={{ color: "var(--text-2)" }}
          >
            {theme === "light" ? <Moon size={15} /> : <Sun size={15} />}
            {theme === "light" ? "Dark mode" : "Light mode"}
          </button>

          <button
            onClick={() => { logout(); router.push("/"); }}
            className="flex items-center gap-2.5 w-full px-3 py-2 rounded-lg text-sm transition-colors hover-err"
            style={{ color: "var(--err)" }}
          >
            <LogOut size={15} /> Logout
          </button>
        </div>
      </aside>

      {/* ── Main content ────────────────────────────────── */}
      <div className="flex-1 flex flex-col min-w-0 ml-56">
        <header
          className="h-14 flex items-center px-6 border-b sticky top-0 z-30 glass"
          style={{ borderColor: "var(--card-border)" }}
        >
          <div className="flex items-center gap-2 text-sm">
            <span style={{ color: "var(--text-3)" }}>Admin</span>
            <ChevronRight size={13} style={{ color: "var(--text-3)" }} />
            <span className="font-semibold" style={{ color: "var(--text)" }}>
              {SIDEBAR_LINKS.find((l) => l.href === pathname)?.label ?? "Panel"}
            </span>
          </div>
        </header>
        <main className="flex-1 p-6 overflow-auto">{children}</main>
      </div>
    </div>
  );
}
