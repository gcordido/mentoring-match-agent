import { useAuth } from "../auth";
import "./ChatView.css";

export default function LoginPage() {
  const { login } = useAuth();

  return (
    <div className="login-container">
      <div className="login-brand">
        <h1>
          Mentoring <span className="accent">Match</span>
        </h1>
        <p className="subtitle">HOLA &amp; SOMOS at Microsoft</p>
      </div>
      <p className="description">
        Get matched with a mentor who shares your interests, background, and
        goals. Sign in with your Microsoft account to get started.
      </p>
      <button className="btn-login" onClick={login}>
        Sign in with Microsoft
      </button>
      <div className="login-footer">
        Powered by <span className="hola-tag">HOLA</span> · Hispanic and Latinx
        Organization of Leaders in Action
      </div>
    </div>
  );
}
