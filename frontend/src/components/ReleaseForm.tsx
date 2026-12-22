import { useState, type FormEvent } from "react";
import { ApiError } from "../api/client";
import { useAuth } from "../state/auth";
import type { ReleaseAction } from "../types/api";

export const MIN_NOTE = 20;
const LABEL: Record<ReleaseAction, string> = {
  ACCEPT_INCOMING: "Accept incoming (replace existing rows)",
  KEEP_EXISTING: "Keep existing (ignore incoming rows)",
  OVERRIDE_PUBLISH: "Override publish (badged as override)",
};

export function ReleaseForm({
  actions,
  onSubmit,
}: {
  actions: ReleaseAction[];
  onSubmit: (action: ReleaseAction, note: string) => Promise<void>;
}) {
  const { hasRole } = useAuth();
  const [action, setAction] = useState<ReleaseAction | "">("");
  const [note, setNote] = useState("");
  const [touched, setTouched] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (!hasRole("approver")) {
    return <p className="muted">Release requires the approver role. You can view this case but not release it.</p>;
  }
  if (actions.length === 0) return <p className="muted">No release action is available for this case.</p>;

  const noteLen = note.trim().length;
  const noteOk = noteLen >= MIN_NOTE;
  const showErr = touched && !noteOk;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setTouched(true);
    if (!action || !noteOk) return;
    setBusy(true);
    setError(null);
    try {
      await onSubmit(action, note.trim());
      setResult("Release requested. The pipeline will re-evaluate the store-day.");
    } catch (err) {
      setError(err instanceof ApiError ? (err.problem.detail ?? err.problem.title) : "Release failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={(e) => void submit(e)} aria-label="Release form" className="form">
      <label>
        Action
        <select value={action} onChange={(e) => setAction(e.target.value as ReleaseAction | "")} required>
          <option value="">Choose…</option>
          {actions.map((a) => (
            <option key={a} value={a}>
              {LABEL[a]}
            </option>
          ))}
        </select>
      </label>
      <label>
        Note (at least {MIN_NOTE} characters)
        <textarea value={note} onChange={(e) => setNote(e.target.value)} onBlur={() => setTouched(true)} rows={3} aria-invalid={showErr} aria-describedby="note-help" />
      </label>
      <p id="note-help" className={showErr ? "error-text" : "muted"} role={showErr ? "alert" : undefined}>
        {showErr ? `✗ Note must be at least ${MIN_NOTE} characters (${noteLen} so far).` : `${noteLen} / ${MIN_NOTE} characters`}
      </p>
      {action === "OVERRIDE_PUBLISH" ? <p className="warn-text">⚠ Override publishes figures although checks failed. It is audited and badged.</p> : null}
      <button type="submit" disabled={busy || !action} aria-describedby="release-why">
        {busy ? "Submitting…" : "Release store-day"}
      </button>
      <span id="release-why" className="field-hint">
        {!action ? "Choose an action to enable release." : !noteOk ? `Add a note of at least ${MIN_NOTE} characters: it is audited with your name.` : "Ready: this is recorded in the audit log."}
      </span>
      {error ? <p role="alert" className="error-text">✗ {error}</p> : null}
      {result ? <p role="status" className="ok-text">✓ {result}</p> : null}
    </form>
  );
}
