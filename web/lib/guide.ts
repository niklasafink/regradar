// Leitfaden-Fassung der Gesamtübersicht (guide.json, scraper/framework_guide.py).

import GUIDE from "./guide.json";
import type { Department } from "./overview";

export type ImpactRow = { department: string; area: string; todo: string };
/** Was ein finaler Entwurf oder eine Konsultation zum Thema konkretisiert (framework_drafts.py). */
export type GuideDraft = {
  key: string; title: string; state: string; url: string; intro: string;
  sections: { heading: string; paragraphs: string[] }[];
  rows: ImpactRow[];
};
export type GuideTopic = {
  drafts?: GuideDraft[];
  id: string; group: string; title: string; refs: string;
  /** Pakettitel in overview.json; darüber landen spätere Ergänzungen im richtigen Thema. */
  plan?: string;
  /** Eigene Unterseite /leitfaden/[slug] mit Suchmaschinen-Überschrift. */
  page?: { slug: string; title: string; /** Was die Unterseite bietet und warum sich der Klick lohnt. */ teaser: string; button: string };
  /** Nur Hauptseite: Umfang des Anpassungsbedarfs auf der Unterseite. */
  scope?: { todos: number; departments: number };
  /** Label vor dem Vergleichsabsatz; Standard "Im Vergleich zu heute". */
  compareLabel?: string;
  summary: string[];
  intro: string[];
  sections: { heading: string; refs: string; rule: { t: string }[]; new: string[] }[];
  annex?: { kind: string; area: string; factors: string }[];
  impact: { verdict: string; effort: Department["workload"]; text: string; rows: ImpactRow[] };
  conclusion: string[];
  short: { text: string[]; action: string };
};
export type GuideMandate = {
  topic: string; subject: string; type: string; ref: string; act?: string; due: string; status?: string; note?: string;
  /** Amtliches Dokument zum Stand. */
  url?: string; docTitle?: string;
};
export type Guide = {
  summary: string[];
  changes: string[];
  departments: Department[];
  groups: Record<string, string>;
  topics: GuideTopic[];
  mandates: GuideMandate[];
  laws: { label: string; url: string }[];
  /** Überschrift des Abschnitts "Was sich ändert" und Label je Absatz; Standard AML-Fassung. */
  changesTitle?: string;
  compareLabel?: string;
};

export const GUIDES = GUIDE as unknown as Record<string, Guide>;

/** Für den Browser ohne die Prüfzuordnung je Absatz ("o"). */
export function publicTopic(t: GuideTopic): GuideTopic {
  return {
    ...t,
    sections: t.sections.map((s) => ({ ...s, rule: s.rule.map(({ t }) => ({ t })) })),
    ...(t.annex ? { annex: t.annex.map(({ kind, area, factors }) => ({ kind, area, factors })) } : {}),
  };
}

/** Hauptseite: Themen mit Unterseite nur als Kurzfassung. */
export function mainPageGuide(g: Guide): Guide {
  return {
    ...g,
    topics: g.topics.map((t) =>
      t.page ? { ...publicTopic(t), scope: { todos: t.impact.rows.length, departments: new Set(t.impact.rows.map((r) => r.department)).size }, summary: [], intro: [], sections: [], annex: undefined, drafts: t.drafts?.map((d) => ({ ...d, sections: [], rows: [] })), conclusion: [], impact: { ...t.impact, rows: [] } } : publicTopic(t)),
  };
}

export const GUIDE_PAGES = Object.entries(GUIDES).flatMap(([fw, guide]) =>
  guide.topics.flatMap((topic) => (topic.page ? [{ fw, guide, topic, ...topic.page }] : [])));
