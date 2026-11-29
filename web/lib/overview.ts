// Gesamtübersicht je Rahmenwerk (nur Server): Grundübersicht aus dem Rechtstext
// (overview.json, scraper/framework_overview.py) plus alles, was sich aus den
// Meldungen ergibt. Der zweite Teil wird beim Build berechnet und wächst so mit
// jeder neuen Meldung ohne weiteren KI-Aufruf.

import type { Txt } from "./base";
import type { Framework, Update } from "./data";
import { dt } from "./logic";
import { richBySlug, type RichAudience, type RichImpactItem } from "./rich";
import { updateHref } from "./updates";
import BASE from "./overview.json";
import { GUIDES, mainPageGuide, type Guide } from "./guide";

export type Department = { name: string; detail: string; workload: "hoch" | "mittel" | "gering" };
export type BaseOverview = {
  stand: string;
  sources: { label: string; url: string }[];
  what: string;
  summary?: string[];
  audience: { name: string; detail: string }[];
  packages: {
    title: string; refs: string; obligations: string[];
    impact?: Record<"controls" | "processes" | "policies" | "systems", RichImpactItem[]>;
    departments: Department[];
  }[];
  /** Betroffene Abteilungen über alle Pakete. */
  departments?: Department[];
  mandates: {
    title: string; type: string; body: string; ref: string; due: string; act?: string; package?: string;
    /** Stand laut Meldungen; fehlt, wenn keine Meldung zum Auftrag vorliegt. */
    status?: "Konsultation" | "Entwurf vorgelegt" | "erlassen"; note?: string; slug?: string;
  }[];
  timeline: { date: string; label: string; ref: string; short?: string }[];
  /** Entwurf: nur sichtbar mit OVERVIEW_DRAFTS=1 (Freigabe = Feld entfernen). */
  draft?: boolean;
  /** Spätere Ergänzungen aus Meldungen, z. B. neuen RTS (update_plans). */
  additions?: { slug: string; status: "Entwurf" | "final"; package: string; obligations: string[]; steps: string[] }[];
};
export type PlanAddition = NonNullable<BaseOverview["additions"]>[number] & { d: string; ti: Txt; href: string };

type Msg = { d: string; ti: Txt; href: string; owner?: Txt };
export type OverviewData = {
  base?: BaseOverview;
  /** Leitfaden-Fassung; ersetzt die Paketliste, wo vorhanden. */
  guide?: Guide;
  additions: PlanAddition[];
  ref: string;
  sources: { label: string; url: string }[];
  about: Txt[];
  dates: { date: string; label: Txt; href?: string; ref?: string }[];
  acts: { id: string; n: Txt; ref: string; count: number; latest?: Msg }[];
  updates: Msg[];
  /** Meldung je Auftrag: Slug -> Link, Titel, Datum. */
  linked: Record<string, Msg>;
  audience: (Pick<RichAudience, "name" | "status" | "detail"> & { href: string })[];
};

/** Quellenverweise [1] gehören zur Quellenliste der Einzelseite. */
const noCites = (s: string) => s.replace(/\s*\[\d+(?:\s*,\s*\d+)*\]/g, "");
const byDateDesc = (a: { d: string }, b: { d: string }) => dt(b.d).getTime() - dt(a.d).getTime();

export function buildOverview(f: Framework, kids: Framework[], about: Txt[]): OverviewData {
  const plan = (BASE as unknown as Record<string, BaseOverview>)[f.id];
  const base = plan && (!plan.draft || process.env.OVERVIEW_DRAFTS === "1") ? plan : undefined;
  const entries = [f, ...kids]
    .flatMap((owner) => owner.u.map((u: Update) => {
      const href = updateHref(owner.id, u);
      const msg: Msg = { d: u.d, ti: u.ti, href, ...(owner.id !== f.id ? { owner: owner.sn ?? owner.n } : {}) };
      return { u, msg, rich: richBySlug(href.slice(3)) };
    }))
    .sort((a, b) => byDateDesc(a.msg, b.msg));

  const dates = new Map<string, OverviewData["dates"][number]>();
  for (const t of base?.timeline ?? []) {
    dates.set(t.date + t.label, { date: t.date, label: { de: t.label, en: t.label }, ref: t.ref });
  }
  for (const { u, msg } of entries) {
    // Ein Eintrag je Datum und Meldung.
    if (u.deadline) dates.set(u.deadline + msg.href, { date: u.deadline, label: u.ti, href: msg.href, ref: "Frist" });
    if (u.eff) dates.set(u.eff + msg.href, { date: u.eff, label: u.ti, href: msg.href, ref: "Anwendung" });
  }

  const audience = new Map<string, OverviewData["audience"][number]>();
  for (const { msg, rich } of entries) {
    // Neueste Meldung zuerst: je Institutsgruppe zählt der jüngste Stand.
    for (const a of rich?.audience ?? []) {
      if (a.status !== "nicht betroffen" && !audience.has(a.name)) {
        audience.set(a.name, { name: a.name, status: a.status, detail: noCites(a.detail), href: msg.href });
      }
    }
  }

  // Slug aus rich.json kann im Eltern-Rahmenwerk liegen oder in einem Kind.
  const bySlug = new Map(entries.map((e) => [e.msg.href.slice(3), e.msg]));
  const additions = (base?.additions ?? []).flatMap((a) => {
    const m = bySlug.get(a.slug);
    return m ? [{ ...a, d: m.d, ti: m.ti, href: m.href }] : [];
  });

  const guide = base && GUIDES[f.id];

  return {
    // Stand der RTS kommt aus overview.json: update_plans() pflegt ihn dort.
    guide: guide && mainPageGuide({
      ...guide,
      mandates: guide.mandates.map((g) => {
        const live = base.mandates.find((m) => m.act === g.act && m.ref === g.ref && m.title === (g as { title?: string }).title);
        return live ? { ...g, status: live.status, note: live.note, due: live.due } : g;
      }),
    }),
    // Mit Leitfaden braucht der Browser die Pflichtenlisten nicht.
    base: base && { ...base, additions: undefined, ...(guide ? { packages: [], mandates: [] } : {}) },
    additions,
    ref: f.ref,
    sources: [
      ...new Map(
        [
          ...(base?.sources ?? []),
          ...(guide?.laws ?? []),
          ...(f.refUrl ? [{ label: f.ref, url: f.refUrl }] : []),
          // Mit Leitfaden nur Rechtstexte; die Meldungen stehen in der Chronologie.
          ...(guide ? [] : entries).flatMap(({ u, msg }) => (u.url ? [{ label: `${msg.ti.de} (${u.src}, ${u.d})`, url: u.url }] : [])),
        ].reverse().map((q) => [q.url, q]), // bei gleicher Adresse gewinnt der erste Eintrag
      ).values(),
    ].reverse(),
    about,
    dates: [...dates.values()].sort((a, b) => dt(a.date).getTime() - dt(b.date).getTime()),
    acts: kids.map((k) => {
      const latest = entries.find((e) => e.msg.href.startsWith(`/u/${k.id}-`))?.msg;
      return { id: k.id, n: k.n, ref: k.ref, count: k.u.length, ...(latest ? { latest } : {}) };
    }),
    updates: entries.map((e) => e.msg),
    linked: Object.fromEntries((base?.mandates ?? []).flatMap((m) => {
      const msg = m.slug ? bySlug.get(m.slug) : undefined;
      return msg ? [[m.slug!, msg]] : [];
    })),
    audience: base ? [] : [...audience.values()].slice(0, 12),
  };
}
