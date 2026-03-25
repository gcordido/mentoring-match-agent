import { useState } from "react";
import "./ChatView.css";

const themes = [
  { id: "orange", label: "Orange" },
  { id: "blue", label: "Blue" },
  { id: "green", label: "Green" },
  { id: "purple", label: "Purple" },
] as const;

export default function ThemeSwitcher() {
  const [active, setActive] = useState("orange");
  const [dark, setDark] = useState(false);

  const switchTheme = (theme: string) => {
    setActive(theme);
    if (theme === "orange") {
      document.documentElement.removeAttribute("data-theme");
    } else {
      document.documentElement.setAttribute("data-theme", theme);
    }
  };

  const toggleMode = () => {
    const next = !dark;
    setDark(next);
    if (next) {
      document.documentElement.setAttribute("data-mode", "dark");
    } else {
      document.documentElement.removeAttribute("data-mode");
    }
  };

  return (
    <div className="theme-switcher">
      <span>Theme:</span>
      {themes.map((t) => (
        <button
          key={t.id}
          className={`theme-btn ${active === t.id ? "active" : ""}`}
          data-theme={t.id}
          onClick={() => switchTheme(t.id)}
          title={t.label}
        />
      ))}
      <button className="mode-toggle" onClick={toggleMode} title={dark ? "Light mode" : "Dark mode"}>
        {dark ? "☀️" : "🌙"}
      </button>
    </div>
  );
}
