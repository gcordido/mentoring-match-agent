import { useState } from "react";
import { useAuth } from "../auth";
import DarkModeToggle from "./DarkModeToggle";
import maracasImg from "../assets/maracas_3d.png";
import "./ChatView.css";

export default function LoginPage() {
  const { login } = useAuth();
  const [loggingIn, setLoggingIn] = useState(false);

  const handleLogin = () => {
    setLoggingIn(true);
    login();
  };

  return (
    <div className="login-container">
      <div className="login-dark-toggle">
        <DarkModeToggle />
      </div>
      <div className="login-brand">
        <img src={maracasImg} alt="Maracas" className="login-logo" />
        <h1>
          Find Your <span className="accent">People</span>
        </h1>
        <p className="subtitle">HOLA &amp; SOMOS at Microsoft</p>
      </div>
      <p className="description">
        Get matched with a full-timer who shares your interests, background, and
        goals. Sign in with your Microsoft account to get started.
      </p>
      <button className="btn-login" onClick={handleLogin} disabled={loggingIn}>
        {loggingIn ? "Signing in…" : "Sign in with Microsoft"}
      </button>
      <div className="login-footer">
        Powered by <span className="hola-tag">SOMOS</span> · Early in Career
        chapter for HOLA
      </div>
    </div>
  );
}
