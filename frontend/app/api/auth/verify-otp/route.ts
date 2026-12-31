import { NextRequest, NextResponse } from "next/server";
import { getOtp, deleteOtp } from "@/lib/otpStore";
import { sendWelcomeEmail } from "@/lib/mailer";
import { normalizeEmail } from "@/lib/email";

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export async function POST(req: NextRequest) {
  try {
    const body = await req.json();
    const { otp } = body;
    const email = normalizeEmail(body.email);

    if (!email || !otp) {
      return NextResponse.json({ error: "email and otp are required" }, { status: 400 });
    }

    const entry = getOtp(email);

    if (!entry) {
      return NextResponse.json({ error: "No OTP found for this email. Please request a new code." }, { status: 400 });
    }

    if (Date.now() > entry.expires) {
      deleteOtp(email);
      return NextResponse.json({ error: "OTP has expired. Please request a new code." }, { status: 400 });
    }

    if (entry.otp !== otp.trim()) {
      return NextResponse.json({ error: "Incorrect code. Please try again." }, { status: 400 });
    }

    deleteOtp(email);

    // For signup — register user in FastAPI now that OTP is verified
    if (entry.purpose === "signup" && entry.pendingUser) {
      const { name, password } = entry.pendingUser;
      const res = await fetch(`${API}/auth/register`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, email, password }),
      });
      const data = await res.json();
      if (!res.ok) {
        return NextResponse.json({ error: data.detail ?? "Registration failed." }, { status: 400 });
      }
      // Send welcome email fire-and-forget
      sendWelcomeEmail(email, name).catch(() => {});
    }

    return NextResponse.json({ success: true, purpose: entry.purpose });
  } catch (err: unknown) {
    const msg = err instanceof Error ? err.message : "Verification failed";
    return NextResponse.json({ error: msg }, { status: 500 });
  }
}
