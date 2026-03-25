import { useAuth } from "./auth";
import ChatView from "./components/ChatView";
import LoginPage from "./components/LoginPage";

export default function App() {
  const { isAuthenticated, loading, getUserInfo, logout } = useAuth();

  if (loading) {
    return <div className="login-container"><p style={{ color: "var(--text-muted)" }}>Loading…</p></div>;
  }

  if (!isAuthenticated) {
    return <LoginPage />;
  }

  const user = getUserInfo();
  return (
    <ChatView
      userName={user?.name ?? "User"}
      userEmail={user?.email ?? ""}
      onLogout={logout}
    />
  );
}
