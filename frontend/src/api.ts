const API_BASE = "/api";

export interface ChatResponse {
  reply: string;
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
