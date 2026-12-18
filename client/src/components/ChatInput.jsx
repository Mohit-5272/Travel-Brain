import { useState, useRef, useEffect } from "react";
import { TripBuilder } from "./TripBuilder.jsx";

export function ChatInput({ onSend, disabled }) {
  const [value, setValue] = useState("");
  const [showBuilder, setShowBuilder] = useState(false);
  const textareaRef = useRef(null);

  function autosize() {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = Math.min(el.scrollHeight, 200) + "px";
  }

  useEffect(() => { autosize(); }, [value]);

  function handleSubmit(e) {
    e.preventDefault();
    if (!value.trim() || disabled) return;
    onSend(value.trim());
    setValue("");
  }

  function handleKeyDown(e) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSubmit(e);
    }
  }

  function handleBuilderApply(sentence) {
    setValue(sentence);
    setShowBuilder(false);
    textareaRef.current?.focus();
  }

  return (
    <div className="composer-wrap">
      {showBuilder && (
        <TripBuilder
          onApply={handleBuilderApply}
          onClose={() => setShowBuilder(false)}
        />
      )}

      <form className="composer" autoComplete="off" onSubmit={handleSubmit}>
        <button
          type="button"
          className={`icon-btn composer-tool${showBuilder ? " is-on" : ""}`}
          aria-label="Open trip builder"
          title="Trip builder"
          onClick={() => setShowBuilder(!showBuilder)}
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round">
            <path d="M4 6h16M4 12h10M4 18h6" />
            <circle cx="18" cy="12" r="2" />
            <circle cx="14" cy="18" r="2" />
          </svg>
        </button>

        <textarea
          ref={textareaRef}
          rows="1"
          placeholder="Where are you flying from and to? Include your flight date and number of adults."
          aria-label="Describe your trip"
          value={value}
          disabled={disabled}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={handleKeyDown}
        />

        <button
          type="submit"
          className={`btn btn-primary send-btn${disabled ? " is-busy" : ""}`}
          aria-label="Plan trip"
          disabled={disabled}
        >
          <svg className="ico-send" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d="m22 2-7 20-4-9-9-4 20-7Z" />
          </svg>
          <span className="spinner" aria-hidden="true" />
        </button>
      </form>
    </div>
  );
}
