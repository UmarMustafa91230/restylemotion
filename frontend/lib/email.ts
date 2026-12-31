// E-mail checks shared by the login, signup and forgot-password pages and the mail routes.
// The backend (restylemotion-api/emails.py) repeats the format check, so it cannot be skipped.

export const INVALID_EMAIL = "Please enter a valid e-mail address, for example name@gmail.com.";

export function normalizeEmail(value: unknown): string {
  return typeof value === "string" ? value.trim().toLowerCase() : "";
}

/** name@domain.tld: one @, no spaces, no leading/trailing/double dots, a real-looking ending. */
export function isValidEmail(value: unknown): boolean {
  const email = normalizeEmail(value);
  if (!email || email.length > 254) return false;
  const parts = email.split("@");
  if (parts.length !== 2) return false;
  const [local, domain] = parts;
  if (local.length > 64 || !/^[a-z0-9_%+'-]+(\.[a-z0-9_%+'-]+)*$/.test(local)) return false;
  const labels = domain.split(".");
  if (labels.length < 2) return false;
  if (!labels.every((l) => /^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$/.test(l))) return false;
  return /^([a-z]{2,63}|xn--[a-z0-9-]+)$/.test(labels[labels.length - 1]);
}
