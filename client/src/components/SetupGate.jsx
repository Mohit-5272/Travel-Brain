import { useState } from "react";
import { SettingsModal } from "./SettingsModal.jsx";

export function SetupGate({ config, onSave, onReset }) {
  const missing = config?.missing || [];
  const credentials = config?.credentials || {};

  const labels = missing.map((name) => credentials[name]?.label || name);

  function joinAnd(list) {
    if (list.length <= 1) return list[0] || "";
    return list.slice(0, -1).join(", ") + " and " + list[list.length - 1];
  }

  const subText = labels.length
    ? `The server has no ${joinAnd(labels)} configured, so the agents cannot run. Add ${labels.length === 1 ? "it" : "them"} below to start planning.`
    : "The server has no API keys configured, so the agents cannot run.";

  const [saving, setSaving] = useState(false);
  const [errors, setErrors] = useState({});
  const [values, setValues] = useState({});
  const [visibility, setVisibility] = useState({});

  const FIELD_MAP = {
    GROQ_API_KEY: "groq_api_key",
    DATABASE_URL: "database_url",
  };

  async function handleSave() {
    const payload = {};
    let anything = false;
    Object.entries(FIELD_MAP).forEach(([name, field]) => {
      const val = (values[name] || "").trim();
      if (val) { payload[field] = val; anything = true; }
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
    } finally { setSaving(false); }
  }

  return (
    <section className="gate">
      <span className="gate-icon" aria-hidden="true">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
          <path d="M12 9v4M12 17h.01M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z" />
        </svg>
      </span>
      <h2>No Live API</h2>
      <p className="gate-sub">{subText}</p>

      <div className="gate-creds">
        {Object.entries(credentials).map(([name, info]) => (
          <div className="cred" key={name}>
            <div className="cred-head">
              <label className="cred-label">{info.label}</label>
              <span className={`badge badge-${info.source || "missing"}`}>
                {info.source === "env" ? "From server .env" : info.source === "session" ? "Set for this session" : "Not configured"}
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
              <button className="icon-btn sm" type="button" title="Show / hide" onClick={() => setVisibility((v) => ({ ...v, [name]: !v[name] }))}>
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7-10-7-10-7Z" />
                </svg>
              </button>
            </div>
            {errors[name] && <p className="cred-error">{errors[name]}</p>}
          </div>
        ))}
      </div>

      <div className="gate-actions">
        <button className={`btn btn-primary${saving ? " is-busy" : ""}`} type="button" onClick={handleSave} disabled={saving}>
          <span className="btn-label">Connect</span>
          <span className="spinner" aria-hidden="true" />
        </button>
      </div>

      <p className="gate-foot">
        Keys entered here last for this browser session only. To configure them
        once for everyone, add them to the server&rsquo;s <code>.env</code> and restart.
      </p>
    </section>
  );
}
