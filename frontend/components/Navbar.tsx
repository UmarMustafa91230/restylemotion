"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Zap, Sun, Moon, LogOut, User, LayoutDashboard, Settings, KeyRound, ChevronDown, Menu, X } from "lucide-react";
import { useTheme } from "@/context/ThemeContext";
import { useAuth } from "@/context/AuthContext";

const NAV_LINKS: { href: string; label: string; authOnly?: boolean }[] = [
  { href: "/",       label: "Home" },
  { href: "/studio", label: "Studio" },
  { href: "/ads",    label: "Ad Studio" },
  { href: "/result", label: "My Results", authOnly: true },
  { href: "/dashboard", label: "Dashboard", authOnly: true },
];

const MENU_ITEMS = [
  { href: "/profile", label: "View Profile", icon: User },
  { href: "/profile?tab=password", label: "Change Password", icon: KeyRound },
  { href: "/profile?tab=settings", label: "Settings", icon: Settings },
];

export default function Navbar() {
  const pathname = usePathname();
  const router = useRouter();
  const { theme, toggle } = useTheme();
  const { user, logout } = useAuth();
  const [open, setOpen] = useState(false);          // user dropdown
  const [mobile, setMobile] = useState(false);      // mobile menu
  const [scrolled, setScrolled] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onScroll = () => setScrolled(window.scrollY > 8);
    onScroll();
    document.addEventListener("mousedown", handler);
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      document.removeEventListener("mousedown", handler);
      window.removeEventListener("scroll", onScroll);
    };
  }, []);

  // Close the menus when the page changes.
  useEffect(() => { setMobile(false); setOpen(false); }, [pathname]);

  const handleLogout = () => {
    setOpen(false);
    logout();
    router.push("/");
  };

  if (pathname.startsWith("/admin")) return null;

  const links = NAV_LINKS.filter((l) => !l.authOnly || user);

  return (
    <nav
      className="glass fixed top-0 left-0 right-0 z-50 border-b transition-shadow duration-300"
      style={{ borderColor: "var(--nav-border)", boxShadow: scrolled ? "var(--shadow-md)" : "none" }}
    >
      <div className="max-w-7xl mx-auto px-4 sm:px-6 flex items-center justify-between" style={{ height: "60px" }}>
        {/* Logo */}
        <Link href="/" className="group flex items-center gap-2 font-bold text-lg font-display">
          <span className="w-8 h-8 rounded-xl bg-grad flex items-center justify-center transition-transform duration-300 group-hover:rotate-[-8deg] group-hover:scale-105"
            style={{ boxShadow: "var(--glow)" }}>
            <Zap size={15} className="text-white" />
          </span>
          <span style={{ color: "var(--text)" }}>ReStyle<span className="text-gradient">Motion</span></span>
        </Link>

        {/* Nav links: the highlight slides from one link to the next */}
        <div className="hidden md:flex items-center gap-1">
          {links.map((l) => {
            const active = pathname === l.href;
            return (
              <Link key={l.href} href={l.href}
                className="relative px-3 py-1.5 text-sm font-medium rounded-[0.625rem] transition-colors"
                style={{ color: active ? "var(--accent)" : "var(--text-2)" }}>
                {active && (
                  <motion.span layoutId="nav-pill" className="absolute inset-0 rounded-[0.625rem]"
                    style={{ background: "var(--accent-light)" }}
                    transition={{ type: "spring", stiffness: 420, damping: 34 }} />
                )}
                <span className="relative">{l.label}</span>
              </Link>
            );
          })}
        </div>

        {/* Right side */}
        <div className="flex items-center gap-2">
          <button
            onClick={toggle}
            className="w-9 h-9 rounded-xl flex items-center justify-center transition-colors hover:text-[var(--accent)]"
            style={{ background: "var(--input-bg)", color: "var(--text-2)" }}
            title="Toggle theme" aria-label="Toggle light or dark theme"
          >
            <AnimatePresence mode="wait" initial={false}>
              <motion.span key={theme} initial={{ rotate: -90, opacity: 0 }} animate={{ rotate: 0, opacity: 1 }}
                exit={{ rotate: 90, opacity: 0 }} transition={{ duration: 0.18 }} className="flex">
                {theme === "light" ? <Moon size={16} /> : <Sun size={16} />}
              </motion.span>
            </AnimatePresence>
          </button>

          {user ? (
            <>
              {user.role === "admin" && (
                <Link
                  href="/admin"
                  className="hidden sm:flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-sm font-medium transition-colors"
                  style={{ background: "var(--accent-light)", color: "var(--accent)" }}
                >
                  <LayoutDashboard size={14} /> Admin
                </Link>
              )}

              {/* User dropdown */}
              <div className="relative" ref={ref}>
                <button
                  onClick={() => setOpen((o) => !o)}
                  className="flex items-center gap-2 pl-1.5 pr-2.5 py-1.5 rounded-xl text-sm transition-colors"
                  style={{ background: "var(--input-bg)", color: "var(--text-2)" }}
                  aria-haspopup="menu" aria-expanded={open}
                >
                  <span className="w-6 h-6 rounded-full bg-grad flex items-center justify-center text-xs font-bold text-white flex-shrink-0">
                    {user.name[0].toUpperCase()}
                  </span>
                  <span className="hidden sm:inline font-medium">{user.name}</span>
                  <ChevronDown size={13} className={`transition-transform duration-200 ${open ? "rotate-180" : ""}`} />
                </button>

                <AnimatePresence>
                  {open && (
                    <motion.div
                      initial={{ opacity: 0, y: -6, scale: 0.97 }} animate={{ opacity: 1, y: 0, scale: 1 }}
                      exit={{ opacity: 0, y: -6, scale: 0.97 }} transition={{ duration: 0.15 }}
                      className="absolute right-0 mt-2 w-56 rounded-2xl border overflow-hidden z-50 origin-top-right"
                      style={{ background: "var(--card)", borderColor: "var(--card-border)", boxShadow: "var(--shadow-md)" }}
                      role="menu"
                    >
                      <div className="px-4 py-3 border-b" style={{ borderColor: "var(--card-border)" }}>
                        <p className="text-sm font-semibold truncate" style={{ color: "var(--text)" }}>{user.name}</p>
                        <p className="text-xs truncate mt-0.5" style={{ color: "var(--text-3)" }}>{user.email}</p>
                      </div>

                      <div className="py-1">
                        {MENU_ITEMS.map((m) => (
                          <Link key={m.href} href={m.href} onClick={() => setOpen(false)} role="menuitem"
                            className="flex items-center gap-2.5 px-4 py-2.5 text-sm transition-colors hover:bg-[var(--accent-light)] hover:text-[var(--accent)]"
                            style={{ color: "var(--text-2)" }}>
                            <m.icon size={14} /> {m.label}
                          </Link>
                        ))}
                      </div>

                      <div className="border-t py-1" style={{ borderColor: "var(--card-border)" }}>
                        <button onClick={handleLogout} role="menuitem"
                          className="w-full flex items-center gap-2.5 px-4 py-2.5 text-sm text-err transition-colors hover-err0/10">
                          <LogOut size={14} /> Logout
                        </button>
                      </div>
                    </motion.div>
                  )}
                </AnimatePresence>
              </div>
            </>
          ) : (
            <>
              <Link href="/login" className="nav-link hidden sm:inline-block">Login</Link>
              <Link href="/signup" className="btn-primary px-4 py-1.5 rounded-xl text-sm font-semibold">Sign Up</Link>
            </>
          )}

          {/* Mobile menu button */}
          <button onClick={() => setMobile((m) => !m)}
            className="md:hidden w-9 h-9 rounded-xl flex items-center justify-center"
            style={{ background: "var(--input-bg)", color: "var(--text-2)" }}
            aria-label={mobile ? "Close menu" : "Open menu"} aria-expanded={mobile}>
            {mobile ? <X size={17} /> : <Menu size={17} />}
          </button>
        </div>
      </div>

      {/* Mobile menu */}
      <AnimatePresence>
        {mobile && (
          <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.2 }}
            className="md:hidden overflow-hidden border-t" style={{ borderColor: "var(--nav-border)" }}>
            <div className="px-4 py-3 flex flex-col gap-1">
              {links.map((l) => (
                <Link key={l.href} href={l.href}
                  className={`nav-link ${pathname === l.href ? "nav-link-active" : ""}`}>
                  {l.label}
                </Link>
              ))}
              {!user && <Link href="/login" className="nav-link sm:hidden">Login</Link>}
              {user?.role === "admin" && <Link href="/admin" className="nav-link sm:hidden">Admin</Link>}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </nav>
  );
}
