"use client";

import { MultiDropdown } from "@/components/multi-dropdown";
import {
  isPending, normRelFilter, relMatches, STATUS_LABEL, type MatchResult, type RelFilter, type Status,
} from "@/lib/relevanceClient";

/** Status an- oder abwählen; die übrige Auswahl bleibt bestehen. */
const toggle = (v: RelFilter, s: Status): RelFilter =>
  normRelFilter(v === "alle" ? [s] : v.includes(s) ? v.filter((x) => x !== s) : [...v, s]);

const ORDER: Status[] = ["ja", "teilweise", "nein", "unsicher"];
const SHORT: Record<Status, string> = {
  ja: "Einschlägig",
  teilweise: "Teilweise",
  nein: "Nicht einschlägig",
  unsicher: "Unklar",
};

/** Filter „Alle / Einschlägig / Teilweise / Nicht einschlägig / Unklar“ als
    Dropdown mit Anzahl je Status. Mehrere Status sind kombinierbar. Nur sichtbar, wenn ein Profil vorliegt (`show`). */
export function RelevanceFilter({
  keys, rel, value, onChange, show, className,
}: {
  keys: string[];
  rel: Record<string, MatchResult>;
  value: RelFilter;
  onChange: (f: RelFilter) => void;
  show: boolean;
  className?: string;
}) {
  if (!show) return null;
  const count = (f: Status) => keys.filter((k) => relMatches(f, rel[k])).length;
  const open = keys.filter((k) => !rel[k] || isPending(rel[k])).length;
  const selected = value === "alle" ? [] : value;
  return (
    <MultiDropdown
      className={className}
      label="Einschlägigkeit"
      allLabel="Alle"
      summary={(n) => `${n} ausgewählt`}
      allCount={keys.length}
      count={keys.filter((k) => relMatches(value, rel[k])).length}
      options={ORDER.map((s) => ({ id: s, label: SHORT[s], count: count(s), title: STATUS_LABEL[s] }))}
      selected={selected}
      onToggle={(id) => onChange(toggle(value, id as Status))}
      onClear={() => onChange("alle")}
      note={open > 0 ? `${open} ${open === 1 ? "Eintrag" : "Einträge"} noch nicht geprüft, nur unter „Alle“ sichtbar.` : undefined}
    />
  );
}
