import { NextRequest, NextResponse } from "next/server";
import { generateOtp, setOtp, getOtp } from "@/lib/otpStore";
import { sendOtpEmail } from "@/lib/mailer";
import { isValidEmail, normalizeEmail, INVALID_EMAIL } from "@/lib/email";
import { domainAcceptsMail } from "@/lib/emailDomain";

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export async function POST(req: NextRequest) {
  try {
    const body = await req.json();
    const { purpose, name, password } = body;
    const email = normalizeEmail(body.email);

    if (!email || !purpose) {
      return NextResponse.json({ error: "email and purpose are required" }, { status: 400 });
    }

    if (!isValidEmail(email)) {
      return NextResponse.json({ error: INVALID_EMAIL }, { status: 400 });
    }

    // Rate-limit: don't allow resend within 60s
    const existing = getOtp(email);
    if (existing && existing.expires - Date.now() > 9 * 60 * 1000) {
      return NextResponse.json({ error: "Please wait 60 seconds before requesting a new code." }, { status: 429 });
    }

    if (purpose === "signup") {
      if (!(await domainAcceptsMail(email))) {
        return NextResponse.json(
          { error: `"${email.split("@")[1]}" cannot receive e-mail. Please check the address.` }, { status: 400 });
      }
      // The backend refuses bad and already registered addresses, so no code is sent for them.
      const check = await fetch(`${API}/auth/check-email`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email }),
      }).catch(() => null);
      if (!check) {
        return NextResponse.json({ error: "The server is not running. Please try again later." }, { status: 503 });
      }
      if (!check.ok) {
        const data = await check.json().catch(() => ({}));
        const error = typeof data.detail === "string" ? data.detail : "This e-mail address cannot be used.";
        return NextResponse.json({ error }, { status: 400 });
      }
    }

    const otp = generateOtp();

    setOtp(email, {
      otp,
      expires: Date.now() + 10 * 60 * 1000, // 10 minutes
      purpose,
      ...(purpose === "signup" && name && password ? { pendingUser: { name, password } } : {}),
    });

    await sendOtpEmail(email, otp, purpose);

    return NextResponse.json({ success: true, message: "OTP sent to " + email });
  } catch (err: unknown) {
    const msg = err instanceof Error ? err.message : "Failed to send OTP";
    console.error("[send-otp]", msg);
    return NextResponse.json({ error: msg }, { status: 500 });
  }
}
