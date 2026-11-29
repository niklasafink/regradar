// Rechtsräume, die ein Abonnent abdecken will (Anmelde-Dialog). Eine
// ausdrückliche Rahmenwerk-Auswahl hat Vorrang.
import type { Txt } from "./base";

export const JURIS: { id: string; n: Txt; flag?: string }[] = [
  { id: "DE", n: { de: "Deutschland", en: "Germany" }, flag: "/authorities/de-flag.svg" },
  { id: "EU", n: { de: "EU", en: "EU" }, flag: "/authorities/eu-flag.svg" },
  { id: "LU", n: { de: "Luxemburg", en: "Luxembourg" }, flag: "/authorities/lu-flag.svg" },
  { id: "CH", n: { de: "Schweiz", en: "Switzerland" }, flag: "/authorities/ch.svg" },
  { id: "AT", n: { de: "Österreich", en: "Austria" }, flag: "/authorities/at.svg" },
  { id: "INT", n: { de: "International", en: "International" } },
];

/** Standard und Stand für Abonnenten ohne Auswahl: Luxemburger, Schweizer und
    österreichisches Recht nur, wenn ausdrücklich gewählt. */
export const DEFAULT_JURIS = ["DE", "EU", "INT"];

export const cleanJuris = (raw: unknown): string[] =>
  Array.isArray(raw) ? JURIS.map((j) => j.id).filter((id) => raw.includes(id)) : [];

/** "EU+DE" passt, sobald einer der beiden Rechtsräume gewählt ist. */
export const jurMatches = (jur: string, chosen?: string[]): boolean => {
  const sel = chosen?.length ? chosen : DEFAULT_JURIS;
  return jur.split("+").some((j) => sel.includes(j));
};
