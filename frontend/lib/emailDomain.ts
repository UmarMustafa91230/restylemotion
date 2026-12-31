// Server only: does the domain of an e-mail address accept mail at all?
import { promises as dns } from "dns";

const TIMEOUT_MS = 5000;
const MISSING = new Set(["ENOTFOUND", "ENODATA"]);

async function lookup<T>(query: Promise<T[]>): Promise<T[] | null> {
  const timeout = new Promise<never>((_, reject) => setTimeout(() => reject(new Error("timeout")), TIMEOUT_MS));
  try {
    return await Promise.race([query, timeout]);
  } catch (err) {
    if (MISSING.has((err as NodeJS.ErrnoException).code ?? "")) return [];
    return null; // DNS itself is not working: unknown
  }
}

/**
 * false only when DNS clearly says the domain does not exist or cannot receive mail. When DNS
 * cannot be reached the answer is true: the code sent by e-mail is the real proof of the address.
 */
export async function domainAcceptsMail(email: string): Promise<boolean> {
  const domain = email.split("@")[1];
  const mx = await lookup(dns.resolveMx(domain));
  if (mx === null) return true;
  if (mx.length > 0) return mx.some((r) => r.exchange !== "" && r.exchange !== "."); // "." = no mail
  // No MX record: mail goes to the domain's own address, if it has one.
  const a = await lookup(dns.resolve4(domain));
  return a === null || a.length > 0;
}
