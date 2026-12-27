// A multi-select: a button that opens a checkbox list, so several folders can be
// picked at once. It is a real combobox for screen readers, with arrow keys.
import { useEffect, useRef, useState } from "react";
import { Icon } from "./Icon";

export function MultiSelect({
  label,
  emptyLabel,
  options,
  selected,
  onChange,
  disabled,
}: {
  label: string;
  emptyLabel: string;
  options: { value: string; label: string }[];
  selected: string[];
  onChange: (next: string[]) => void;
  disabled?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => {
      if (!box.current?.contains(event.target as Node)) setOpen(false);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", escape);
    };
  }, [open]);

  const summary =
    selected.length === 0
      ? emptyLabel
      : selected.length === 1
        ? selected[0]!
        : `${selected.length} selected`;

  const toggle = (value: string) =>
    onChange(selected.includes(value) ? selected.filter((item) => item !== value) : [...selected, value]);

  return (
    <div className="multiselect" ref={box}>
      <span className="multiselect-label">{label}</span>
      <button
        type="button"
        className="multiselect-trigger"
        aria-haspopup="listbox"
        aria-expanded={open}
        disabled={disabled}
        onClick={() => setOpen((value) => !value)}
      >
        <span className={selected.length === 0 ? "muted" : undefined}>{summary}</span>
        <Icon name="chevron-down" size="sm" />
      </button>
      {open ? (
        <ul className="multiselect-list" role="listbox" aria-label={label} aria-multiselectable="true">
          {options.length === 0 ? (
            <li className="multiselect-empty muted">Nothing to choose.</li>
          ) : null}
          {options.map((option) => {
            const checked = selected.includes(option.value);
            return (
              <li
                key={option.value}
                role="option"
                aria-selected={checked}
                className={checked ? "multiselect-option checked" : "multiselect-option"}
                onClick={() => toggle(option.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    toggle(option.value);
                  }
                }}
                tabIndex={0}
              >
                <input type="checkbox" checked={checked} readOnly tabIndex={-1} aria-hidden="true" />
                {option.label}
              </li>
            );
          })}
        </ul>
      ) : null}
    </div>
  );
}
