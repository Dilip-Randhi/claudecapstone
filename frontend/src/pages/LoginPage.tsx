import { useState, type FormEvent } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { ApiError } from "../api/client";
import { USE_MOCKS } from "../api";
import { useAuth } from "../state/auth";

export function LoginPage() {
  const { user, login } = useAuth();
  const nav = useNavigate();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (user) return <Navigate to="/" replace />;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(username, password);
      nav("/");
    } catch (err) {
      setError(err instanceof ApiError ? (err.problem.detail ?? err.problem.title) : "Sign-in failed");
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="login">
      <h1>POS Feed Reconciliation</h1>
      <form onSubmit={(e) => void submit(e)} aria-label="Sign in" className="form">
        <label>
          Username
          <input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" required />
        </label>
        <label>
          Password
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
        </label>
        <button type="submit" disabled={busy}>
          {busy ? "Signing in…" : "Sign in"}
        </button>
        {error ? (
          <p role="alert" className="error-text">
            ✗ {error}
          </p>
        ) : null}
      </form>
      {USE_MOCKS ? <p className="muted">Mock data mode: any password works; a username containing "admin" or "approver" selects that role.</p> : null}
    </main>
  );
}
