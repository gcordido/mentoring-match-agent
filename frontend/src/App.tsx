import { useState } from "react";
import { useAuth } from "./auth";
import ChatView from "./components/ChatView";
import AdminDashboard from "./components/AdminDashboard";
import LoginPage from "./components/LoginPage";

export default function App() {
  const { isAuthenticated, loading, getUserInfo, logout } = useAuth();
  const [view, setView] = useState<"chat" | "admin">("chat");

  if (loading) {
    return <div className="login-container"><p style={{ color: "var(--text-muted)" }}>Loading…</p></div>;
  }

  if (!isAuthenticated) {
    return <LoginPage />;
  }

  const user = getUserInfo();

  if (view === "admin") {
    return (
      <AdminDashboard
        userName={user?.name ?? "User"}
        onBack={() => setView("chat")}
        onLogout={logout}
      />
    );
  }

  return (
    <ChatView
      userName={user?.name ?? "User"}
      userEmail={user?.email ?? ""}
      onLogout={logout}
      onAdmin={() => setView("admin")}
    />
  );
}
