import { useAuth } from "../auth";
import "./ChatView.css";

export default function LoginPage() {
  const { login } = useAuth();

  return (
    <div className="login-container">
      <h1>🎓 Mentoring Match</h1>
      <p>
        Get matched with the perfect mentor.
        Sign in with your @microsoft.com account to get started.
      </p>
      <button className="btn-login" onClick={login}>
        Sign in with Microsoft
      </button>
    </div>
  );
}
