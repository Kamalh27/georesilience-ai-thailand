// Officer key: when the server sets MODERATION_KEY, every write except the public report form
// (POST /api/reports) needs it in the X-Moderation-Key header (backend/app/main.py). The key is
// kept for this browser tab only (sessionStorage) and asked for on the first refused write.

const KEY = "moderationKey";

export const officerKey = {
  get: () =>
    typeof window === "undefined" ? null : sessionStorage.getItem(KEY),
  set: (v: string | null) =>
    v ? sessionStorage.setItem(KEY, v) : sessionStorage.removeItem(KEY),
};

type Ask = () => Promise<string | null>;
let asker: Ask | null = null;

/** Registered by <OfficerKeyDialog /> (components/officer-key-dialog.tsx). */
export function setOfficerKeyAsker(fn: Ask | null) {
  asker = fn;
}

function withKey(init: RequestInit | undefined, key: string | null): RequestInit {
  return {
    ...init,
    headers: { ...(key ? { "X-Moderation-Key": key } : {}), ...init?.headers },
  };
}

/** fetch() that sends the officer key and, when a write is refused, asks for the key once and retries. */
export async function officerFetch(path: string, init?: RequestInit): Promise<Response> {
  const res = await fetch(path, withKey(init, officerKey.get()));
  const method = (init?.method ?? "GET").toUpperCase();
  if (res.status !== 401 || method === "GET" || !asker) return res;
  const key = await asker();
  if (!key) return res;
  const retry = await fetch(path, withKey(init, key));
  officerKey.set(retry.status === 401 ? null : key);
  return retry;
}
