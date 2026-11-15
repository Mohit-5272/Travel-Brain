import { useState } from "react";

export function SettingsModal({ config, onSave, onReset, onClose }) {
  const [saving, setSaving] = useState(false);
  const [errors, setErrors] = useState({});
  const [values, setValues] = useState({});
  const [visibility, setVisibility] = useState({});

  const credentials = config?.credentials || {};

  const FIELD_MAP = {
    GROQ_API_KEY: "groq_api_key",
    DATABASE_URL: "database_url",
  };

  async function handleSave() {
    const payload = {};
    let anything = false;

    Object.entries(FIELD_MAP).forEach(([name, field]) => {
      const val = (values[name] || "").trim();
      if (val) {
        payload[field] = val;
        anything = true;
      }
    });

    if (!anything) return;

    setSaving(true);
    setErrors({});
    try {
      const result = await onSave(payload);
      if (result?.success === false && result?.errors) {
        const mapped = {};
        Object.entries(result.errors).forEach(([field, msg]) => {
          const name = Object.entries(FIELD_MAP).find(([, f]) => f === field)?.[0];
          if (name) mapped[name] = msg;
        });
        setErrors(mapped);
      } else {
        setValues({});
      }
    } catch {
      // handled upstream
    } finally {
      setSaving(false);
    }
  }

  async function handleReset() {
    setSaving(true);
    try {
      await onReset();
      setValues({});
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <div className="modal-scrim" onClick={onClose} />
      <div className="modal" role="dialog" aria-modal="true">
        <div className="modal-head">
          <div className="modal-heading">
            <h2>Settings</h2>
            <p>Keys you enter here stay in server memory for this browser session only — they are never written to disk.</p>
          </div>
          <button className="icon-btn" type="button" aria-label="Close settings" onClick={onClose}>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
              <path d="M18 6 6 18M6 6l12 12" />
            </svg>
          </button>
        </div>

        <div className="modal-body">
          {Object.entries(credentials).map(([name, info]) => (
            <div className="cred" key={name}>
              <div className="cred-head">
                <label className="cred-label">{info.label}</label>
                <span className={`badge badge-${info.source || "missing"}`}>
                  {info.source === "env" ? "From server .env"
                    : info.source === "session" ? "Set for this session"
                    : "Not configured"}
                </span>
              </div>
              <p className="cred-hint">{info.hint}</p>
              <div className="cred-field">
                <input
                  className="cred-input"
                  type={visibility[name] ? "text" : "password"}
                  placeholder={info.configured ? "•••••••• (leave blank to keep)" : info.placeholder}
                  autoComplete="off"
                  spellCheck={false}
                  value={values[name] || ""}
                  onChange={(e) => setValues((v) => ({ ...v, [name]: e.target.value }))}
                />
                <button
                  className="icon-btn sm"
                  type="button"
                  title="Show / hide"
                  onClick={() => setVisibility((v) => ({ ...v, [name]: !v[name] }))}
                >
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7-10-7-10-7Z" />
                  </svg>
                </button>
              </div>
              {errors[name] && <p className="cred-error">{errors[name]}</p>}
            </div>
          ))}
        </div>

        <div className="modal-foot">
          <button className="btn btn-ghost btn-sm" type="button" onClick={handleReset} disabled={saving}>
            Use server .env
          </button>
          <button className={`btn btn-primary btn-sm${saving ? " is-busy" : ""}`} type="button" onClick={handleSave} disabled={saving}>
            <span className="btn-label">Save for this session</span>
            <span className="spinner" aria-hidden="true" />
          </button>
        </div>
      </div>
    </>
  );
}
