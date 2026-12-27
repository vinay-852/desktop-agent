// The one renderer for the six read states. A screen may not render its own
// spinner or empty message; it renders this with its own copy.
//
// Six states, from attachments/TRANSCRIPT.md "List States · Loading, Empty,
// Error, Offline".

import type { ReactNode } from "react";
import type { ReadState } from "../../lib/state";
import { Illustration, type IllustrationName } from "../Illustration";
import { Icon } from "../Icon";

type Props<T> = {
  state: ReadState<T>;
  children: (data: T) => ReactNode;
  empty: {
    title: string;
    hint?: string;
    action?: ReactNode;
    illustration?: IllustrationName;
  };
  errorTitle: string;
  onRetry?: () => void;
  skeletonRows?: number;
};

function SkeletonRows({ count }: { count: number }) {
  return (
    <div className="skeleton" role="status" aria-busy="true" aria-label="Loading">
      {Array.from({ length: count }, (_, i) => (
        <div className="skeleton-row" key={i} />
      ))}
    </div>
  );
}

function Panel({
  illustration,
  title,
  hint,
  action,
}: {
  illustration: IllustrationName;
  title: string;
  hint?: string;
  action?: ReactNode;
}) {
  return (
    <div className="state-panel">
      <Illustration name={illustration} />
      <p className="state-title">{title}</p>
      {hint ? <p className="state-hint">{hint}</p> : null}
      {action ? <div className="state-action">{action}</div> : null}
    </div>
  );
}

export function ReadStateView<T>({
  state,
  children,
  empty,
  errorTitle,
  onRetry,
  skeletonRows = 4,
}: Props<T>) {
  switch (state.status) {
    case "loading":
      return <SkeletonRows count={skeletonRows} />;

    case "ready":
      return <>{children(state.data)}</>;

    case "empty":
      return (
        <Panel illustration={empty.illustration ?? "ill-empty-list"} title={empty.title} hint={empty.hint} action={empty.action} />
      );

    case "noResults":
      return (
        <Panel
          illustration="ill-empty-search"
          title={`No matches for “${state.query}”`}
          hint="Try fewer words or remove a filter."
          action={
            onRetry ? (
              <button type="button" className="btn" onClick={onRetry}>
                Clear filters
              </button>
            ) : null
          }
        />
      );

    case "error":
      return (
        <Panel
          illustration="ill-error"
          title={errorTitle}
          hint={`The backend said: ${state.error.message}`}
          action={
            onRetry ? (
              <button type="button" className="btn" onClick={onRetry}>
                <Icon name="refresh-cw" size="sm" /> Try again
              </button>
            ) : null
          }
        />
      );

    case "offline":
      return (
        <>
          <div className="banner banner-rose" role="alert">
            <span>Backend not reachable.</span>
            <span className="muted">
              Showing the last list from {new Date(state.lastGoodAt).toLocaleTimeString()}. Changes
              cannot be saved.
            </span>
            {onRetry ? (
              <button type="button" className="btn btn-ghost" onClick={onRetry}>
                <Icon name="refresh-cw" size="sm" /> Retry now
              </button>
            ) : null}
          </div>
          {state.data ? <>{children(state.data)}</> : null}
        </>
      );

    case "stale":
      return (
        <>
          <div className="banner banner-purple" role="status">
            <span>Out of date. Changed elsewhere.</span>
            {onRetry ? (
              <button type="button" className="btn btn-ghost" onClick={onRetry}>
                Refresh
              </button>
            ) : null}
          </div>
          {children(state.data)}
        </>
      );
  }
}
