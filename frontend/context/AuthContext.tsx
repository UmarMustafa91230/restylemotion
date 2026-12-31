"use client";
import { createContext, useContext, useEffect, useState, ReactNode } from "react";

export interface User {
  id: string;
  name: string;
  email: string;
  role: "user" | "admin";
  createdAt: string;
  blocked?: boolean;
}

interface AuthCtx {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  signup: (name: string, email: string, password: string) => Promise<void>;
  registerOnly: (name: string, email: string, password: string) => Promise<void>;
  updateProfile: (id: string, updates: Partial<Pick<User, "name">>) => Promise<void>;
  blockUser: (id: string, blocked: boolean) => Promise<void>;
  deleteUser: (id: string) => Promise<void>;
  changePassword: (email: string, newPassword: string) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthCtx | null>(null);
const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const stored = localStorage.getItem("rsm_session");
    if (stored) setUser(JSON.parse(stored));
    setLoading(false);
  }, []);

  const setSession = (u: User) => {
    setUser(u);
    localStorage.setItem("rsm_session", JSON.stringify(u));
  };

  const login = async (email: string, password: string) => {
    const res = await fetch(`${API}/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail ?? "Login failed.");
    setSession(data as User);
  };

  // signup — used only if you want to auto-login after register (not used in current flow)
  const signup = async (name: string, email: string, password: string) => {
    const res = await fetch(`${API}/auth/register`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, email, password }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail ?? "Signup failed.");
    setSession(data as User);
  };

  // registerOnly — saves user via FastAPI WITHOUT logging in (used after OTP verify)
  const registerOnly = async (name: string, email: string, password: string) => {
    const res = await fetch(`${API}/auth/register`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, email, password }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail ?? "Registration failed.");
    // do NOT set session — user must log in manually
  };

  const updateProfile = async (id: string, updates: Partial<Pick<User, "name">>) => {
    const res = await fetch(`${API}/auth/update-profile`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id, name: updates.name }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail ?? "Update failed.");
    setSession(data as User);
  };

  const blockUser = async (id: string, blocked: boolean) => {
    const res = await fetch(`${API}/auth/block/${id}?blocked=${blocked}`, { method: "POST" });
    if (!res.ok) throw new Error("Failed to update user.");
  };

  const deleteUser = async (id: string) => {
    const res = await fetch(`${API}/auth/delete/${id}`, { method: "DELETE" });
    if (!res.ok) throw new Error("Failed to delete user.");
  };

  const changePassword = async (email: string, newPassword: string) => {
    const res = await fetch(`${API}/auth/change-password`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, new_password: newPassword }),
    });
    if (!res.ok) throw new Error("Failed to change password.");
  };

  const logout = () => {
    setUser(null);
    localStorage.removeItem("rsm_session");
  };

  return (
    <AuthContext.Provider value={{ user, loading, login, signup, registerOnly, updateProfile, blockUser, deleteUser, changePassword, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
