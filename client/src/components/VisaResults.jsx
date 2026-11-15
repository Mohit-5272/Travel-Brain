// client/src/components/VisaResults.jsx
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";

/**
 * Detects the visa status type from the LLM-generated markdown text
 * and returns a badge configuration (label + colour token).
 */
function detectVisaStatus(text = "") {
  const t = text.toLowerCase();
  if (t.includes("visa free") || t.includes("visa-free"))
    return { label: "Visa Free",             color: "green"  };
  if (t.includes("e-visa") || t.includes("evisa"))
    return { label: "e-Visa Available",      color: "yellow" };
  if (t.includes("visa on arrival"))
    return { label: "Visa on Arrival",       color: "yellow" };
  if (t.includes("embassy visa") || t.includes("visa required") || t.includes("required"))
    return { label: "Embassy Visa Required", color: "red"    };
  return   { label: "Check Requirements",   color: "grey"   };
}

const BADGE_STYLES = {
  green:  { background: "var(--success-soft, #d1fae5)", color: "var(--success-text, #065f46)", border: "1px solid var(--success-border, #6ee7b7)" },
  yellow: { background: "var(--warn-soft,    #fef9c3)", color: "var(--warn-text,    #854d0e)", border: "1px solid var(--warn-border,    #fde047)" },
  red:    { background: "var(--error-soft,   #fee2e2)", color: "var(--error-text,   #991b1b)", border: "1px solid var(--error-border,   #fca5a5)" },
  grey:   { background: "var(--surface-raised)",        color: "var(--muted)",                 border: "1px solid var(--border)"                 },
};

const STATUS_ICON = { green: "✅", yellow: "⚠️", red: "❌", grey: "ℹ️" };

export function VisaResults({ data }) {
  if (!data) return null;

  const text   = typeof data === "string" ? data : JSON.stringify(data, null, 2);
  const status = detectVisaStatus(text);

  return (
    <div className="visa-results">
      {/* ── Status badge ───────────────────────────────────────────────── */}
      <div className="visa-status-badge" style={BADGE_STYLES[status.color]}>
        <span className="visa-status-icon" aria-hidden="true">
          {STATUS_ICON[status.color]}
        </span>
        <strong>{status.label}</strong>
      </div>

      {/* ── Full structured details (LLM markdown) ─────────────────────── */}
      <div className="md visa-details">
        <Markdown remarkPlugins={[remarkGfm]}>{text}</Markdown>
      </div>

      {/* ── Disclaimer ─────────────────────────────────────────────────── */}
      <p className="visa-disclaimer">
        ⚠️ Always verify visa requirements with the official embassy or consulate
        before travel. Requirements change frequently.
      </p>
    </div>
  );
}

