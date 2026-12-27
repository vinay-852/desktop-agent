// Safety · Approval & Dry Run. attachments/TRANSCRIPT.md section 08.
//
// The dialog opens focused on the safe action (Deny), and an approval that is
// missed or expires counts as a refusal. Dry run shows the same list without
// doing anything.
import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { request } from "../lib/api";
import { Icon } from "../components/Icon";
import { ReadStateView } from "../components/states/ReadStateView";
import { dryRunStore, useDryRun } from "../app/dryrun";
import type { Approval } from "../lib/types";

const EXPIRY_SECONDS = 5 * 60;

function remaining(createdAt: string): number {
  const elapsed = (Date.now() - new Date(createdAt).getTime()) / 1000;
  return Math.max(0, Math.round(EXPIRY_SECONDS - elapsed));
}

function clock(seconds: number): string {
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

export function ApprovalsScreen({ onNavigate }: { onNavigate?: (to: "rules") => void } = {}) {
  const dryRun = useDryRun();
  const [open, setOpen] = useState<Approval | null>(null);

  const approvals = useQuery({
    queryKey: ["approvals"],
    queryFn: () => request<{ items: Approval[]; count: number }>("/approvals"),
    refetchInterval: 5000,
  });

  const data = approvals.data;
  const state = approvals.isPending || !data
    ? approvals.isError
      ? ({ status: "error", error: { code: "error", message: "Could not load approvals." } } as const)
      : ({ status: "loading" } as const)
    : data.items.length === 0
      ? ({ status: "empty" } as const)
      : ({ status: "ready", data } as const as { status: "ready"; data: { items: Approval[]; count: number } });

  return (
    <section className="approvals">
      <header className="page-head">
        <div>
          <h2>Approvals</h2>
          <p className="muted">Actions that wait for you. A missed approval counts as Deny.</p>
        </div>
        <label className="field-inline">
          <input
            type="checkbox"
            checked={dryRun}
            onChange={(event) => dryRunStore.set(event.target.checked)}
          />
          Dry run
        </label>
      </header>

      <ReadStateView
        state={state}
        errorTitle="Could not load approvals"
        onRetry={() => void approvals.refetch()}
        empty={{
          title: "Nothing waiting",
          hint: "Actions that need your approval appear here. Review the rules to see what will ask.",
          action: (
            <button type="button" className="btn" onClick={() => onNavigate?.("rules")}>
              <Icon name="sliders-horizontal" size="sm" /> Review rules
            </button>
          ),
        }}
      >
        {(page) => (
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Assistant</th>
                <th scope="col">Action</th>
                <th scope="col">Why</th>
                <th scope="col">Expires</th>
                <th scope="col">Review</th>
              </tr>
            </thead>
            <tbody>
              {page.items.map((approval) => (
                <tr key={approval.id}>
                  <th scope="row">{approval.assistant}</th>
                  <td>{approval.action}</td>
                  <td className="muted">{approval.reason}</td>
                  <td>
                    <Countdown createdAt={approval.created_at} />
                  </td>
                  <td>
                    <button type="button" className="btn" onClick={() => setOpen(approval)}>
                      Review
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </ReadStateView>

      {open ? (
        <ApprovalDialog
          approval={open}
          dryRun={dryRun}
          onClose={() => setOpen(null)}
          onDecided={() => {
            setOpen(null);
            void approvals.refetch();
          }}
        />
      ) : null}
    </section>
  );
}

function Countdown({ createdAt }: { createdAt: string }) {
  const [seconds, setSeconds] = useState(() => remaining(createdAt));
  useEffect(() => {
    const timer = setInterval(() => setSeconds(remaining(createdAt)), 1000);
    return () => clearInterval(timer);
  }, [createdAt]);
  // The visible value updates every second, but it is announced only on expiry.
  return (
    <span className="muted">
      {seconds === 0 ? (
        <span role="alert">Expired · counted as Deny</span>
      ) : (
        <>
          <span aria-hidden="true">in {clock(seconds)}</span>
          <span className="visually-hidden">expires in {clock(seconds)}</span>
        </>
      )}
    </span>
  );
}

function ApprovalDialog({
  approval,
  dryRun,
  onClose,
  onDecided,
}: {
  approval: Approval;
  dryRun: boolean;
  onClose: () => void;
  onDecided: () => void;
}) {
  const denyRef = useRef<HTMLButtonElement>(null);
  const dialogRef = useRef<HTMLDivElement>(null);

  // The safe action takes focus when the dialog opens.
  useEffect(() => {
    denyRef.current?.focus();
  }, []);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  const decide = async (decision: "approve" | "reject") => {
    await request(`/approvals/${approval.id}/${decision}`, { method: "POST" });
    onDecided();
  };

  return (
    <div className="modal-backdrop">
      <div
        className="modal"
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="approval-title"
        aria-describedby="approval-why"
        ref={dialogRef}
      >
        <h3 id="approval-title">
          <span aria-hidden="true">⚠</span> {approval.assistant} wants to {approval.action}
        </h3>
        <p id="approval-why" className="muted">
          {approval.reason}
        </p>

        <dl className="approval-args">
          {Object.entries(approval.args).map(([key, value]) => (
            <div key={key}>
              <dt>{key}</dt>
              <dd>{typeof value === "string" ? value : JSON.stringify(value)}</dd>
            </div>
          ))}
        </dl>

        <p className="muted">
          <Countdown createdAt={approval.created_at} />
        </p>

        {dryRun ? (
          <div className="banner banner-purple" role="status">
            <span>
              <span aria-hidden="true">👁</span> Dry run. Nothing will be changed. This action would
              read <strong>Would do</strong>.
            </span>
          </div>
        ) : null}

        <div className="modal-actions">
          <button type="button" className="btn" ref={denyRef} onClick={() => void decide("reject")}>
            Deny
          </button>
          <button type="button" className="btn btn-primary" onClick={() => void decide("approve")}>
            {dryRun ? "Preview as a dry run" : "Approve this time"}
          </button>
        </div>
      </div>
    </div>
  );
}
