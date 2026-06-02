const API_BASE = "/api";

// --------------------------------------------------------------------
// Entra access-token forwarding
// --------------------------------------------------------------------
// SWA EasyAuth issues an AAD access token when the user signs in. We
// fetch it from /.auth/me and forward it to /api/chat (and /api/reset)
// as Authorization: Bearer <token>. The backend relays it to the Power
// Automate flow that sends match-notification emails, so emails are
// authorized by the signed-in user's identity.
//
// Tokens are cached in module-local memory and re-fetched only when
// near expiry. Failures are non-fatal — the chat still works; the only
// consequence is the match record getting email_status="missing_token".
// --------------------------------------------------------------------

interface CachedToken {
  token: string;
  expiresAtMs: number;
}

let _cachedToken: CachedToken | null = null;

interface AuthMeIdentity {
  access_token?: string;
  expires_on?: string; // ISO timestamp
}

async function getUserAccessToken(): Promise<string | null> {
  const now = Date.now();
  if (_cachedToken && _cachedToken.expiresAtMs > now + 60_000) {
    return _cachedToken.token;
  }
  try {
    const res = await fetch("/.auth/me");
    if (!res.ok) return null;
    const payload = await res.json();
    // SWA shape: { clientPrincipal: {...}, ... } or a plain array of identities
    const identities: AuthMeIdentity[] = Array.isArray(payload)
      ? payload
      : payload?.clientPrincipal?.identityProvider
      ? [payload.clientPrincipal]
      : [];
    for (const id of identities) {
      const token = (id as any).access_token || (id as any).accessToken;
      if (typeof token === "string" && token.length > 0) {
        const expiresAt = (id as any).expires_on || (id as any).expiresOn;
        const expiresAtMs = expiresAt
          ? new Date(expiresAt).getTime()
          : now + 30 * 60_000; // assume 30 min if unknown
        _cachedToken = { token, expiresAtMs };
        return token;
      }
    }
  } catch {
    // Swallow — emails just won't be sent under user identity.
  }
  return null;
}

async function authHeaders(): Promise<Record<string, string>> {
  const token = await getUserAccessToken();
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (token) {
    // SWA Managed Functions reserves Authorization for its own internal
    // invocation token — anything we put there is silently replaced before
    // reaching the Function. Use a custom header that SWA passes through.
    headers["X-User-AAD-Token"] = token;
  }
  return headers;
}

export interface ChatResponse {
  reply: string;
}

export interface AdminStats {
  mentors: number;
  mentees: number;
  matches: number;
  matched_mentees: number;
  unmatched_mentees: number;
  total_capacity: number;
  remaining_capacity: number;
}

export interface Mentor {
  id: string;
  name: string;
  email: string;
  alias: string;
  location: string;
  business_function: string;
  team: string;
  current_mentees: number;
  max_mentees: number;
  hobbies: string[];
  mentoring_areas: string[];
}

export interface Mentee {
  id: string;
  name: string;
  email: string;
  location: string;
  business_function: string;
  team: string;
  matched_mentor_id: string | null;
  profile_completed_at: string | null;
}

export interface MatchScoreFactor {
  sub: number;
  weight: number;
  weighted: number;
  rationale: string;
}

export interface MatchScoreBreakdown {
  weighted_total: number;
  method: string;
  factors: Record<string, MatchScoreFactor>;
}

export interface MatchRecord {
  id: string;
  mentee_id: string;
  mentor_id: string;
  confidence_score: number;
  match_explanation: string;
  created_at: string;
  status: string;
  score_breakdown?: MatchScoreBreakdown | null;
  below_threshold?: boolean;
  scoring_method?: string;
}

export async function sendMessage(
  message: string,
  userName: string,
  userEmail: string
): Promise<ChatResponse> {
  const res = await fetch(`${API_BASE}/chat`, {
    method: "POST",
    headers: await authHeaders(),
    body: JSON.stringify({ message, userName, userEmail }),
  });

  if (!res.ok) {
    throw new Error(`Chat request failed: ${res.status}`);
  }

  return res.json();
}

export async function resetConversation(
  userName: string,
  userEmail: string
): Promise<ChatResponse> {
  const res = await fetch(`${API_BASE}/reset`, {
    method: "POST",
    headers: await authHeaders(),
    body: JSON.stringify({ userName, userEmail }),
  });

  if (!res.ok) {
    throw new Error(`Reset request failed: ${res.status}`);
  }

  return res.json();
}

// Admin API

async function adminFetch<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}/dash_${path}`, options);
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.error || `Request failed: ${res.status}`);
  }
  return res.json();
}

export const fetchAdminStats = () => adminFetch<AdminStats>("stats");

export const fetchMentors = () =>
  adminFetch<{ mentors: Mentor[]; count: number }>("mentors");

export const fetchMentees = () =>
  adminFetch<{ mentees: Mentee[]; count: number }>("mentees");

export const fetchMatches = () =>
  adminFetch<{ matches: MatchRecord[]; count: number }>("matches");

export const deleteMatch = (matchId: string) =>
  adminFetch<{ success: boolean }>(
    `matches?match_id=${encodeURIComponent(matchId)}`,
    { method: "DELETE" }
  );
