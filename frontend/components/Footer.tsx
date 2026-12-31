"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Zap } from "lucide-react";

export default function Footer() {
  const pathname = usePathname();
  // The admin panel has its own full-height layout; the site footer does not belong under it.
  if (pathname.startsWith("/admin")) return null;

  return (
    <footer className="border-t mt-20" style={{ borderColor: "var(--card-border)" }}>
      <div className="max-w-7xl mx-auto px-6 py-8 flex flex-col sm:flex-row items-center justify-between gap-4 text-sm"
        style={{ color: "var(--text-3)" }}>
        <Link href="/" className="flex items-center gap-2 font-semibold" style={{ color: "var(--text)" }}>
          <span className="w-6 h-6 rounded-lg bg-grad flex items-center justify-center">
            <Zap size={12} className="text-white" />
          </span>
          ReStyleMotion
        </Link>
        <span>AI-powered Character Re-Styling &amp; Animation System</span>
        <nav className="flex items-center gap-4">
          <Link href="/studio" className="hover:underline">Studio</Link>
          <Link href="/ads" className="hover:underline">Ad Studio</Link>
          <Link href="/result" className="hover:underline">My Results</Link>
        </nav>
      </div>
    </footer>
  );
}
