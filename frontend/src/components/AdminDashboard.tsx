import { useState, useEffect } from "react";
import {
  fetchAdminStats,
  fetchMentors,
  fetchMentees,
  fetchMatches,
  deleteMatch,
  type AdminStats,
  type Mentor,
  type Mentee,
  type MatchRecord,
} from "../api";
import DarkModeToggle from "./DarkModeToggle";
import "./ChatView.css";

type Tab = "overview" | "mentors" | "mentees" | "matches";

interface AdminDashboardProps {
  userName: string;
  onBack: () => void;
  onLogout: () => void;
}

export default function AdminDashboard({ userName, onBack, onLogout }: AdminDashboardProps) {
  const [tab, setTab] = useState<Tab>("overview");
  const [stats, setStats] = useState<AdminStats | null>(null);
  const [mentors, setMentors] = useState<Mentor[]>([]);
  const [mentees, setMentees] = useState<Mentee[]>([]);
  const [matches, setMatches] = useState<MatchRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = async () => {
    setLoading(true);
    setError(null);
    const results = await Promise.allSettled([
      fetchAdminStats(),
      fetchMentors(),
      fetchMentees(),
      fetchMatches(),
    ]);
    const labels = ["stats", "mentors", "mentees", "matches"];
    const errors: string[] = [];
    results.forEach((r, i) => {
      if (r.status === "rejected") {
        errors.push(`${labels[i]}: ${r.reason?.message ?? r.reason}`);
      }
    });
    if (results[0].status === "fulfilled") setStats(results[0].value);
    if (results[1].status === "fulfilled") setMentors(results[1].value.mentors);
    if (results[2].status === "fulfilled") setMentees(results[2].value.mentees);
    if (results[3].status === "fulfilled") setMatches(results[3].value.matches);
    if (errors.length) setError(errors.join(" • "));
    setLoading(false);
  };

  useEffect(() => { loadData(); }, []);

  const handleDeleteMatch = async (matchId: string) => {
    try {
      await deleteMatch(matchId);
      setMatches((prev) => prev.filter((m) => m.id !== matchId));
      if (stats) {
        setStats({ ...stats, matches: stats.matches - 1 });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete match");
    }
  };

  return (
    <div className="chat-container">
      <header className="chat-header">
        <div className="header-left">
          <h1><img src="/favicon.png" alt="" className="header-icon" /> Admin Dashboard</h1>
          <span className="user-badge">{userName}</span>
        </div>
        <div className="header-actions">
          <DarkModeToggle />
          <button className="btn-secondary" onClick={onBack}>← Chat</button>
          <button className="btn-secondary" onClick={onLogout}>Sign out</button>
        </div>
      </header>

      <nav style={{ display: "flex", gap: "8px", padding: "12px 16px", borderBottom: "1px solid var(--border)" }}>
        {(["overview", "mentors", "mentees", "matches"] as Tab[]).map((t) => (
          <button
            key={t}
            className={tab === t ? "btn-send" : "btn-secondary"}
            onClick={() => setTab(t)}
            style={{ textTransform: "capitalize", fontSize: "14px" }}
          >
            {t}
          </button>
        ))}
        <button className="btn-secondary" onClick={loadData} disabled={loading} style={{ marginLeft: "auto", fontSize: "14px" }}>
          ↻ Refresh
        </button>
      </nav>

      <div className="messages-area" style={{ padding: "16px" }}>
        {loading && <p style={{ color: "var(--text-muted)" }}>Loading…</p>}
        {error && <p style={{ color: "var(--error, #ef4444)" }}>⚠️ {error}</p>}

        {!loading && tab === "overview" && stats && <OverviewTab stats={stats} />}
        {!loading && tab === "mentors" && <MentorsTab mentors={mentors} />}
        {!loading && tab === "mentees" && <MenteesTab mentees={mentees} />}
        {!loading && tab === "matches" && (
          <MatchesTab matches={matches} mentors={mentors} mentees={mentees} onDelete={handleDeleteMatch} />
        )}
      </div>
    </div>
  );
}

function OverviewTab({ stats }: { stats: AdminStats }) {
  const cards = [
    { label: "Mentors", value: stats.mentors, color: "#22c55e" },
    { label: "Mentees", value: stats.mentees, color: "#4a9eed" },
    { label: "Matches", value: stats.matches, color: "#8b5cf6" },
    { label: "Unmatched", value: stats.unmatched_mentees, color: "#f59e0b" },
    { label: "Capacity Left", value: stats.remaining_capacity, color: "#06b6d4" },
  ];

  return (
    <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(140px, 1fr))", gap: "12px" }}>
      {cards.map((c) => (
        <div
          key={c.label}
          style={{
            padding: "20px",
            borderRadius: "12px",
            background: "var(--bg-secondary, #f5f5f5)",
            textAlign: "center",
          }}
        >
          <div style={{ fontSize: "32px", fontWeight: 700, color: c.color }}>{c.value}</div>
          <div style={{ fontSize: "14px", color: "var(--text-muted)", marginTop: "4px" }}>{c.label}</div>
        </div>
      ))}
    </div>
  );
}

function MentorsTab({ mentors }: { mentors: Mentor[] }) {
  if (!mentors.length) return <p style={{ color: "var(--text-muted)" }}>No mentors registered yet.</p>;

  return (
    <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "14px" }}>
      <thead>
        <tr style={{ borderBottom: "2px solid var(--border)", textAlign: "left" }}>
          <th style={{ padding: "8px" }}>Name</th>
          <th style={{ padding: "8px" }}>Team</th>
          <th style={{ padding: "8px" }}>Location</th>
          <th style={{ padding: "8px" }}>Function</th>
          <th style={{ padding: "8px" }}>Capacity</th>
        </tr>
      </thead>
      <tbody>
        {mentors.map((m) => (
          <tr key={m.id} style={{ borderBottom: "1px solid var(--border)" }}>
            <td style={{ padding: "8px" }}><strong>{m.name}</strong><br /><span style={{ fontSize: "12px", color: "var(--text-muted)" }}>{m.email}</span></td>
            <td style={{ padding: "8px" }}>{m.team}</td>
            <td style={{ padding: "8px" }}>{m.location}</td>
            <td style={{ padding: "8px" }}>{m.business_function}</td>
            <td style={{ padding: "8px" }}>{m.current_mentees}/{m.max_mentees}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function MenteesTab({ mentees }: { mentees: Mentee[] }) {
  if (!mentees.length) return <p style={{ color: "var(--text-muted)" }}>No mentees registered yet.</p>;

  return (
    <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "14px" }}>
      <thead>
        <tr style={{ borderBottom: "2px solid var(--border)", textAlign: "left" }}>
          <th style={{ padding: "8px" }}>Name</th>
          <th style={{ padding: "8px" }}>Team</th>
          <th style={{ padding: "8px" }}>Location</th>
          <th style={{ padding: "8px" }}>Function</th>
          <th style={{ padding: "8px" }}>Status</th>
        </tr>
      </thead>
      <tbody>
        {mentees.map((m) => (
          <tr key={m.id} style={{ borderBottom: "1px solid var(--border)" }}>
            <td style={{ padding: "8px" }}><strong>{m.name}</strong><br /><span style={{ fontSize: "12px", color: "var(--text-muted)" }}>{m.email}</span></td>
            <td style={{ padding: "8px" }}>{m.team}</td>
            <td style={{ padding: "8px" }}>{m.location}</td>
            <td style={{ padding: "8px" }}>{m.business_function}</td>
            <td style={{ padding: "8px" }}>
              {m.matched_mentor_id ? (
                <span style={{ color: "#22c55e" }}>✅ Matched</span>
              ) : m.profile_completed_at ? (
                <span style={{ color: "#f59e0b" }}>⏳ Awaiting match</span>
              ) : (
                <span style={{ color: "var(--text-muted)" }}>📝 In progress</span>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function MatchesTab({
  matches, mentors, mentees, onDelete,
}: {
  matches: MatchRecord[];
  mentors: Mentor[];
  mentees: Mentee[];
  onDelete: (id: string) => void;
}) {
  if (!matches.length) return <p style={{ color: "var(--text-muted)" }}>No matches yet.</p>;

  const mentorMap = Object.fromEntries(mentors.map((m) => [m.id, m.name]));
  const menteeMap = Object.fromEntries(mentees.map((m) => [m.id, m.name]));

  return (
    <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "14px" }}>
      <thead>
        <tr style={{ borderBottom: "2px solid var(--border)", textAlign: "left" }}>
          <th style={{ padding: "8px" }}>Mentee</th>
          <th style={{ padding: "8px" }}>Mentor</th>
          <th style={{ padding: "8px" }}>Score</th>
          <th style={{ padding: "8px" }}>Date</th>
          <th style={{ padding: "8px" }}>Actions</th>
        </tr>
      </thead>
      <tbody>
        {matches.map((m) => (
          <tr key={m.id} style={{ borderBottom: "1px solid var(--border)" }}>
            <td style={{ padding: "8px" }}>{menteeMap[m.mentee_id] ?? m.mentee_id}</td>
            <td style={{ padding: "8px" }}>{mentorMap[m.mentor_id] ?? m.mentor_id}</td>
            <td style={{ padding: "8px" }}>{(m.confidence_score * 100).toFixed(0)}%</td>
            <td style={{ padding: "8px" }}>{new Date(m.created_at).toLocaleDateString()}</td>
            <td style={{ padding: "8px" }}>
              <button
                className="btn-secondary"
                style={{ fontSize: "12px", padding: "4px 8px" }}
                onClick={() => onDelete(m.id)}
              >
                🗑️ Delete
              </button>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
