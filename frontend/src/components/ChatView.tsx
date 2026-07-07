import { useState, useRef, useEffect } from "react";
import ReactMarkdown from "react-markdown";
import { sendMessage, resetConversation } from "../api";
import DarkModeToggle from "./DarkModeToggle";
import "./ChatView.css";

interface Message {
  role: "user" | "assistant";
  content: string;
}

interface ChatViewProps {
  userName: string;
  userEmail: string;
  onLogout: () => void;
  onAdmin?: () => void;
}

export default function ChatView({ userName, userEmail, onLogout, onAdmin }: ChatViewProps) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  };

  useEffect(scrollToBottom, [messages]);

  // Trigger welcome message on mount
  useEffect(() => {
    const welcome = async () => {
      setLoading(true);
      try {
        const res = await sendMessage("", userName, userEmail);
        setMessages([{ role: "assistant", content: res.reply }]);
      } catch {
        setMessages([{
          role: "assistant",
          content: "Sorry, I couldn't connect. Please try refreshing the page.",
        }]);
      } finally {
        setLoading(false);
      }
    };
    welcome();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const handleSend = async () => {
    const text = input.trim();
    if (!text || loading) return;

    setInput("");
    setMessages((prev) => [...prev, { role: "user", content: text }]);
    setLoading(true);

    try {
      const res = await sendMessage(text, userName, userEmail);
      setMessages((prev) => [...prev, { role: "assistant", content: res.reply }]);
    } catch {
      setMessages((prev) => [
        ...prev,
        { role: "assistant", content: "Something went wrong. Please try again." },
      ]);
    } finally {
      setLoading(false);
    }
  };

  // Re-focus textarea whenever loading completes
  useEffect(() => {
    if (!loading) {
      inputRef.current?.focus();
    }
  }, [loading]);

  const handleReset = async () => {
    setLoading(true);
    try {
      const res = await resetConversation(userName, userEmail);
      setMessages([{ role: "assistant", content: res.reply }]);
    } catch {
      setMessages([{
        role: "assistant",
        content: "Couldn't reset. Please try again.",
      }]);
    } finally {
      setLoading(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  return (
    <div className="chat-container">
      <header className="chat-header">
        <div className="header-left">
          <h1><img src="/favicon.png" alt="" className="header-icon" /> Find Your People</h1>
          <span className="user-badge">{userName}</span>
        </div>
        <div className="header-actions">
          <DarkModeToggle />
          {onAdmin && (
            <button className="btn-secondary" onClick={onAdmin}>
              ⚙️ Admin
            </button>
          )}
          <button className="btn-secondary" onClick={handleReset} disabled={loading}>
            ↻ Restart
          </button>
          <button className="btn-secondary" onClick={onLogout}>
            Sign out
          </button>
        </div>
      </header>

      <div className="messages-area" aria-live="polite" aria-relevant="additions">
        {messages.map((msg, i) => (
          <div key={i} className={`message ${msg.role}`}>
            <div className="message-bubble">
              {msg.role === "assistant" ? (
                <ReactMarkdown>{msg.content}</ReactMarkdown>
              ) : (
                msg.content
              )}
            </div>
          </div>
        ))}
        {loading && (
          <div className="message assistant">
            <div className="message-bubble typing">
              <span className="dot" />
              <span className="dot" />
              <span className="dot" />
            </div>
          </div>
        )}
        <div ref={messagesEndRef} />
      </div>

      <div className="input-area">
        <textarea
          ref={inputRef}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="Type your message..."
          rows={1}
          disabled={loading}
        />
        <button className="btn-send" onClick={handleSend} disabled={!input.trim() || loading} aria-label="Send message">
          ➤
        </button>
      </div>
    </div>
  );
}
