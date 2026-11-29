// Aufsichtspraxis und Fristen: zwei Abschnitte der Montagsmail (lib/newsletter.ts).
// Nutzerentscheidung 29.11.2026: alle Inhalte in einer Mail an einem Tag; der
// eigene Dienstagsversand ist entfallen.
//   1. Aufsichtspraxis der Vorwoche (Montag bis Sonntag): Bußgelder,
//      Zwangsgelder, Verwarnungen, Maßnahmen, Reden — für alle gleich.
//   2. Fristen der nächsten 30 Tage (Konsultationsfristen und
//      Anwendungsbeginne) aus den Updates, gefiltert wie die Updates
//      nach Rahmenwerk-Abo bzw. Institutsart des Abonnenten.

import { PRAXIS, PRAXIS_CAT_LABELS, type PraxisItem } from "./live";
import { dt } from "./core";
import { authority } from "./logic";
import { relevantFor } from "./newsletter";
import { berlinParts } from "./schedule";
import type { Subscriber } from "./subscribers";
import { UPDATE_PAGES, type UpdatePage } from "./updates";

const SLOT_DAY_UTC = 1; // Montag
const SLOT_HOUR_UTC = 0;
const FRIST_DAYS = 30;
const MAX_FRISTEN = 25;

/** Jüngster Montag 00:00 UTC, der nicht nach `now` liegt. */
export function lastPraxisSlot(now = new Date()): Date {
  const slot = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate(), SLOT_HOUR_UTC));
  slot.setUTCDate(slot.getUTCDate() - ((now.getUTCDay() - SLOT_DAY_UTC + 7) % 7));
  if (slot.getTime() > now.getTime()) slot.setUTCDate(slot.getUTCDate() - 7);
  return slot;
}

/** Wochenschlüssel "JJJJ-MM-TT" (Datum des Montags). */
export function weekKey(now = new Date()): string {
  return lastPraxisSlot(now).toISOString().slice(0, 10);
}

const pubDay = (d: string): number => {
  const [day, m, y] = d.split(".").map(Number);
  return Date.UTC(y, m - 1, day);
};
const fmt = (ms: number): string => {
  const d = new Date(ms);
  return `${String(d.getUTCDate()).padStart(2, "0")}.${String(d.getUTCMonth() + 1).padStart(2, "0")}.${d.getUTCFullYear()}`;
};

/** Zeitraum der Vorwoche: Montag vor dem Slot bis Sonntag davor. */
export function weekRange(week: string): { from: number; to: number; label: string } {
  const mon = Date.parse(`${week}T00:00:00Z`);
  const from = mon - 7 * 86_400_000;
  const to = mon - 86_400_000;
  return { from, to, label: `${fmt(from)} bis ${fmt(to)}` };
}

/** Praxis-Meldungen der Vorwoche. */
export function itemsForWeek(week: string, items: PraxisItem[] = PRAXIS): PraxisItem[] {
  const { from, to } = weekRange(week);
  return items.filter((i) => {
    const t = pubDay(i.d);
    return t >= from && t <= to;
  });
}

/** Tage bis TT.MM.JJJJ, gemessen am echten Berliner Tagesdatum (nicht an der
    Build-Konstante TODAY, die am Stand von live.json hängt). */
export function daysTo(d: string, now = new Date()): number {
  const { y, m, d: day } = berlinParts(now);
  return Math.round((pubDay(d) - Date.UTC(y, m - 1, day)) / 86_400_000);
}

export type FristEntry = { date: string; kind: "deadline" | "eff"; page: UpdatePage };

/** Offene Fristen der nächsten 30 Tage, optional gefiltert für einen Abonnenten. */
export function fristenFor(
  sub: Subscriber | null,
  pages: UpdatePage[] = UPDATE_PAGES,
  now = new Date(),
): FristEntry[] {
  const scoped = sub ? relevantFor(sub, pages) : pages;
  const out: FristEntry[] = [];
  const seen = new Set<string>();
  for (const page of scoped) {
    const { u } = page;
    for (const [kind, date] of [["deadline", u.deadline], ["eff", u.eff]] as const) {
      if (!date) continue;
      const n = daysTo(date, now);
      if (n < 0 || n > FRIST_DAYS) continue;
      // Dieselbe Frist desselben Dokuments (z. B. mehrere Rahmenwerke) nur einmal.
      const key = `${kind}|${date}|${u.url ?? u.ti.de}`;
      if (seen.has(key)) continue;
      seen.add(key);
      out.push({ date, kind, page });
    }
  }
  return out
    .sort((a, b) => dt(a.date).getTime() - dt(b.date).getTime())
    .slice(0, MAX_FRISTEN);
}

const esc = (s: string): string =>
  s.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");

const catPlural = (c: PraxisItem["cat"], n: number): string =>
  `${n} ${PRAXIS_CAT_LABELS[c].de}${n === 1 ? "" : c === "massnahme" || c === "rede" ? "n" : c === "verwarnung" ? "en" : "er"}`;

/** Abschnitte „Aufsichtspraxis der Vorwoche“ und „Fristen“ für die Montagsmail;
    null, wenn beide leer sind. */
export function renderPraxisParts(
  week: string,
  items: PraxisItem[],
  fristen: FristEntry[],
  base: string,
): { html: string; text: string[]; summary: string } | null {
  if (items.length === 0 && fristen.length === 0) return null;
  const { label } = weekRange(week);
  const byCat = new Map<PraxisItem["cat"], PraxisItem[]>();
  for (const i of items) byCat.set(i.cat, [...(byCat.get(i.cat) ?? []), i]);
  const cats = [...byCat.entries()].sort((a, b) => b[1].length - a[1].length);

  const summary = [
    ...cats.map(([c, list]) => catPlural(c, list.length)),
    fristen.length > 0 ? `${fristen.length} ${fristen.length === 1 ? "Frist" : "Fristen"} in den nächsten ${FRIST_DAYS} Tagen` : "",
  ].filter(Boolean).join(", ");

  const pill = (t: string): string =>
    `<span style="display:inline-block;border:1px solid #e2e8f0;border-radius:9999px;padding:1px 10px;font-size:11px;color:#334155">${esc(t)}</span>`;
  const sectionTitle = (t: string): string =>
    `<h2 style="margin:32px 0 4px;font-size:20px;font-weight:500;letter-spacing:-0.01em">${esc(t)}</h2>`;
  const sub = (t: string): string =>
    `<p style="margin:0 0 8px;font-size:13px;color:#64748b">${esc(t)}</p>`;

  const max = Math.max(1, ...cats.map(([, l]) => l.length));
  const bars = cats
    .map(([c, list]) => `
      <tr>
        <td style="padding:6px 12px 6px 0;font-size:13px;color:#334155;white-space:nowrap">${esc(PRAXIS_CAT_LABELS[c].de)}</td>
        <td style="padding:6px 0;width:100%">
          <div style="background:#0f172a;height:14px;border-radius:9999px;width:${Math.max(12, Math.round((list.length / max) * 220))}px"></div>
        </td>
        <td class="num" style="padding:6px 0 6px 12px;font-size:13px;font-weight:600;color:#0f172a">${list.length}</td>
      </tr>`)
    .join("");

  const itemRows = items
    .map((i) => `
      <tr><td style="padding:12px 0;border-bottom:1px solid #f1f5f9">
        <p style="margin:0 0 4px;font-size:12px;color:#64748b">
          ${pill(PRAXIS_CAT_LABELS[i.cat].de)}
          &nbsp;<span class="num">${esc(i.d)}</span>, ${esc(i.auth)}
        </p>
        <p style="margin:0;font-size:14px;font-weight:600;line-height:1.4">
          <a href="${base}/praxis" style="color:#0f172a;text-decoration:none">${esc(i.ti)}</a>
        </p>
        ${i.sum ? `<p style="margin:4px 0 0;font-size:13px;line-height:1.5;color:#475569">${esc(i.sum)}</p>` : ""}
      </td></tr>`)
    .join("");

  const fristLabel = (f: FristEntry): string => (f.kind === "deadline" ? "Konsultationsfrist" : "Gilt ab");
  const fristRows = fristen
    .map((f) => {
      const n = daysTo(f.date);
      const when = n === 0 ? "heute" : n === 1 ? "morgen" : `in ${n} Tagen`;
      const { slug, fw, u } = f.page;
      return `
      <tr><td style="padding:12px 0;border-bottom:1px solid #f1f5f9">
        <p style="margin:0 0 4px;font-size:12px;color:#64748b">
          ${pill(fristLabel(f))}
          &nbsp;<span class="num" style="color:${f.kind === "deadline" && n < 14 ? "#dc2626" : "#0f172a"};font-weight:600">${esc(f.date)}</span> (${when}), ${esc(authority(u.src))}
        </p>
        <p style="margin:0;font-size:14px;font-weight:600;line-height:1.4">
          <a href="${base}/u/${slug}" style="color:#0f172a;text-decoration:none">${esc(u.ti.de)}</a>
        </p>
        <p style="margin:4px 0 0;font-size:12px;color:#94a3b8">${esc(fw.n.de)}, ${esc(fw.ref)}</p>
      </td></tr>`;
    })
    .join("");

  const text = [
    ...(items.length > 0
      ? [
          `Aufsichtspraxis vom ${label}`,
          "",
          ...cats.map(([c, list]) => `${PRAXIS_CAT_LABELS[c].de}: ${list.length}`),
          "",
          ...items.flatMap((i) => [
            `${i.d}, ${PRAXIS_CAT_LABELS[i.cat].de}, ${i.auth}`,
            i.ti,
            ...(i.sum ? [i.sum] : []),
            `${base}/praxis`,
            "",
          ]),
        ]
      : []),
    ...(fristen.length > 0
      ? [
          `Fristen der nächsten ${FRIST_DAYS} Tage`,
          "",
          ...fristen.flatMap((f) => [
            `${f.date}, ${fristLabel(f)}, ${authority(f.page.u.src)}`,
            f.page.u.ti.de,
            `${f.page.fw.n.de}, ${f.page.fw.ref}`,
            `${base}/u/${f.page.slug}`,
            "",
          ]),
        ]
      : []),
    `Alle Praxis-Meldungen: ${base}/praxis`,
    "",
  ];

  const html = `
    ${items.length > 0 ? `
    ${sectionTitle("Aufsichtspraxis der Vorwoche")}
    ${sub(label)}
    ${cats.length > 1 ? `
    <table role="presentation" cellpadding="0" cellspacing="0" width="100%" style="border-top:1px solid #e2e8f0;margin-bottom:12px">
      ${bars}
    </table>` : ""}
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-top:1px solid #e2e8f0">
      ${itemRows}
    </table>` : ""}
    ${fristen.length > 0 ? `
    ${sectionTitle(`Fristen der nächsten ${FRIST_DAYS} Tage`)}
    ${sub("Konsultationsfristen und Anwendungsbeginne zu Ihren Rahmenwerken.")}
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-top:1px solid #e2e8f0">
      ${fristRows}
    </table>` : ""}
    <p style="margin:12px 0 0;font-size:13px"><a href="${base}/praxis" style="color:#0f172a;font-weight:600">Alle Praxis-Meldungen →</a></p>`;

  return { html, text, summary };
}
