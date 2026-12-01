// Rechtsräume, die ein Abonnent abdecken will (Anmelde-Dialog). Eine
// ausdrückliche Rahmenwerk-Auswahl hat Vorrang.
import type { Txt } from "./base";

export const JURIS: { id: string; n: Txt; flag?: string }[] = [
  { id: "DE", n: { de: "Deutschland", en: "Germany" }, flag: "/authorities/de-flag.svg" },
  { id: "EU", n: { de: "EU", en: "EU" }, flag: "/authorities/eu-flag.svg" },
  { id: "LU", n: { de: "Luxemburg", en: "Luxembourg" }, flag: "/authorities/lu-flag.svg" },
  { id: "CH", n: { de: "Schweiz", en: "Switzerland" }, flag: "/authorities/ch.svg" },
  { id: "AT", n: { de: "Österreich", en: "Austria" }, flag: "/authorities/at.svg" },
  { id: "UK", n: { de: "Großbritannien", en: "United Kingdom" }, flag: "/authorities/uk-flag.svg" },
  { id: "INT", n: { de: "International", en: "International" } },
];

/** Standard und Stand für Abonnenten ohne Auswahl: Luxemburger, Schweizer,
    österreichisches und britisches Recht nur, wenn ausdrücklich gewählt. */
export const DEFAULT_JURIS = ["DE", "EU", "INT"];

export const cleanJuris = (raw: unknown): string[] =>
  Array.isArray(raw) ? JURIS.map((j) => j.id).filter((id) => raw.includes(id)) : [];

/** Länder, deren Auswahl das EU-Recht immer einschließt. */
const EU_STATES = ["DE", "AT", "LU"];

/** Ist ein Rahmenwerk des Rechtsraums `jur` für die Auswahl einschlägig?
    EU-Recht gilt auch für jedes gewählte EU-Land. */
export const jurMatches = (jur: string, chosen?: string[]): boolean => {
  const sel = chosen?.length ? chosen : DEFAULT_JURIS;
  return sel.includes(jur) || (jur === "EU" && sel.some((j) => EU_STATES.includes(j)));
};

type Node = { id: string; jur: string; parent?: string };

/** Nationales Recht unter einem EU-Dach; es erscheint nur im gewählten Rechtsraum. */
export const isNational = (kid: Node, parent: Node | undefined): boolean =>
  parent?.jur === "EU" && kid.jur !== "EU";
