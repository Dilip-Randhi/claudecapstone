import { useId } from "react";

/** A small "i" button with a definition popover (hover and keyboard focus show it; Escape-free, CSS driven). */
export function InfoTip({ text, label }: { text: string; label: string }) {
  const id = useId();
  return (
    <span className="infotip">
      <button type="button" className="infotip-btn" aria-label={`About ${label}`} aria-describedby={id}>
        i
      </button>
      <span role="tooltip" id={id} className="infotip-pop">
        {text}
      </span>
    </span>
  );
}
