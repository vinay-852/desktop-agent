// Models · Providers, Prices & Default. attachments/TRANSCRIPT.md section 05.
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { request, ApiFailure } from "../lib/api";
import { ReadStateView } from "../components/states/ReadStateView";
import { useWrite } from "../lib/queries";
import { Icon } from "../components/Icon";
import type { ModelsResponse } from "../lib/types";

export function ModelsScreen() {
  const [failure, setFailure] = useState<ApiFailure | null>(null);
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState({
    name: "",
    provider: "groq",
    model_id: "",
    base_url: "https://api.groq.com/openai/v1",
  });

  const models = useQuery({
    queryKey: ["models"],
    queryFn: () => request<ModelsResponse>("/models"),
  });

  const setDefault = useWrite<{ model: string }, unknown>({
    path: () => "/default-model",
    method: "POST",
    body: (input) => ({ model: input.model }),
    invalidate: () => [["models"]],
    retries: 0,
  });

  const data = models.data;
  const state = models.isPending || !data
    ? models.isError
      ? ({ status: "error", error: { code: "error", message: "Could not load models." } } as const)
      : ({ status: "loading" } as const)
    : data.items.length === 0
      ? ({ status: "empty" } as const)
      : ({ status: "ready", data } as const as { status: "ready"; data: ModelsResponse });

  const choose = async (name: string) => {
    setFailure(null);
    try {
      await request("/default-model", { method: "POST", body: { model: name } });
      await models.refetch();
    } catch (error) {
      if (error instanceof ApiFailure) setFailure(error);
    }
  };

  return (
    <section className="models">
      <header className="page-head">
        <div>
          <h2>Models</h2>
          <p className="muted">Providers, prices and the default model.</p>
        </div>
      </header>

      {adding ? (
        <form
          className="card"
          onSubmit={(event) => {
            event.preventDefault();
            void request("/models", {
              method: "POST",
              body: {
                name: form.name.trim(),
                provider: form.provider,
                model_id: form.model_id.trim(),
                base_url: form.base_url.trim(),
                input_price: 0,
                output_price: 0,
                context_window: 131072,
                strength: 2,
                enabled: true,
              },
            }).then(() => {
              setAdding(false);
              void models.refetch();
            });
          }}
        >
          <label htmlFor="m-name">Name</label>
          <input id="m-name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          <label htmlFor="m-provider">Provider</label>
          <select id="m-provider" value={form.provider} onChange={(e) => setForm({ ...form, provider: e.target.value })}>
            {["groq", "openai", "anthropic", "google", "openrouter", "ollama", "local"].map((p) => (
              <option key={p} value={p}>{p}</option>
            ))}
          </select>
          <label htmlFor="m-model">Model id</label>
          <input id="m-model" value={form.model_id} onChange={(e) => setForm({ ...form, model_id: e.target.value })} />
          <label htmlFor="m-url">Base URL</label>
          <input id="m-url" value={form.base_url} onChange={(e) => setForm({ ...form, base_url: e.target.value })} />
          <div className="editor-actions">
            <button type="button" className="btn" onClick={() => setAdding(false)}>Cancel</button>
            <button type="submit" className="btn btn-primary" disabled={!form.name.trim() || !form.model_id.trim()}>
              Add model
            </button>
          </div>
        </form>
      ) : null}

      <ReadStateView
        state={state}
        errorTitle="Could not load models"
        onRetry={() => void models.refetch()}
        empty={{
          title: "No models configured",
          hint: "Add a provider model and set it as the default. Groq, OpenAI and Anthropic are supported.",
          action: (
            <button type="button" className="btn btn-primary" onClick={() => setAdding(true)}>
              <Icon name="plus" size="sm" /> Add a model
            </button>
          ),
        }}
      >
        {(page) => (
          <>
            <table className="table">
              <thead>
                <tr>
                  <th scope="col">Provider</th>
                  <th scope="col">Model</th>
                  <th scope="col">Input / 1M</th>
                  <th scope="col">Output / 1M</th>
                  <th scope="col">Context</th>
                  <th scope="col">Role</th>
                  <th scope="col">Status</th>
                </tr>
              </thead>
              <tbody>
                {page.items.map((model) => {
                  const isDefault = page.default === model.name;
                  const isFallback = page.fallbacks.includes(model.name);
                  return (
                    <tr key={model.name}>
                      <td className="muted">{model.provider}</td>
                      <th scope="row">{model.name}</th>
                      <td>${model.input_price.toFixed(2)}</td>
                      <td>${model.output_price.toFixed(2)}</td>
                      <td className="muted">{Math.round(model.context_window / 1000)}k</td>
                      <td>
                        {isDefault ? (
                          <span className="badge badge-ok"><span aria-hidden="true">●</span> Default</span>
                        ) : isFallback ? (
                          <span className="badge badge-p3"><span aria-hidden="true">●</span> Fallback</span>
                        ) : !model.enabled || !model.key_configured ? (
                          <span className="muted">
                            {model.enabled ? "Needs a key" : "Disabled — cannot be default"}
                          </span>
                        ) : (
                          <button type="button" className="link" onClick={() => void choose(model.name)}>
                            Make default
                          </button>
                        )}
                      </td>
                      <td>
                        <span className={`badge ${model.enabled && model.key_configured ? "badge-ok" : "badge-p2"}`}>
                          <span aria-hidden="true">●</span>{" "}
                          {!model.enabled ? "Disabled" : model.key_configured ? "Available" : "No key"}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>

            <section className="fallback-order">
              <h3>Fallback order</h3>
              <ol>
                {page.fallbacks.length === 0 ? (
                  <li className="muted">No fallbacks configured.</li>
                ) : (
                  page.fallbacks.map((name) => <li key={name}>{name}</li>)
                )}
              </ol>
            </section>

            {failure ? (
              <div className="panel-bad" role="alert">
                <p>
                  <strong>Cannot make that model the default</strong>
                </p>
                <p className="muted">{failure.message}</p>
                <button type="button" className="btn" onClick={() => setFailure(null)}>
                  Close
                </button>
              </div>
            ) : null}

            {setDefault.state.phase === "failed" ? (
              <p className="field-error" role="alert">
                {setDefault.state.error.message}
              </p>
            ) : null}
          </>
        )}
      </ReadStateView>
    </section>
  );
}
