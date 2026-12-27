// Event Editor · Repeats & Date Phrases.
//
// react-hook-form owns the field state and zod owns the rules, so the form checks
// input before sending, as the design requires, and shows the error at the field.
import { useEffect } from "react";
import { useForm, useWatch } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { format } from "date-fns";
import { parseWhen } from "../lib/nlp";
import { SaveStatus } from "../components/write/SaveStatus";
import { Icon } from "../components/Icon";
import { useWrite } from "../lib/queries";
import type { Recurrence } from "../lib/types";

const schema = z.object({
  title: z.string().trim().min(1, "Give the event a title.").max(200, "Keep the title under 200 characters."),
  when: z
    .string()
    .trim()
    .min(1, "Say when it happens, for example “every wednesday 3pm”.")
    .refine((value) => parseWhen(value) !== null, "Could not read that date. Try “every wednesday 3pm”."),
  minutes: z.coerce.number().int().min(5, "At least 5 minutes.").max(24 * 60, "At most a day."),
  location: z.string().trim().max(200).optional(),
});
type Values = z.input<typeof schema>;

type CreateInput = {
  title: string;
  starts_at: string;
  ends_at: string;
  location: string;
  recurrence: Recurrence | null;
};

export function EventEditor({
  onCreated,
  onCancel,
  initialStart,
}: {
  onCreated?: () => void;
  onCancel?: () => void;
  /** A date picked on the calendar, so the phrase field starts filled in. */
  initialStart?: Date;
}) {
  const {
    register,
    handleSubmit,
    control,
    formState: { errors, isValid },
  } = useForm<Values>({
    resolver: zodResolver(schema),
    mode: "onChange",
    defaultValues: {
      title: "",
      when: initialStart ? format(initialStart, "EEEE d MMMM 'at' HH:mm") : "",
      minutes: 60,
      location: "",
    },
  });

  const when = useWatch({ control, name: "when" }) ?? "";
  const parsed = parseWhen(when);

  const create = useWrite<CreateInput, unknown>({
    path: () => "/calendar",
    method: "POST",
    body: (input) => input,
    invalidate: () => [["calendar"]],
  });

  // Close only after the backend has accepted the event.
  useEffect(() => {
    if (create.state.phase === "saved") onCreated?.();
  }, [create.state.phase, onCreated]);

  const submit = handleSubmit((values) => {
    const result = parseWhen(values.when);
    if (!result) return;
    const end = new Date(result.start.getTime() + Number(values.minutes) * 60_000);
    void create.run({
      title: values.title.trim(),
      starts_at: result.start.toISOString(),
      ends_at: end.toISOString(),
      location: values.location?.trim() ?? "",
      recurrence: result.freq
        ? {
            freq: result.freq,
            interval: result.interval,
            byweekday: result.byweekday ?? undefined,
            timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
          }
        : null,
    });
  });

  return (
    <form className="editor event-editor" onSubmit={submit} noValidate aria-label="New event">
      <div className="editor-head">
        <h3>New event</h3>
        {onCancel ? (
          <button type="button" className="btn btn-ghost" onClick={onCancel} aria-label="Close">
            <Icon name="x" size="sm" />
          </button>
        ) : null}
      </div>

      <label htmlFor="event-title">Title *</label>
      <input
        id="event-title"
        autoFocus
        aria-invalid={Boolean(errors.title)}
        aria-describedby={errors.title ? "event-title-error" : undefined}
        {...register("title")}
      />
      {errors.title ? (
        <p id="event-title-error" className="field-error" role="alert">
          {errors.title.message}
        </p>
      ) : null}

      <label htmlFor="event-when">When (type it in words)</label>
      <input
        id="event-when"
        placeholder="every wednesday 3pm"
        aria-invalid={Boolean(errors.when)}
        aria-describedby="event-when-help"
        {...register("when")}
      />

      <div id="event-when-help">
        {parsed ? (
          <p className="understood" role="status">
            <span aria-hidden="true">✦</span> Understood as: <strong>{parsed.echo}</strong>
          </p>
        ) : errors.when ? (
          <p className="field-error" role="alert">
            {errors.when.message}
          </p>
        ) : null}
      </div>

      <div className="field-row">
        <span>
          <label htmlFor="event-minutes">Length (minutes)</label>
          <input
            id="event-minutes"
            type="number"
            min={5}
            step={5}
            aria-invalid={Boolean(errors.minutes)}
            {...register("minutes")}
          />
          {errors.minutes ? (
            <p className="field-error" role="alert">
              {errors.minutes.message}
            </p>
          ) : null}
        </span>
        <span>
          <label htmlFor="event-location">Location</label>
          <input id="event-location" {...register("location")} />
        </span>
      </div>

      {parsed?.freq ? (
        <p className="hint">
          <Icon name="info" size="sm" /> This repeats. Editing it later asks whether to change only
          one event, this and the following, or all of them.
        </p>
      ) : null}

      <SaveStatus state={create.state} />

      <div className="editor-actions">
        {onCancel ? (
          <button type="button" className="btn" onClick={onCancel}>
            Cancel
          </button>
        ) : null}
        <button type="submit" className="btn btn-primary" disabled={!isValid}>
          Save event
        </button>
      </div>
    </form>
  );
}
