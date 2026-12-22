import { useState, type FormEvent } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { ApiError, SESSION_EXPIRED_KEY } from "../api/client";
import { USE_MOCKS } from "../api";
import { Icon } from "../components/icons";
import { useAuth } from "../state/auth";

const FILES = [
  { name: "POS_S012_T01_20261205_01.psv", note: "received", cls: "ok" },
  { name: "POS_S012_T02_20261205_01.psv", note: "replay ignored", cls: "dup" },
  { name: "POS_S012_T03_20261205_01.psv", note: "cut short", cls: "cut" },
] as const;

/** Looping, CSS-only scene: till files flow into the trailer check and come out labelled. Decorative. */
function ReconcileScene() {
  return (
    <div className="scene" aria-hidden="true">
      <div className="scene-files">
        {FILES.map((f, i) => (
          <div key={f.name} className={`scene-file is-${f.cls}`} style={{ ["--i" as string]: i }}>
            <Icon name="layers" size={14} />
            <span className="scene-file-name">{f.name}</span>
            <span className="scene-file-note">{f.note}</span>
          </div>
        ))}
      </div>
      <div className="scene-link">
        {[0, 1, 2].map((i) => (
          <span key={i} className="packet" style={{ ["--i" as string]: i }}>
            <i />
          </span>
        ))}
      </div>
      <div className="scene-node">
        <span className="scene-ring" />
        <span className="scene-ring r2" />
        <span className="scene-core">
          <Icon name="shield" size={26} />
        </span>
        <span className="scene-node-label">Reconcile to the till&apos;s own trailer</span>
      </div>
      <div className="scene-link out">
        {[0, 1, 2].map((i) => (
          <span key={i} className="packet" style={{ ["--i" as string]: i }}>
            <i />
          </span>
        ))}
      </div>
      <div className="scene-out">
        <span className="scene-chip final" style={{ ["--i" as string]: 0 }}>
          <Icon name="final" size={14} /> Final
        </span>
        <span className="scene-chip prov" style={{ ["--i" as string]: 1 }}>
          <Icon name="provisional" size={14} /> Provisional
        </span>
        <span className="scene-chip quar" style={{ ["--i" as string]: 2 }}>
          <Icon name="quarantined" size={14} /> Quarantined
        </span>
      </div>
    </div>
  );
}

function EyeIcon({ off }: { off: boolean }) {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z" />
      <circle cx="12" cy="12" r="3" />
      {off ? <path d="M4 4l16 16" /> : null}
    </svg>
  );
}

export function LoginPage() {
  const { user, login } = useAuth();
  const nav = useNavigate();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [caps, setCaps] = useState(false);
  const [shake, setShake] = useState(0);
  const [error, setError] = useState<string | null>(() => {
    try {
      const expired = sessionStorage.getItem(SESSION_EXPIRED_KEY) === "1";
      sessionStorage.removeItem(SESSION_EXPIRED_KEY);
      return expired ? "Your session expired. Sign in again to continue." : null;
    } catch {
      return null;
    }
  });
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
      setShake((n) => n + 1);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="login-page">
      <aside className="login-hero">
        <div className="login-blob b1" aria-hidden="true" />
        <div className="login-blob b2" aria-hidden="true" />
        <div className="login-blob b3" aria-hidden="true" />
        <div className="login-brand">
          <span className="brand-mark">
            <Icon name="logo" size={24} />
          </span>
          <span>POS Feed Reconciliation</span>
        </div>
        <div className="login-pitch">
          <h2>
            Till files in.
            <br />
            <span>Trusted figures out.</span>
          </h2>
          <p>Every store-day is proved against the till&apos;s own trailer before it is published.</p>
        </div>
        <ReconcileScene />
        <ul className="login-points">
          <li>
            <Icon name="shield" size={18} /> Duplicates change nothing
          </li>
          <li>
            <Icon name="clock" size={18} /> Late files restate only what they touch
          </li>
          <li>
            <Icon name="layers" size={18} /> Every figure traces to file and line
          </li>
        </ul>
      </aside>
      <main className="login">
        <div className="login-card">
          <span className="brand-mark login-mark">
            <Icon name="logo" size={22} />
          </span>
          <h1>Welcome back</h1>
          <p className="login-sub">Sign in to the reconciliation workspace.</p>
          <form onSubmit={(e) => void submit(e)} aria-label="Sign in" className={`login-form${shake ? " shake" : ""}`} key={shake}>
            <label className="field">
              <span className="field-label">Username</span>
              <span className="field-box">
                <Icon name="user" size={18} />
                <input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" required autoFocus />
              </span>
            </label>
            <label className="field">
              <span className="field-label">Password</span>
              <span className="field-box">
                <Icon name="shield" size={18} />
                <input
                  type={show ? "text" : "password"}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  onKeyUp={(e) => setCaps(e.getModifierState("CapsLock"))}
                  autoComplete="current-password"
                  required
                />
                <button type="button" className="field-eye" onClick={() => setShow((v) => !v)} aria-label={show ? "Hide password" : "Show password"}>
                  <EyeIcon off={show} />
                </button>
              </span>
              {caps ? <span className="field-hint">Caps Lock is on</span> : null}
            </label>
            <button type="submit" className="login-submit" disabled={busy}>
              <span>{busy ? "Signing in…" : "Sign in"}</span>
              {busy ? (
                <span className="spinner" aria-hidden="true" />
              ) : (
                <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <path d="M5 12h14M13 6l6 6-6 6" />
                </svg>
              )}
            </button>
            {error ? (
              <p role="alert" className="login-error">
                <Icon name="warning" size={16} /> {error}
              </p>
            ) : null}
          </form>
          {USE_MOCKS ? <p className="login-note">Mock data mode: any username and password work.</p> : null}
          <p className="login-foot">Synthetic data only.</p>
        </div>
      </main>
    </div>
  );
}
