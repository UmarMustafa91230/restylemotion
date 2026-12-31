"use client";
import { useEffect, useState, useCallback } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { Search, Trash2, UserCheck, UserX, AlertTriangle, X, ShieldOff, ShieldCheck } from "lucide-react";
import { User, useAuth } from "@/context/AuthContext";
import { toast } from "sonner";

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

const ADMIN_USER: User = {
  id: "admin-1",
  name: "Admin",
  email: "admin@restylemotion.com",
  role: "admin",
  createdAt: new Date(0).toISOString(),
};

type ConfirmAction = { id: string; type: "delete" | "block" | "unblock" } | null;

export default function ManageUsersPage() {
  const { blockUser, deleteUser } = useAuth();
  const [users, setUsers] = useState<User[]>([]);
  const [search, setSearch] = useState("");
  const [confirm, setConfirm] = useState<ConfirmAction>(null);

  const load = useCallback(async () => {
    try {
      const res = await fetch(`${API}/auth/users`);
      const data: User[] = await res.json();
      setUsers([ADMIN_USER, ...data]);
    } catch {
      toast.error("Failed to load users.");
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const handleConfirm = async () => {
    if (!confirm) return;
    try {
      if (confirm.type === "delete") {
        await deleteUser(confirm.id);
        toast.success("User deleted.");
      } else {
        await blockUser(confirm.id, confirm.type === "block");
        toast.success(`User ${confirm.type === "block" ? "blocked" : "unblocked"}.`);
      }
      setConfirm(null);
      load();
    } catch {
      toast.error("Action failed.");
    }
  };

  const filtered = users.filter(
    (u) =>
      u.name.toLowerCase().includes(search.toLowerCase()) ||
      u.email.toLowerCase().includes(search.toLowerCase())
  );

  const confirmTarget = users.find((u) => u.id === confirm?.id);
  const confirmMeta = {
    delete:  { title: "Delete User",  desc: "This action cannot be undone.", btnLabel: "Delete",  btnClass: "btn-danger" },
    block:   { title: "Block User",   desc: "User won't be able to log in.", btnLabel: "Block",   btnClass: "btn-warn" },
    unblock: { title: "Unblock User", desc: "User will regain access.",      btnLabel: "Unblock", btnClass: "btn-ok" },
  };

  return (
    <div className="space-y-5">
      <div>
        <h2 className="text-xl font-bold mb-1" style={{ color: "var(--text)" }}>Manage Users</h2>
        <p className="text-sm" style={{ color: "var(--text-3)" }}>{users.length} total account{users.length !== 1 ? "s" : ""}</p>
      </div>

      <div className="relative max-w-sm">
        <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2" style={{ color: "var(--text-3)" }} />
        <input
          type="text" value={search} onChange={(e) => setSearch(e.target.value)}
          placeholder="Search by name or email…" className="input-base !pl-9"
        />
      </div>

      <motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} className="card overflow-hidden">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b" style={{ borderColor: "var(--card-border)", background: "var(--input-bg)" }}>
              {["#", "User", "Email", "Role", "Status", "Joined", "Actions"].map((h) => (
                <th key={h} className="text-left px-4 py-3 text-xs font-semibold uppercase tracking-wider" style={{ color: "var(--text-3)" }}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {filtered.length === 0 ? (
              <tr><td colSpan={7} className="text-center py-12 text-sm" style={{ color: "var(--text-3)" }}>No users found.</td></tr>
            ) : (
              filtered.map((u, idx) => (
                <tr key={u.id} className="border-b last:border-0" style={{ borderColor: "var(--card-border)" }}>
                  <td className="px-4 py-3 text-xs" style={{ color: "var(--text-3)" }}>{idx + 1}</td>
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-2.5">
                      <div className="w-7 h-7 rounded-full flex items-center justify-center text-xs font-bold text-white flex-shrink-0"
                        style={{ background: u.blocked ? "#9ca3af" : "var(--accent)" }}>
                        {u.name[0].toUpperCase()}
                      </div>
                      <span className="font-medium" style={{ color: "var(--text)" }}>{u.name}</span>
                    </div>
                  </td>
                  <td className="px-4 py-3" style={{ color: "var(--text-2)" }}>{u.email}</td>
                  <td className="px-4 py-3">
                    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-semibold ${u.role === "admin" ? "badge-info" : "badge-muted"}`}>
                      {u.role === "admin" ? <UserCheck size={11} /> : <UserX size={11} />} {u.role}
                    </span>
                  </td>
                  <td className="px-4 py-3">
                    {u.role === "admin" ? (
                      <span className="text-xs" style={{ color: "var(--text-3)" }}>—</span>
                    ) : u.blocked ? (
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-semibold badge-err">
                        <ShieldOff size={10} /> Blocked
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-semibold badge-ok">
                        <ShieldCheck size={10} /> Active
                      </span>
                    )}
                  </td>
                  <td className="px-4 py-3 text-xs" style={{ color: "var(--text-3)" }}>
                    {u.id === "admin-1" ? "System" : new Date(u.createdAt).toLocaleDateString()}
                  </td>
                  <td className="px-4 py-3">
                    {u.role !== "admin" ? (
                      <div className="flex items-center gap-1">
                        {u.blocked ? (
                          <button onClick={() => setConfirm({ id: u.id, type: "unblock" })}
                            className="flex items-center gap-1 px-2 py-1 rounded-lg text-xs font-medium"
                            style={{ background: "var(--ok-bg)", color: "var(--ok)" }}>
                            <ShieldCheck size={12} /> Unblock
                          </button>
                        ) : (
                          <button onClick={() => setConfirm({ id: u.id, type: "block" })}
                            className="flex items-center gap-1 px-2 py-1 rounded-lg text-xs font-medium"
                            style={{ background: "#fff7ed", color: "#ea580c" }}>
                            <ShieldOff size={12} /> Block
                          </button>
                        )}
                        <button onClick={() => setConfirm({ id: u.id, type: "delete" })}
                          className="w-7 h-7 rounded-lg flex items-center justify-center hover-err"
                          style={{ color: "var(--err)" }}>
                          <Trash2 size={14} />
                        </button>
                      </div>
                    ) : (
                      <span className="text-xs" style={{ color: "var(--text-3)" }}>—</span>
                    )}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </motion.div>

      <AnimatePresence>
        {confirm && confirmTarget && (
          <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
            className="fixed inset-0 z-50 flex items-center justify-center px-4"
            data-backdrop="" onClick={() => setConfirm(null)}>
            <motion.div initial={{ scale: 0.95, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} exit={{ scale: 0.95, opacity: 0 }}
              className="card p-6 w-full max-w-sm" onClick={(e) => e.stopPropagation()}>
              <div className="flex items-start justify-between mb-4">
                <div className="flex items-center gap-3">
                  <div className="w-9 h-9 rounded-lg tile-err flex items-center justify-center flex-shrink-0">
                    <AlertTriangle size={18} className="text-err" />
                  </div>
                  <div>
                    <h3 className="font-semibold text-sm" style={{ color: "var(--text)" }}>{confirmMeta[confirm.type].title}</h3>
                    <p className="text-xs mt-0.5" style={{ color: "var(--text-3)" }}>{confirmMeta[confirm.type].desc}</p>
                  </div>
                </div>
                <button onClick={() => setConfirm(null)} style={{ color: "var(--text-3)" }}><X size={16} /></button>
              </div>
              <p className="text-sm mb-5" style={{ color: "var(--text-2)" }}>
                Are you sure you want to {confirm.type}{" "}
                <span className="font-semibold" style={{ color: "var(--text)" }}>{confirmTarget.name}</span> ({confirmTarget.email})?
              </p>
              <div className="flex gap-2">
                <button onClick={() => setConfirm(null)}
                  className="flex-1 py-2 rounded-lg text-sm font-medium border"
                  style={{ borderColor: "var(--card-border)", color: "var(--text-2)" }}>Cancel</button>
                <button onClick={handleConfirm}
                  className={`flex-1 py-2 rounded-lg text-sm font-semibold text-white ${confirmMeta[confirm.type].btnClass}`}>
                  {confirmMeta[confirm.type].btnLabel}
                </button>
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
