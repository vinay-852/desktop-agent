// Settings is a table whose editable cells are fields. Each row states where its
// value came from and whether a change applies now or needs a restart.
// attachments/TRANSCRIPT.md "Settings".
import { useState } from "react";
import { useTheme } from "../app/theme";

type SettingRow = {
  key: string;
  label: string;
  value: string;
  source: "env" | "file" | "command line" | "built-in";
  applies: "now" | "restart";
  validate?: (value: string) => string | null;
};

const ROWS: SettingRow[] = [
  { key: "request_timeout_s", label: "Request time-out (seconds)", value: "30", source: "env", applies: "now" },
  { key: "log_level", label: "Log level", value: "info", source: "file", applies: "now" },
  { key: "daily_briefing", label: "Daily briefing time", value: "07:30", source: "file", applies: "now" },
  {
    key: "max_parallel_jobs",
    label: "Max parallel background jobs",
    value: "2",
    source: "file",
    applies: "restart",
    validate: (v) => {
      const n = Number(v);
      if (!/^\d+$/.test(v) || n < 1 || n > 16) return "Enter a whole number between 1 and 16";
      return null;
    },
  },
  { key: "api_port", label: "API port", value: "8765", source: "env", applies: "restart" },
  { key: "data_dir", label: "Data folder", value: "~/.local/share/desktop-assistant", source: "file", applies: "restart" },
];

export function SettingsScreen() {
  const { theme, setTheme } = useTheme();
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [errors, setErrors] = useState<Record<string, string | null>>({});
  const [notice, setNotice] = useState<"saved" | "unsupported" | null>(null);

  const valueOf = (row: SettingRow) => draft[row.key] ?? row.value;

  return (
    <section className="settings">
      <header className="page-head">
        <div>
          <h2>Settings</h2>
          <p className="muted">
            Change what is safe while Lumi is running. Settings that need a restart say so.
          </p>
        </div>
        <div className="page-actions">
          <button type="button" className="btn" onClick={() => { setDraft({}); setErrors({}); }}>
            Discard
          </button>
          <button type="button" className="btn btn-primary" onClick={() => setNotice("saved")}>
            Save changes
          </button>
        </div>
      </header>

      {notice === "saved" ? (
        <div className="banner banner-amber" role="status">
          <span>
            <span aria-hidden="true">⚠</span> Settings are read from the environment and the config
            file, so a change here is not written back. Edit <code>.env</code> or{" "}
            <code>config/config.toml</code> and restart.
          </span>
        </div>
      ) : null}

      <table className="table settings-table">
        <thead>
          <tr>
            <th scope="col">Setting</th>
            <th scope="col">Value</th>
            <th scope="col">Comes from</th>
            <th scope="col">When it applies</th>
          </tr>
        </thead>
        <tbody>
          {ROWS.map((row) => {
            const error = errors[row.key] ?? null;
            return (
              <tr key={row.key}>
                <th scope="row">{row.label}</th>
                <td>
                  <input
                    aria-label={row.label}
                    aria-invalid={error ? true : undefined}
                    aria-describedby={error ? `${row.key}-error` : undefined}
                    value={valueOf(row)}
                    onChange={(event) => {
                      const next = event.target.value;
                      setDraft((d) => ({ ...d, [row.key]: next }));
                      setErrors((e) => ({ ...e, [row.key]: row.validate ? row.validate(next) : null }));
                    }}
                  />
                  {error ? (
                    <p className="field-error" id={`${row.key}-error`}>
                      {error}
                    </p>
                  ) : null}
                </td>
                <td className="muted">{row.source}</td>
                <td>
                  <span className={row.applies === "now" ? "badge badge-ok" : "badge badge-warn"}>
                    <span aria-hidden="true">●</span>
                    {row.applies === "now" ? "Applies now" : "Needs restart"}
                  </span>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>

      <aside className="settings-aside">
        <h3>Appearance</h3>
        <div className="segmented" role="radiogroup" aria-label="Appearance">
          {(["light", "dark", "system"] as const).map((option) => (
            <button
              key={option}
              type="button"
              role="radio"
              aria-checked={theme === option}
              className={theme === option ? "segmented-item active" : "segmented-item"}
              onClick={() => setTheme(option)}
            >
              {option[0]!.toUpperCase() + option.slice(1)}
            </button>
          ))}
        </div>

        <h3>Which value wins</h3>
        <ol className="muted precedence">
          <li>Command line</li>
          <li>Environment</li>
          <li>Settings file</li>
          <li>Built-in default</li>
        </ol>
        <p className="muted">As defined by your backend.</p>
      </aside>
    </section>
  );
}
