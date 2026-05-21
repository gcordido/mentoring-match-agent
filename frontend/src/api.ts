const API_BASE = "/api";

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
    headers: { "Content-Type": "application/json" },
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
    headers: { "Content-Type": "application/json" },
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
