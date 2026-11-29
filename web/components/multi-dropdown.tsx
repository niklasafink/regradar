"use client";

import { useEffect, useRef, useState } from "react";

export interface DropdownOption {
  id: string;
  label: string;
  count: number;
  title?: string;
}

/** Ein Knopf mit Mehrfachauswahl-Menü. Leere Auswahl heißt „Alle“. */
export function MultiDropdown({
  label, allLabel, summary, allCount, count, options, selected, onToggle, onClear, note, className = "",
}: {
  label: string;
  allLabel: string;
  /** Beschriftung, wenn mehr als ein Eintrag gewählt ist. */
  summary: (n: number) => string;
  allCount: number;
  /** Treffer der aktuellen Auswahl. */
  count: number;
  options: DropdownOption[];
  selected: string[];
  onToggle: (id: string) => void;
  onClear: () => void;
  note?: string;
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const down = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", down);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", down);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);

  const active = selected.length > 0;
  const current = !active
    ? allLabel
    : selected.length === 1
      ? options.find((o) => o.id === selected[0])?.label ?? allLabel
      : summary(selected.length);
  const item = (on: boolean) =>
    `flex w-full items-center justify-between gap-2 rounded-xl px-3 py-2 text-left text-sm transition-colors ${
      on ? "bg-slate-900 text-white" : "text-slate-700 hover:bg-slate-100"
    }`;
  return (
    <div ref={box} className={`relative ${className}`}>
      <button
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
          active
            ? "border-slate-900 bg-slate-900 text-white"
            : "border-slate-200 bg-white text-slate-600 hover:border-slate-400 hover:text-slate-900"
        }`}
      >
        <span className={active ? "opacity-70" : "text-slate-400"}>{label}:</span>
        {current}
        <span className="num text-xs opacity-70">{active ? count : allCount}</span>
        <svg aria-hidden viewBox="0 0 12 12" className={`size-3 transition-transform ${open ? "rotate-180" : ""}`}>
          <path d="M2.5 4.5 6 8l3.5-3.5" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </button>
      {open && (
        <div role="listbox" aria-multiselectable="true" aria-label={label} className="absolute left-0 z-30 mt-1.5 w-64 max-w-[calc(100vw-2rem)] rounded-2xl border border-slate-200 bg-white p-1.5 shadow-xl">
          <button
            type="button"
            role="option"
            aria-selected={!active}
            onClick={() => { onClear(); setOpen(false); }}
            className={item(!active)}
          >
            {allLabel}
            <span className="num text-xs opacity-70">{allCount}</span>
          </button>
          {options.map((o) => {
            const on = selected.includes(o.id);
            return (
              <button
                key={o.id}
                type="button"
                role="option"
                aria-selected={on}
                title={o.title}
                onClick={() => onToggle(o.id)}
                className={item(on)}
              >
                <span className="inline-flex items-center gap-2">
                  <span aria-hidden className={`grid size-3.5 place-items-center rounded border ${on ? "border-white" : "border-slate-300"}`}>
                    {on && (
                      <svg viewBox="0 0 12 12" className="size-2.5"><path d="M2.5 6.5 5 9l4.5-6" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg>
                    )}
                  </span>
                  {o.label}
                </span>
                <span className="num text-xs opacity-70">{o.count}</span>
              </button>
            );
          })}
          {note && <p className="px-3 pb-1.5 pt-2 text-xs text-slate-400">{note}</p>}
        </div>
      )}
    </div>
  );
}
