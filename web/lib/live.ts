// Bindet die vom Scraper erzeugten Live-Updates (lib/live.json) an die
// Rahmenwerke aus data.ts. Erzeugen/Aktualisieren mit:
//   cd scraper && python3 -m regradar run all && python3 -m regradar export-web

import { FRAMEWORKS, type Framework, type PraxisItem, type Update } from "./data";
import liveJson from "./live.json";

export { PRAXIS_CAT_LABELS, type PraxisItem } from "./base";

interface LivePayload {
  generated_at: string;
  updates: Record<string, Update[]>;
  praxis?: PraxisItem[];
}

const live = liveJson as LivePayload;

export const LIVE_GENERATED_AT = live.generated_at;

/** Aufsichtspraxis-Meldungen, neueste zuerst. */
export const PRAXIS: PraxisItem[] = live.praxis ?? [];

/** Sammelbereich für einschlägige Meldungen ohne Rahmenwerk; erscheint nur, wenn der Vollexport Einträge liefert. */
const SONSTIGE: Framework = {
  id: "sonstige", topic: "GOV", ents: ["CI", "AM", "IF", "PI", "INS", "OTH"], jur: "EU",
  n: { de: "Sonstige einschlägige Meldungen", en: "Other relevant publications" },
  ref: "Ohne Rahmenwerk-Zuordnung",
  about: {
    de: "Meldungen der Aufsicht und Gesetzgebung, die für Finanzinstitute einschlägig sind, aber keinem Rahmenwerk zugeordnet werden.",
    en: "Publications by supervisors and legislators that are relevant to financial institutions but not assigned to a framework.",
  },
  cond: null, u: [],
};

/** Deutscher Teil des Sammelbereichs. */
const DE_SONSTIGE: Framework = {
  ...SONSTIGE, id: "desonstige", jur: "DE", parent: "sonstige", sn: { de: "Deutschland: Sonstige", en: "Germany: other" },
  n: { de: "Deutschland: Sonstige einschlägige Meldungen", en: "Germany: other relevant publications" },
  about: {
    de: "Deutsche Meldungen der Aufsicht und Gesetzgebung mit Bezug zu Finanzinstituten, die keinem Rahmenwerk zugeordnet werden.",
    en: "German supervisory and legislative publications relevant to financial institutions that are not assigned to a framework.",
  },
};

/** Sammelbereich Österreich: einschlägige Meldungen, für die es noch kein österreichisches Rahmenwerk gibt. */
const AT_SONSTIGE: Framework = {
  id: "atsonstige", parent: "sonstige", sn: { de: "Österreich: Sonstige", en: "Austria: other" }, topic: "GOV", ents: ["CI", "AM", "IF", "PI", "INS", "OTH"], jur: "AT",
  n: { de: "Österreich: Sonstige einschlägige Meldungen", en: "Austria: other relevant publications" },
  ref: "Ohne Rahmenwerk-Zuordnung",
  about: {
    de: "Österreichische Gesetzgebung und höchstgerichtliche Entscheidungen mit Bezug zu Finanzinstituten, die noch keinem Rahmenwerk zugeordnet sind.",
    en: "Austrian legislation and supreme court decisions relevant to financial institutions that are not yet assigned to a framework.",
  },
  cond: { k: "juris", any: ["AT"] }, u: [],
};

/** Rahmenwerke mit vorangestellten Live-Updates aus den Primärquellen. */
export const FRAMEWORKS_LIVE: Framework[] = [
  ...FRAMEWORKS,
  // Das Dach bleibt, solange ein Kind Einträge hat.
  ...[SONSTIGE, DE_SONSTIGE, AT_SONSTIGE].filter((f) => live.updates[f.id]?.length
    || (f === SONSTIGE && [DE_SONSTIGE, AT_SONSTIGE].some((c) => live.updates[c.id]?.length))),
].map((f) => {
  const extra = live.updates[f.id];
  return extra?.length ? { ...f, u: [...extra, ...f.u] } : f;
});
