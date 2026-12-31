import { NextRequest, NextResponse } from "next/server";
import { generateOtp, setOtp, getOtp } from "@/lib/otpStore";
import { sendOtpEmail } from "@/lib/mailer";
import { isValidEmail, normalizeEmail, INVALID_EMAIL } from "@/lib/email";

export async function POST(req: NextRequest) {
  try {
    const email = normalizeEmail((await req.json()).email);
    if (!email) return NextResponse.json({ error: "email is required" }, { status: 400 });
    if (!isValidEmail(email)) return NextResponse.json({ error: INVALID_EMAIL }, { status: 400 });

    // Rate-limit
    const existing = getOtp(email);
    if (existing && existing.expires - Date.now() > 9 * 60 * 1000) {
      return NextResponse.json({ error: "Please wait 60 seconds before requesting a new code." }, { status: 429 });
    }

    const otp = generateOtp();
    setOtp(email, { otp, expires: Date.now() + 10 * 60 * 1000, purpose: "reset" });
    await sendOtpEmail(email, otp, "reset");

    return NextResponse.json({ success: true });
  } catch (err: unknown) {
    const msg = err instanceof Error ? err.message : "Failed to send reset OTP";
    return NextResponse.json({ error: msg }, { status: 500 });
  }
}
