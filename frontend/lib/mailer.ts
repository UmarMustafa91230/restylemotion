import nodemailer from "nodemailer";

// Gmail SMTP transporter
// Uses App Password — NOT your real Gmail password
const transporter = nodemailer.createTransport({
  service: "gmail",
  auth: {
    user: process.env.GMAIL_USER,   // your Gmail address
    pass: process.env.GMAIL_PASS,   // Gmail App Password (16 chars, no spaces)
  },
});

export async function sendWelcomeEmail(to: string, name: string) {
  const html = `
    <div style="font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;max-width:520px;margin:0 auto;padding:32px 16px;background:#f3f4f6">
      <div style="background:#ffffff;border-radius:16px;overflow:hidden;border:1px solid #e5e7eb">

        <!-- Header banner -->
        <div style="background:#4f46e5;padding:36px 32px;text-align:center">
          <div style="display:inline-flex;width:56px;height:56px;background:rgba(255,255,255,0.15);border-radius:14px;align-items:center;justify-content:center;margin-bottom:14px">
            <span style="color:#ffffff;font-size:28px;font-weight:900;line-height:1">R</span>
          </div>
          <h1 style="margin:0;color:#ffffff;font-size:24px;font-weight:800;letter-spacing:-0.5px">ReStyleMotion</h1>
          <p style="margin:6px 0 0;color:rgba(255,255,255,0.75);font-size:13px">AI Character Re-Styling &amp; Animation</p>
        </div>

        <!-- Body -->
        <div style="padding:36px 32px">
          <h2 style="margin:0 0 6px;font-size:20px;font-weight:700;color:#111827">Welcome aboard, ${name}! 🎉</h2>
          <p style="margin:0 0 24px;font-size:14px;color:#6b7280;line-height:1.7">
            Your account is verified and ready to go. We're thrilled to have you join ReStyleMotion.
          </p>

          <!-- What you can do -->
          <div style="background:#f9fafb;border-radius:12px;padding:24px;margin-bottom:24px;border:1px solid #f3f4f6">
            <p style="margin:0 0 16px;font-size:13px;font-weight:700;color:#374151;text-transform:uppercase;letter-spacing:0.6px">What you can do</p>

            <div style="display:flex;align-items:flex-start;gap:12px;margin-bottom:14px">
              <div style="width:36px;height:36px;background:#ede9fe;border-radius:9px;display:flex;align-items:center;justify-content:center;flex-shrink:0;font-size:18px">👗</div>
              <div>
                <p style="margin:0 0 2px;font-size:14px;font-weight:600;color:#111827">Virtual Outfit Try-On</p>
                <p style="margin:0;font-size:13px;color:#6b7280;line-height:1.5">Upload a person photo and an outfit — our AI drapes it realistically onto the character.</p>
              </div>
            </div>

            <div style="display:flex;align-items:flex-start;gap:12px;margin-bottom:14px">
              <div style="width:36px;height:36px;background:#ede9fe;border-radius:9px;display:flex;align-items:center;justify-content:center;flex-shrink:0;font-size:18px">🎨</div>
              <div>
                <p style="margin:0 0 2px;font-size:14px;font-weight:600;color:#111827">Background Replacement</p>
                <p style="margin:0;font-size:13px;color:#6b7280;line-height:1.5">Describe any scene in text and our AI generates a matching background behind your character.</p>
              </div>
            </div>

            <div style="display:flex;align-items:flex-start;gap:12px;margin-bottom:14px">
              <div style="width:36px;height:36px;background:#ede9fe;border-radius:9px;display:flex;align-items:center;justify-content:center;flex-shrink:0;font-size:18px">🧠</div>
              <div>
                <p style="margin:0 0 2px;font-size:14px;font-weight:600;color:#111827">6-Step AI Pipeline</p>
                <p style="margin:0;font-size:13px;color:#6b7280;line-height:1.5">Watch your image transform step-by-step: resize → background removal → face detection → body segmentation → color palette → final composite.</p>
              </div>
            </div>

            <div style="display:flex;align-items:flex-start;gap:12px">
              <div style="width:36px;height:36px;background:#ede9fe;border-radius:9px;display:flex;align-items:center;justify-content:center;flex-shrink:0;font-size:18px">💾</div>
              <div>
                <p style="margin:0 0 2px;font-size:14px;font-weight:600;color:#111827">Save &amp; Download</p>
                <p style="margin:0;font-size:13px;color:#6b7280;line-height:1.5">Save your styled projects to your dashboard and download individual step images or the final animation video.</p>
              </div>
            </div>
          </div>

          <!-- CTA -->
          <div style="text-align:center;margin-bottom:24px">
            <a href="http://localhost:3000/studio"
              style="display:inline-block;background:#4f46e5;color:#ffffff;text-decoration:none;font-size:15px;font-weight:700;padding:14px 36px;border-radius:10px;letter-spacing:0.2px">
              Open the Studio →
            </a>
          </div>

          <!-- Tips -->
          <div style="border-left:3px solid #4f46e5;padding:12px 16px;background:#f5f3ff;border-radius:0 8px 8px 0;margin-bottom:24px">
            <p style="margin:0 0 4px;font-size:13px;font-weight:700;color:#4f46e5">💡 Quick tip</p>
            <p style="margin:0;font-size:13px;color:#6b7280;line-height:1.6">
              For best results, use a clear front-facing photo with good lighting and a plain background when uploading your person image.
            </p>
          </div>

          <p style="margin:0;font-size:14px;color:#6b7280;line-height:1.7">
            If you have any questions, just reply to this email — we're always happy to help.
          </p>
          <p style="margin:12px 0 0;font-size:14px;color:#374151;font-weight:600">— The ReStyleMotion Team</p>
        </div>

        <!-- Footer -->
        <div style="background:#f9fafb;border-top:1px solid #f3f4f6;padding:20px 32px;text-align:center">
          <p style="margin:0;font-size:11px;color:#9ca3af;line-height:1.6">
            © ${new Date().getFullYear()} ReStyleMotion &nbsp;·&nbsp; FYP Project <br/>
            You're receiving this because you just created an account.
          </p>
        </div>
      </div>
    </div>
  `;

  await transporter.sendMail({
    from: `"ReStyleMotion" <${process.env.GMAIL_USER}>`,
    to,
    subject: `Welcome to ReStyleMotion, ${name}! 🎉`,
    html,
  });
}

export async function sendOtpEmail(to: string, otp: string, purpose: "signup" | "reset") {
  const subject =
    purpose === "signup"
      ? "Verify your ReStyleMotion account"
      : "Reset your ReStyleMotion password";

  const action =
    purpose === "signup" ? "complete your registration" : "reset your password";

  const html = `
    <div style="font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;max-width:480px;margin:0 auto;padding:32px 24px;background:#f8f9fb">
      <div style="background:#ffffff;border-radius:12px;padding:32px;border:1px solid #e4e7ec">
        <div style="text-align:center;margin-bottom:24px">
          <div style="display:inline-block;width:48px;height:48px;background:#4f46e5;border-radius:12px;line-height:48px;margin-bottom:12px">
            <span style="color:white;font-size:24px;font-weight:900">R</span>
          </div>
          <h1 style="margin:0;font-size:22px;font-weight:700;color:#111827">ReStyleMotion</h1>
        </div>

        <h2 style="font-size:18px;font-weight:600;color:#111827;margin:0 0 8px">${subject}</h2>
        <p style="color:#4b5563;font-size:14px;margin:0 0 24px;line-height:1.6">
          Use the code below to ${action}. This code expires in <strong>10 minutes</strong>.
        </p>

        <div style="background:#f3f4f6;border-radius:10px;padding:24px;text-align:center;margin-bottom:24px;border:2px dashed #d1d5db">
          <span style="font-size:40px;font-weight:900;letter-spacing:12px;color:#4f46e5;font-family:monospace">${otp}</span>
        </div>

        <p style="color:#9ca3af;font-size:12px;margin:0;line-height:1.6">
          If you didn't request this, you can safely ignore this email.<br/>
          Do not share this code with anyone.
        </p>
      </div>
      <p style="text-align:center;color:#9ca3af;font-size:11px;margin-top:16px">
        © ${new Date().getFullYear()} ReStyleMotion &nbsp;·&nbsp; 
      </p>
    </div>
  `;

  await transporter.sendMail({
    from: `"ReStyleMotion" <${process.env.GMAIL_USER}>`,
    to,
    subject,
    html,
  });
}
