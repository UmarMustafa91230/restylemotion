// Server-side in-memory OTP store
// Works perfectly for local dev — resets on server restart (which is fine for FYP)

interface OtpEntry {
  otp: string;
  expires: number;   // timestamp ms
  purpose: "signup" | "reset";
  // For signup: store pending user data until OTP verified
  pendingUser?: { name: string; password: string };
}

// Use globalThis to survive hot-reloads in Next.js dev mode
const g = globalThis as typeof globalThis & { _otpStore?: Map<string, OtpEntry> };
if (!g._otpStore) g._otpStore = new Map<string, OtpEntry>();

export const otpStore = g._otpStore;

export function generateOtp(): string {
  return Math.floor(100000 + Math.random() * 900000).toString();
}

export function setOtp(email: string, entry: OtpEntry) {
  otpStore.set(email.toLowerCase(), entry);
}

export function getOtp(email: string): OtpEntry | undefined {
  return otpStore.get(email.toLowerCase());
}

export function deleteOtp(email: string) {
  otpStore.delete(email.toLowerCase());
}
