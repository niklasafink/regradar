"use client";

import type { Lang } from "@/lib/base";
import { MultiDropdown } from "@/components/multi-dropdown";

const JURS: { id: string; de: string; en: string }[] = [
  { id: "EU", de: "EU", en: "EU" },
  { id: "DE", de: "Deutschland", en: "Germany" },
  { id: "LU", de: "Luxemburg", en: "Luxembourg" },
  { id: "CH", de: "Schweiz", en: "Switzerland" },
  { id: "AT", de: "Österreich", en: "Austria" },
  { id: "INT", de: "International", en: "International" },
];

/** „EU+DE“ zählt zu beiden Rechtsräumen. Leere Auswahl heißt alle. */
export const jurMatches = (selected: string[], jur: string) =>
  selected.length === 0 || jur.split("+").some((j) => selected.includes(j));

/** Rechtsraum-Filter; zeigt nur Rechtsräume, die in der Liste vorkommen. */
export function JurFilter({
  lang, jurs, value, onChange, className,
}: {
  lang: Lang;
  /** Rechtsraum je Eintrag der ungefilterten Liste. */
  jurs: string[];
  value: string[];
  onChange: (v: string[]) => void;
  className?: string;
}) {
  const count = (sel: string[]) => jurs.filter((j) => jurMatches(sel, j)).length;
  const options = JURS
    .map((j) => ({ id: j.id, label: lang === "de" ? j.de : j.en, count: count([j.id]) }))
    .filter((o) => o.count > 0 || value.includes(o.id));
  if (options.length < 2 && value.length === 0) return null;
  return (
    <MultiDropdown
      className={className}
      label={lang === "de" ? "Rechtsraum" : "Jurisdiction"}
      allLabel={lang === "de" ? "Alle" : "All"}
      summary={(n) => (lang === "de" ? `${n} ausgewählt` : `${n} selected`)}
      allCount={jurs.length}
      count={count(value)}
      options={options}
      selected={value}
      onToggle={(id) => onChange(value.includes(id) ? value.filter((x) => x !== id) : [...value, id])}
      onClear={() => onChange([])}
    />
  );
}
