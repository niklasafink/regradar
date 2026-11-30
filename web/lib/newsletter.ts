// Automatischer Newsletter: jeder Abonnent erhält genau die Updates, die das
// System NACH seiner Anmeldung bzw. seiner letzten Zustellung zum ersten Mal
// gesehen hat — keine Archiv-Mails an Neuanmeldungen, keine Duplikate.
//
// Zustand in Redis:
//   newsletter:seen    HASH Slug → ISO-Zeitpunkt, zu dem das Update erstmals
//                      gesehen wurde (First-Seen)
//   newsletter:sent    Alt-Format (SET versandter Slugs), wird einmalig mit
//                      Epoch-Zeitstempel in den Hash migriert
//   newsletter:lastRun ISO-Zeitstempel des letzten Laufs (informativ)
//   subs               pro Abonnent zusätzlich lastNotifiedAt (Wasserzeichen)
//
// Versandregel pro Abonnent: firstSeen(slug) > max(confirmedAt, lastNotifiedAt)
// UND Publikationsdatum >= Anmeldetag. Der zweite Teil verhindert, dass beim
// Aufnehmen eines neuen Rahmenwerks dessen Alt-Archiv (frisches First-Seen,
// aber Jahre altes Publikationsdatum) als "neu" verschickt wird.
// Erster Lauf (kein Hash, kein Alt-Set): Archiv wird mit Epoch markiert und
// nichts verschickt (sonst käme das komplette Archiv).

import { launchBox } from "./launchBox";
import { isNational, jurMatches } from "./juris";
import { parentOf } from "./logic";
import { othIncludes, subtypeBySlug, subtypeIncludes, type Subtype } from "./subtypes";
import { after } from "next/server";
import { Resend } from "resend";
import {
  relevanceFooterHtml, relevanceFooterText, relevanceForMail, relevanceHtml, relevanceText,
  warmRelevance, type MailRelevance,
} from "./relevance/newsletter";
import { FRAMEWORKS, PROVIDERS, type Framework } from "./data";
import { addIdentifyParam } from "./datafast";
import {
  createIdToken,
  createSendPacer,
  createUnsubToken,
  profileBanner,
  isQuotaExceededError,
  sendApprovalRequest,
  sendQuotaExceededAlert,
  senderFields,
} from "./email";
import {
  acquireQuotaAlert,
  acquireSendLock,
  clearQuotaBlock,
  releaseSendLock,
  setQuotaBlock,
  writeProgress,
} from "./sendProgress";
import {
  authority, daysUntil, dt, groupByTopic, IMPACT_LABEL, impactOf, tx, type Impact,
} from "./logic";
import { listSubscribers, redis, setLastFwNotified, setLastNotified, type Subscriber } from "./subscribers";
import { fwFreshFor, loadFwSeen, markFwSent, renderFwParts } from "./frameworkNewsletter";
import { fristenFor, itemsForWeek, renderPraxisParts, weekKey } from "./praxisNewsletter";
import EXCLUDED from "./newsletterExclude.json";
import { APPROVAL_HOUR_BERLIN, isBerlinMonday, scheduleAt, scheduleLabel, SEND_HOUR_BERLIN } from "./schedule";
import type { Source } from "./sources";
import { createFreqToken, type Frequency } from "./email";
import { markApprovalSent, readQa, type QaRecord } from "./newsletterQa";
import { firstParagraph, isoDate, slugify, UPDATE_PAGES, type UpdatePage } from "./updates";

/** Meldungen, die auf Entscheidung des Betreibers in keiner Mail stehen
    (auf der Website bleiben sie): lib/newsletterExclude.json. */
const NOT_IN_MAIL = new Set<string>(EXCLUDED.slugs);
const mailPages = (): UpdatePage[] =>
  UPDATE_PAGES.filter((p) => !NOT_IN_MAIL.has(p.slug)).sort((a, b) => dt(b.u.d).getTime() - dt(a.u.d).getTime());
/** Je Woche bekommt jede Adresse den Praxisteil höchstens einmal. */
const praxisSetKey = (week: string) => `newsletter:praxisSent:${week}`;

const SEEN_KEY = "newsletter:seen";
const LEGACY_SENT_KEY = "newsletter:sent";
const LAST_RUN_KEY = "newsletter:lastRun";
const MAX_PER_MAIL = 20;
const EPOCH = "1970-01-01T00:00:00.000Z";

export interface RunReport {
  initialized: boolean;
  newUpdates: number;
  recipients: number;
  sent: number;
  skipped: number;
  dryRun: boolean;
  errors: string[];
  /** true: statt Versand wurde eine Freigabe-Anfrage an den Betreiber
      geschickt; pendingItems = Zahl der wartenden Updates. */
  pendingApproval?: boolean;
  pendingItems?: number;
  /** Ein anderer Lauf hält die Versand-Sperre — nichts verschickt. */
  locked?: boolean;
  /** Freigabe-Mail zurückgehalten: Die QS für den aktuellen Wochen-Slot
      (scraper/newsletter_qa.py) ist noch nicht gelaufen. */
  qaPending?: boolean;
  /** Freigabe-Mail für diesen Slot ging vor < 20 h schon raus. */
  approvalAlreadySent?: boolean;
  /** Freigabe-Mail zurückgehalten: Sie geht nur montags (Berliner Zeit)
      raus, außer bei einer Live-QS auf Knopfdruck. */
  approvalDeferred?: boolean;
  /** Geplante Zustellung der Freigabe-Mail bzw. der Newsletter (ISO); fehlt = sofort. */
  approvalScheduledAt?: string;
  scheduledAt?: string;
}

/** Slugs sind `<rahmenwerk>-<JJJJ-MM-TT>-<titel>`; ohne Datum und Rahmenwerk
    bleibt die Identität des Dokuments — auch eine Neuzuordnung zu einem
    anderen Rahmenwerk (QA 14.10.2026: P2G crr3 → srep) macht es nicht neu.
    Titel, die nach mehr als einem Jahr wiederkehren, gelten als neu. */
const SLUG_PARTS = /^(.+?)-(\d{4}-\d{2}-\d{2})-(.+)$/;
const SAME_DOC_MAX_DAYS = 365;
const identityOf = (titleSlug: string): string => titleSlug;
const daysApart = (a: string, b: string): number =>
  Math.abs(Date.parse(a) - Date.parse(b)) / 86_400_000;

type SeenSlug = { slug: string; iso: string; ts: string };

/** Identität → alle bereits gesehenen Slugs dieses Dokuments. */
function seenByIdentity(seen: Record<string, string>): Map<string, SeenSlug[]> {
  const out = new Map<string, SeenSlug[]>();
  for (const [slug, ts] of Object.entries(seen)) {
    const m = slug.match(SLUG_PARTS);
    if (!m) continue;
    const id = identityOf(m[3]);
    out.set(id, [...(out.get(id) ?? []), { slug, iso: m[2], ts }]);
  }
  return out;
}

/** Gleiche Quell-URL mit Datum ±7 Tage = dasselbe Dokument, auch unter neuem
    Titel (QA 02.11.2026: kuratierter EBA-Final-Report CSDR Art. 59 vom 31.10.
    wäre neben der am 13.10. verschickten Scraper-Meldung erneut rausgegangen).
    Das enge Fenster schützt Seiten, die über Monate mehrere Stufen tragen
    (Have-your-say-Initiativen, Gesetzesseiten). */
const SAME_URL_MAX_DAYS = 7;

function seenByUrl(seen: Record<string, string>): Map<string, SeenSlug[]> {
  const out = new Map<string, SeenSlug[]>();
  for (const p of UPDATE_PAGES) {
    const ts = seen[p.slug];
    if (!ts || !p.u.url) continue;
    out.set(p.u.url, [...(out.get(p.u.url) ?? []), { slug: p.slug, iso: isoDate(p.u.d), ts }]);
  }
  return out;
}

/** First-Seen-Zeitpunkte aller Slugs laden bzw. neue Slugs registrieren.
    `first` = allererster Lauf (weder Hash noch Alt-Set vorhanden): dann wird
    das komplette Archiv mit Epoch markiert, damit es niemand erhält. */
async function loadSeen(persist: boolean, nowIso: string): Promise<{
  seen: Record<string, string>;
  newSlugs: string[];
  first: boolean;
}> {
  const seen = (await redis().hgetall<Record<string, string>>(SEEN_KEY)) ?? {};

  // Einmalige Migration vom Alt-Format: bereits versandte Slugs mit Epoch
  // importieren — die hat jeder Bestandsabonnent schon bekommen.
  const toPersist: Record<string, string> = {};
  if (Object.keys(seen).length === 0) {
    const legacy = await redis().smembers(LEGACY_SENT_KEY);
    for (const slug of legacy) {
      seen[slug] = EPOCH;
      toPersist[slug] = EPOCH;
    }
  }

  const first = Object.keys(seen).length === 0;
  const known = first ? new Map<string, SeenSlug[]>() : seenByIdentity(seen);
  const byUrl = first ? new Map<string, SeenSlug[]>() : seenByUrl(seen);
  const newSlugs: string[] = [];
  for (const p of UPDATE_PAGES) {
    // Dasselbe Dokument unter neuem Datum (Bundestags-Vorgang mit neuem
    // Verfahrensschritt, korrigiertes Publikationsdatum) oder in einem
    // anderen Rahmenwerk (korrigierte Zuordnung): der Slug ändert
    // sich, die Meldung ist aber nicht neu. Es gilt der früheste First-Seen-
    // Zeitpunkt aller Fassungen, sonst ginge sie bei jedem Schritt erneut
    // raus (Zoll-Gesetz 14.08.–09.10.2026 fünfmal, CARF-Gesetze dreimal).
    const iso = isoDate(p.u.d);
    const earliest = [
      ...(known.get(identityOf(p.u.sl ?? slugify(p.u.ti.de))) ?? [])
        .filter((s) => daysApart(s.iso, iso) <= SAME_DOC_MAX_DAYS),
      ...(p.u.url ? byUrl.get(p.u.url) ?? [] : [])
        .filter((s) => daysApart(s.iso, iso) <= SAME_URL_MAX_DAYS),
    ]
      .filter((s) => s.slug !== p.slug)
      .map((s) => s.ts)
      .sort()[0];
    if (earliest && (!seen[p.slug] || earliest < seen[p.slug])) {
      seen[p.slug] = earliest;
      toPersist[p.slug] = earliest;
      continue;
    }
    if (seen[p.slug]) continue;
    const ts = first ? EPOCH : nowIso;
    seen[p.slug] = ts;
    toPersist[p.slug] = ts;
    if (!first) newSlugs.push(p.slug);
  }

  if (persist && Object.keys(toPersist).length > 0) {
    await redis().hset(SEEN_KEY, toPersist);
  }
  return { seen, newSlugs, first };
}

/** Updates, die für den Abonnenten relevant sind. Mit Rahmenwerk-Auswahl
    gilt nur diese (Kinder erben das Abo des Eltern-Rahmenwerks), sonst die
    abonnierten Anbietertypen. Ohne (oder mit unbekanntem) Anbietertyp: alle. */
export function relevantFor(sub: Subscriber, pages: UpdatePage[]): UpdatePage[] {
  // Unbekannte IDs (z. B. umbenanntes Rahmenwerk) zählen nicht; bleibt nichts
  // übrig, gilt wieder der Anbietertyp-Filter — niemand wird stumm geschaltet.
  const fws = new Set(
    (sub.frameworks ?? []).filter((id) => FRAMEWORKS.some((f) => f.id === id)),
  );
  if (fws.size > 0) {
    // Die EU-Vorgaben zur PSD2 hingen bis 30.11.2026 am ZAG.
    const inherit = new Set(fws.has("zag") ? [...fws, "psd2"] : fws);
    return pages.filter(
      (p) => fws.has(p.fw.id) || (!!p.fw.parent && inherit.has(p.fw.parent)
        // Geerbtes nationales Recht nur im gewählten Rechtsraum.
        && (!isNational(p.fw, parentOf(p.fw)) || jurMatches(p.fw.jur, sub.juris))),
    );
  }
  // Ohne Rahmenwerk-Auswahl zählen nur die gewählten Rechtsräume.
  pages = pages.filter((p) => jurMatches(p.fw.jur, sub.juris));
  const provs = sub.providers.filter(Boolean);
  if (provs.length === 0) return pages;
  // Unbekannte Anbietertypen (Alt-Daten) zählen nicht als Filter.
  const known = provs.filter((pr) => PROVIDERS.some((p) => p.id === pr));
  if (known.length === 0) return pages;
  // „Weitere Institute“ mit gewählten Institutsarten: statt aller OTH-
  // Rahmenwerke nur die dieser Arten (lib/subtypes.ts).
  const arts = known.includes("OTH")
    ? (sub.arts ?? []).map(subtypeBySlug).filter((s): s is Subtype => !!s)
    : [];
  // Ohne Auswahl gilt OTH für alle Arten zusammen (othIncludes).
  const provsLeft = known.filter((pr) => pr !== "OTH");
  const oth = known.includes("OTH");
  return pages.filter(
    (p) => provsLeft.some((pr) => p.fw.ents.includes(pr))
      || (oth && (arts.length ? arts.some((s) => subtypeIncludes(s, p.fw)) : othIncludes(p.fw))),
  );
}

/** Lokaler Tagesbeginn eines ISO-Zeitstempels — vergleichbar mit dt(u.d),
    das TT.MM.JJJJ ebenfalls als lokale Mitternacht parst. */
const dayStart = (iso: string): number => {
  const d = new Date(iso);
  return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
};

const MAX_LATE_DAYS = 28;

/** Updates, die für diesen Abonnenten wirklich neu sind:
    1. erstmals gesehen NACH max(confirmedAt, lastNotifiedAt) — nie doppelt,
    2. Publikationsdatum am oder nach dem Anmeldetag — kein Alt-Archiv,
       das nur wegen einer Quellen-/Rahmenwerk-Erweiterung frisch aussieht,
    3. Publikationsdatum höchstens 28 Tage vor dem Wasserzeichen — dasselbe
       für Bestandsabonnenten (QA 02.11.2026: nachgetragenes ITS zum
       Geschäftsindikator vom 03.09., gültig seit 23.09., stand als „neu“ in
       der November-Mail). Spät gescrapte Meldungen bleiben drin. */
function freshFor(
  sub: Subscriber,
  sorted: UpdatePage[],
  seen: Record<string, string>,
  nowIso: string,
): UpdatePage[] {
  const watermark = [sub.confirmedAt || EPOCH, sub.lastNotifiedAt || EPOCH]
    .sort()
    .pop()!;
  const minPub = Math.max(
    dayStart(sub.confirmedAt || EPOCH),
    dayStart(watermark) - MAX_LATE_DAYS * 86_400_000,
  );
  return sorted.filter(
    (p) => (seen[p.slug] ?? nowIso) > watermark && dt(p.u.d).getTime() >= minPub,
  );
}

// Standard ist der Wochenversand (Nutzerentscheidung 07.11.2026): Stichtag
// ist Montag 06:00 UTC. Danach prüft die automatische QS (scraper/
// newsletter_qa.py) die fälligen Meldungen; die Freigabe-Mail kommt um 11:00,
// der Versand um 12:00 deutscher Zeit (lib/schedule.ts). Fällig ist ein
// Wochen-Abonnent, sobald der jüngste Slot NACH seinem Wasserzeichen liegt —
// so reicht auch eine verspätete Freigabe am Dienstag noch, und ein zweiter
// Lauf in derselben Woche verschickt nichts doppelt. Wer sich nach dem Slot
// anmeldet, bekommt die erste Mail am folgenden Montag.
// Tages-Abonnenten laufen getrennt: werktags 12:00 automatisch ohne Freigabe
// (runNewsletter({ daily: true })), der Wochenversand lässt sie aus.
const WEEKLY_DAY_UTC = 1; // Montag
const WEEKLY_HOUR_UTC = 6; // Stichtag; QS startet danach im Stundenlauf

/** Jüngster Montag 06:00 UTC, der nicht nach `now` liegt. */
export function lastWeeklySlot(now: Date): Date {
  const slot = new Date(Date.UTC(
    now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate(), WEEKLY_HOUR_UTC,
  ));
  const back = (now.getUTCDay() - WEEKLY_DAY_UTC + 7) % 7;
  slot.setUTCDate(slot.getUTCDate() - back);
  if (slot.getTime() > now.getTime()) slot.setUTCDate(slot.getUTCDate() - 7);
  return slot;
}

/** daily=false: Wochenversand (nur Wochen-Abonnenten, einmal je Slot);
    daily=true: Tagesversand (nur Tages-Abonnenten, jeder Lauf). */
function dueFor(sub: Subscriber, nowIso: string, daily = false): boolean {
  const isDaily = sub.frequency === "daily";
  if (daily || isDaily) return daily && isDaily;
  const watermark = [sub.confirmedAt || EPOCH, sub.lastNotifiedAt || EPOCH]
    .sort()
    .pop()!;
  return Date.parse(watermark) < lastWeeklySlot(new Date(nowIso)).getTime();
}

/** Updates, die beim nächsten freigegebenen Versand rausgingen, und die
    Zahl der Abonnenten, die tatsächlich eine Mail bekämen. */
function collectPending(
  subs: Subscriber[],
  sorted: UpdatePage[],
  seen: Record<string, string>,
  nowIso: string,
): { pages: UpdatePage[]; due: number } {
  const pending = new Set<string>();
  let due = 0;
  for (const sub of subs) {
    if (!dueFor(sub, nowIso)) continue; // diese Woche schon beliefert
    const rel = relevantFor(sub, freshFor(sub, sorted, seen, nowIso));
    if (rel.length > 0) due++;
    for (const p of rel) pending.add(p.slug);
  }
  return { pages: sorted.filter((p) => pending.has(p.slug)), due };
}

/** Lesender Blick auf den nächsten Versand (für die QS, verändert nichts). */
export async function pendingUpdates(): Promise<{
  slot: string;
  pages: UpdatePage[];
  due: number;
  subscribers: number;
}> {
  const nowIso = new Date().toISOString();
  const { seen } = await loadSeen(false, nowIso);
  const sorted = mailPages();
  const subs = await listSubscribers();
  const { pages, due } = collectPending(subs, sorted, seen, nowIso);
  return { slot: lastWeeklySlot(new Date(nowIso)).toISOString(), pages, due, subscribers: subs.length };
}

const esc = (s: string): string =>
  s.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");

const fmtDe = (d: string): string => d; // bereits TT.MM.JJJJ

/** Impact-Pill wie auf der Website (impactOf = dieselbe Einschätzung wie
    /updates und Startseite; keine eigene Bewertung im Newsletter). */
const IMPACT_PILL_STYLE: Record<Impact, string> = {
  high: "background:#0f172a;color:#ffffff;border:1px solid #0f172a",
  medium: "color:#334155;border:1px solid #cbd5e1",
  low: "color:#94a3b8;border:1px solid #e2e8f0",
};
const impactPill = (i: Impact): string =>
  `<span style="display:inline-block;${IMPACT_PILL_STYLE[i]};border-radius:9999px;padding:1px 10px;font-size:11px;font-weight:600">Impact: ${IMPACT_LABEL[i].de}</span>`;

/** E-Mail im Site-Design: schwarz-weiß, große Typo, Pill-Button.
    Liefert HTML plus Plain-Text-Alternative (bessere Spam-Bewertung). */
/** Links zum Umstellen des Rhythmus am Mailende (fehlt bei Vorschauen). */
export type DbSection = { heading: string; html: string; text: string[] };

export type FreqLinks = { current: Frequency; dailyUrl: string; weeklyUrl: string };

export function freqLinksFor(sub: Subscriber, base: string): FreqLinks {
  const url = (f: Frequency) =>
    `${base}/api/frequency?token=${encodeURIComponent(createFreqToken(sub.email, f))}`;
  return { current: sub.frequency ?? "weekly", dailyUrl: url("daily"), weeklyUrl: url("weekly") };
}

const FREQ_LABEL: Record<Frequency, string> = {
  daily: "einmal pro Tag (nur bei neuen Meldungen)",
  weekly: "montags gesammelt (nur bei neuen Meldungen)",
};

function renderFreqBlock(freq: FreqLinks): string {
  const opt = (f: Frequency, url: string) => {
    const active = f === freq.current;
    const [title, sub] = f === "daily"
      ? ["Einmal pro Tag", "nur bei neuen Meldungen"]
      : ["Montags", "nur bei neuen Meldungen, gesammelt"];
    const style = active
      ? "background:#0f172a;color:#ffffff;border:1px solid #0f172a"
      : "background:#ffffff;color:#0f172a;border:1px solid #e2e8f0";
    return `<a href="${url}" style="display:inline-block;white-space:nowrap;${style};padding:10px 18px;border-radius:9999px;text-decoration:none;font-weight:600;font-size:13px;margin:0 8px 8px 0">${title}${active ? " ✓" : ""}<span style="display:block;font-weight:400;font-size:11px;opacity:.75">${sub}</span></a>`;
  };
  return `
    <div style="margin:28px 0 0;padding:20px;border:1px solid #e2e8f0;border-radius:16px">
      <p style="margin:0 0 4px;font-size:14px;font-weight:600;color:#0f172a">Wie oft möchten Sie diese E-Mail erhalten?</p>
      <p style="margin:0 0 12px;font-size:12px;color:#64748b">Aktuell: ${FREQ_LABEL[freq.current]}. Kein Login nötig, Sie bestätigen die Wahl mit einem Klick.</p>
      ${opt("daily", freq.dailyUrl)}${opt("weekly", freq.weeklyUrl)}
    </div>`;
}

export function renderNewsletter(
  pages: UpdatePage[],
  unsubUrl: string,
  base: string,
  freq?: FreqLinks,
  rel: MailRelevance | null = null,
  /** Abschnitt „Neu in der Datenbank“ (neue Rahmenwerke/Quellen). */
  db: DbSection | null = null,
  /** Abschnitte „Aufsichtspraxis“ und „Fristen“ (montags). */
  praxis: { html: string; text: string[] } | null = null,
): { html: string; text: string } {
  const heading = pages.length === 0 && !db && praxis
    ? "Aufsichtspraxis und Fristen"
    : pages.length === 0 && db
    ? `Neu in der Datenbank: ${db.heading}`
    : pages.length === 1 ? "1 neues regulatorisches Update" : `${pages.length} neue regulatorische Updates`;
  const lead = pages.length === 0 && !db && praxis
    ? "Die Schritte der Aufsicht aus der Vorwoche und die anstehenden Fristen."
    : pages.length === 0 && db
    ? `Wir haben die Datenbank von Regulatory Radar um ${db.heading} erweitert.`
    : "Neu veröffentlichte Meldungen aus den Primärquellen, kompakt zusammengefasst.";
  const dbHtml = db
    ? `${pages.length > 0 ? `<h2 style="margin:36px 0 4px;font-size:20px;font-weight:500;letter-spacing:-0.01em">Neu in der Datenbank: ${esc(db.heading)}</h2>
       <p style="margin:0;font-size:13px;color:#64748b">Wir haben die Abdeckung von Regulatory Radar erweitert.</p>` : ""}
       ${db.html}`
    : "";
  const banner = profileBanner(base, rel && !rel.fromDomain ? rel.profiles[0]?.name : null);
  const now = new Date();
  const launch = launchBox(now, lastWeeklySlot(now), freq?.current === "daily", base);
  const shown = pages.slice(0, MAX_PER_MAIL);
  const more = pages.length - shown.length;

  const updateRow = ({ slug, fw, u }: UpdatePage): string => {
    const deadline =
      u.deadline && daysUntil(u.deadline) >= 0
        ? `<span style="color:${daysUntil(u.deadline) < 60 ? "#dc2626" : "#64748b"}">Frist ${fmtDe(u.deadline)}</span>`
        : "";
    const eff = u.eff ? `<span style="color:#64748b">Gilt ab ${fmtDe(u.eff)}</span>` : "";
    const meta = [deadline, eff].filter(Boolean).join(" &nbsp; ");
    return `
      <tr><td style="padding:20px 0;border-bottom:1px solid #f1f5f9">
        <p style="margin:0 0 6px;font-size:12px;color:#64748b">
          <span class="num">${fmtDe(u.d)}</span> &nbsp;
          <span style="display:inline-block;border:1px solid #e2e8f0;border-radius:9999px;padding:1px 10px;font-size:11px;color:#334155">${esc(u.t.de)}</span> &nbsp;
          ${esc(authority(u.src))} &nbsp;
          ${impactPill(impactOf(u))}
        </p>
        ${relevanceHtml(rel, slug)}
        <p style="margin:0 0 6px;font-size:15px;font-weight:600;line-height:1.35">
          <a href="${base}/u/${slug}" style="color:#0f172a;text-decoration:none">${esc(u.ti.de)}</a>
        </p>
        <p style="margin:0 0 6px;font-size:13px;line-height:1.55;color:#475569">${esc(firstParagraph(u.s.de))}</p>
        <p style="margin:0;font-size:12px">${meta}
          ${meta ? " &nbsp; " : ""}<span style="color:#94a3b8">${esc(fw.n.de)}, ${esc(fw.ref)}</span>
        </p>
      </td></tr>`;
  };

  const groups = groupByTopic(shown, (p) => p.fw.topic);

  const sections = groups
    .map(({ topic, items }) => `
      <p style="margin:20px 0 4px;font-size:14px;font-weight:700;color:#0f172a">${esc(tx("de", topic.n))}</p>
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-top:1px solid #e2e8f0">
        ${items.map(updateRow).join("")}
      </table>`)
    .join("");

  const text = [
    "regulatoryradar",
    "",
    heading,
    lead,
    "",
    ...(launch ? launch.text : []),
    ...groups.flatMap(({ topic, items }) => [
      `## ${tx("de", topic.n)}`,
      "",
      ...items.flatMap(({ slug, fw, u }) => {
        const meta = [
          u.deadline && daysUntil(u.deadline) >= 0 ? `Frist ${fmtDe(u.deadline)}` : "",
          u.eff ? `Gilt ab ${fmtDe(u.eff)}` : "",
          `${fw.n.de}, ${fw.ref}`,
        ].filter(Boolean).join(" · ");
        return [
          `${fmtDe(u.d)} · ${u.t.de} · ${authority(u.src)} · Impact: ${IMPACT_LABEL[impactOf(u)].de}`,
          u.ti.de,
          ...(relevanceText(rel, slug) ? [relevanceText(rel, slug)] : []),
          firstParagraph(u.s.de),
          meta,
          `${base}/u/${slug}`,
          "",
        ];
      }),
    ]),
    ...(more > 0 ? [`… und ${more} weitere Updates auf der Website.`, ""] : []),
    ...(praxis ? praxis.text : []),
    ...(db ? [...(pages.length > 0 ? [`Neu in der Datenbank: ${db.heading}`, ""] : []), ...db.text] : []),
    banner.text, "",
    ...(rel ? [relevanceFooterText(rel, base), ""] : []),
    `Alle Updates: ${base}/updates`,
    `Offene Fristen: ${base}/fristen`,
    "",
    ...(freq
      ? [
          `Wie oft möchten Sie diese E-Mail erhalten? Aktuell: ${FREQ_LABEL[freq.current]}.`,
          `Einmal pro Tag (nur bei neuen Meldungen): ${freq.dailyUrl}`,
          `Montags gesammelt (nur bei neuen Meldungen): ${freq.weeklyUrl}`,
          "",
        ]
      : []),
    "Sie erhalten diese E-Mail, weil Sie Updates von Regulatory Radar abonniert haben.",
    "Keine Rechtsberatung, alle Angaben ohne Gewähr.",
    `Abmelden: ${unsubUrl}`,
    `Impressum: ${base}/impressum`,
    `Datenschutz: ${base}/datenschutz`,
  ].join("\n");

  const html = `
  <div style="background:#ffffff;padding:32px 16px">
  <div style="font-family:'Helvetica Neue',Helvetica,Arial,sans-serif;max-width:560px;margin:0 auto;color:#0f172a">
    <p style="margin:0 0 28px;font-size:18px"><strong>regulatory</strong><em style="font-weight:300">radar</em></p>
    <h1 style="margin:0 0 8px;font-size:26px;font-weight:500;letter-spacing:-0.02em;line-height:1.15">
      ${esc(heading)}
    </h1>
    <p style="margin:0 0 8px;font-size:14px;color:#64748b">
      ${esc(lead)}
    </p>
    ${launch?.html ?? ""}
    ${banner.html}
    ${sections}
    ${more > 0 ? `<p style="margin:16px 0 0;font-size:13px;color:#64748b">und ${more} weitere Updates auf der Website.</p>` : ""}
    ${praxis?.html ?? ""}
    ${dbHtml}
    ${relevanceFooterHtml(rel, base)}
    <p style="margin:28px 0 16px">
      <a href="${base}/updates"
         style="display:inline-block;white-space:nowrap;background:#0f172a;color:#ffffff;padding:12px 24px;border-radius:9999px;text-decoration:none;font-weight:600;font-size:14px;margin:0 8px 12px 0">
        Alle Updates ansehen →
      </a>
      <a href="${base}/fristen"
         style="display:inline-block;white-space:nowrap;color:#0f172a;border:1px solid #e2e8f0;padding:11px 24px;border-radius:9999px;text-decoration:none;font-weight:600;font-size:14px;margin:0 0 12px 0">
        Offene Fristen →
      </a>
    </p>
    ${freq ? renderFreqBlock(freq) : ""}
    <p style="margin:32px 0 0;padding-top:16px;border-top:1px solid #f1f5f9;font-size:12px;color:#94a3b8;line-height:1.6">
      Sie erhalten diese E-Mail, weil Sie Updates von Regulatory Radar abonniert haben.
      Keine Rechtsberatung, alle Angaben ohne Gewähr.<br>
      <a href="${unsubUrl}" style="color:#64748b">Abmelden</a> &nbsp;
      <a href="${base}/impressum" style="color:#64748b">Impressum</a> &nbsp;
      <a href="${base}/datenschutz" style="color:#64748b">Datenschutz</a>
    </p>
  </div>
  </div>`;

  return { html, text };
}

/** QS-Ergebnis für die Freigabe-Mail. Meldungen, die erst nach der QS
    hinzukamen, werden als ungeprüft ausgewiesen. */
function qaNotice(qa: QaRecord, pages: UpdatePage[]): { ok: boolean; text: string } {
  const checked = new Set(qa.checked ?? []);
  const unchecked = qa.checked ? pages.filter((p) => !checked.has(p.slug)) : [];
  const extra = unchecked.length > 0
    ? `\n\nNach der QS hinzugekommen und ungeprüft: ${unchecked.map((p) => p.u.ti.de).join("; ")}`
    : "";
  return { ok: qa.ok, text: qa.report + extra };
}

export async function runNewsletter(opts: {
  dryRun?: boolean;
  onlyTo?: string;
  /** true = Versand wurde per Freigabe-Link autorisiert. Ohne dieses Flag
      verschickt ein regulärer Lauf (Cron) nur eine Freigabe-Anfrage an den
      Betreiber — nichts an den Verteiler. */
  approved?: boolean;
  /** true = Aufruf direkt nach abgeschlossener QS (POST /api/newsletter/qa):
      Freigabe-Mail sofort verschicken, auch wenn der Cron heute schon eine
      geschickt hat. */
  afterQa?: boolean;
  /** true = Live-QS auf Knopfdruck: Freigabe-Mail auch außerhalb des
      Montags verschicken. */
  live?: boolean;
  /** true = Tagesversand (werktags 12:00, Vercel-Cron): nur Tages-Abonnenten,
      ohne Freigabe und QS (Nutzerentscheidung 07.11.2026). */
  daily?: boolean;
} = {}): Promise<RunReport> {
  const report: RunReport = {
    initialized: false, newUpdates: 0, recipients: 0,
    sent: 0, skipped: 0, dryRun: !!opts.dryRun, errors: [],
  };

  // Testversand (?to=) und Dry-Run verändern keinen Zustand.
  const writable = !opts.dryRun && !opts.onlyTo;
  const nowIso = new Date().toISOString();

  const { seen, newSlugs, first } = await loadSeen(writable, nowIso);
  const base = process.env.APP_URL ?? "http://localhost:3000";

  if (first) {
    // Erstlauf: Archiv mit Epoch markiert, nichts verschicken.
    if (writable) await redis().set(LAST_RUN_KEY, nowIso);
    report.initialized = true;
    report.newUpdates = UPDATE_PAGES.length;
    return report;
  }

  report.newUpdates = newSlugs.length;
  const daily = !!opts.daily;
  // Neue Rahmenwerke/Quellen laufen seit 07.11.2026 als Abschnitt in dieser
  // Mail mit (vorher eigene Montagsmail); null = Erstlauf, nichts Neues.
  const fwSeen = await loadFwSeen(writable, nowIso);
  const dbFor = (sub: Subscriber): DbSection | null => {
    if (!fwSeen) return null;
    const { fws, srcs } = fwFreshFor(sub, fwSeen, nowIso);
    return fws.length + srcs.length > 0 ? renderFwParts(fws, srcs, base) : null;
  };

  const sorted = mailPages();
  // Praxis und Fristen: im Wochenversand, für Tages-Abonnenten in der Montagsmail.
  const week = weekKey(new Date(nowIso));
  const praxisDay = !daily || isBerlinMonday(new Date(nowIso));
  const praxisItems = praxisDay ? itemsForWeek(week) : [];
  const praxisFor = (sub: Subscriber | null) =>
    praxisDay ? renderPraxisParts(week, praxisItems, fristenFor(sub), base) : null;
  let subs = await listSubscribers();
  if (opts.onlyTo) {
    const only = opts.onlyTo.toLowerCase();
    subs = subs.filter((s) => s.email === only);
    // Unbekannte Testadresse: Wasserzeichen Epoch → alles außer Archiv.
    if (subs.length === 0) subs = [{ email: only, providers: [], confirmedAt: EPOCH }];
  }
  report.recipients = subs.length;

  // Freigabe-Gate: Ein regulärer Lauf (Cron oder QS, ohne approved/dry/to)
  // verschickt nichts an Abonnenten, sondern eine Vorschau mit Freigabe-Link
  // an den Betreiber. Erst der Klick ruft diesen Lauf mit approved=true erneut
  // auf. Wasserzeichen bleiben unberührt; der nächste Cron erinnert ggf. erneut.
  if (!opts.approved && !daily && writable) {
    const { pages, due } = collectPending(subs, sorted, seen, nowIso);
    // Vorschau des Datenbank-Abschnitts: alle neuen Zugänge der fälligen Abonnenten.
    const dbFws = new Map<string, Framework>();
    const dbSrcs = new Map<string, Source>();
    if (fwSeen) {
      for (const sub of subs) {
        if (!dueFor(sub, nowIso)) continue;
        const { fws, srcs } = fwFreshFor(sub, fwSeen, nowIso);
        for (const f of fws) dbFws.set(f.id, f);
        for (const x of srcs) dbSrcs.set(x.id, x);
      }
    }
    const dbPreview = dbFws.size + dbSrcs.size > 0
      ? renderFwParts([...dbFws.values()], [...dbSrcs.values()], base)
      : null;
    const praxisPreview = praxisFor(null);
    if (pages.length === 0 && !dbPreview && !praxisPreview) {
      report.skipped = subs.length;
      await redis().set(LAST_RUN_KEY, nowIso);
      return report;
    }
    // QS-Gate: Die Freigabe-Mail kommt erst, wenn die automatische QS für
    // den aktuellen Wochen-Slot gelaufen ist (scraper/NEWSLETTER_QA.md). Die
    // QS löst sie danach selbst aus (afterQa); der tägliche Cron erinnert
    // nur, falls die letzte Freigabe-Mail älter als 20 h ist.
    const slot = lastWeeklySlot(new Date(nowIso)).toISOString();
    const qa = await readQa(slot);
    if (!qa) {
      report.qaPending = true;
      report.pendingItems = pages.length;
      await redis().set(LAST_RUN_KEY, nowIso);
      return report;
    }
    // Feste Versandtage (Nutzerentscheidung 07.11.2026): Freigabe-Mail und
    // Erinnerung nur montags. Kommt die QS an einem anderen Tag fertig (z. B.
    // nach einer Slot-Umstellung oder einem schlafenden Mac), wartet alles
    // auf den nächsten Montag; nur die Live-QS auf Knopfdruck darf sofort.
    if (!opts.live && !isBerlinMonday(new Date(nowIso))) {
      report.approvalDeferred = true;
      report.pendingItems = pages.length;
      await redis().set(LAST_RUN_KEY, nowIso);
      return report;
    }
    if (!opts.afterQa && qa.approvalAt
        && Date.parse(nowIso) - Date.parse(qa.approvalAt) < 20 * 3600_000) {
      report.approvalAlreadySent = true;
      report.pendingItems = pages.length;
      return report;
    }
    const { html } = renderNewsletter(
      pages, `${base}/api/unsubscribe?token=preview`, base, undefined, null, dbPreview, praxisPreview,
    );
    // Zustellung der Freigabe-Mail montags 11:00 (QS läuft vorher); kommt die
    // QS später fertig oder erinnert der Cron, geht sie sofort raus.
    const approvalAt = scheduleAt(APPROVAL_HOUR_BERLIN, new Date(nowIso));
    await sendApprovalRequest(
      "updates",
      `${pages.length} ${pages.length === 1 ? "neues Update" : "neue Updates"}${dbPreview ? ` und ${dbPreview.heading} neu in der Datenbank` : ""}${praxisPreview ? `, Praxis und Fristen (${praxisPreview.summary})` : ""} für ${due} von ${subs.length} Abonnenten, Versand ${scheduleLabel(scheduleAt(SEND_HOUR_BERLIN, new Date(nowIso)))}`,
      html,
      qaNotice(qa, pages),
      approvalAt,
    );
    report.approvalScheduledAt = approvalAt;
    await markApprovalSent(slot, nowIso);
    // Einschlägigkeit für die primären Profile vorab prüfen (Cache), damit der
    // freigegebene Versand nicht auf KI-Aufrufe warten muss.
    try {
      after(async () => {
        try { await warmRelevance(subs, pages); } catch (e) { console.error("warm relevance failed:", e); }
      });
    } catch { /* außerhalb eines Requests (Skript): überspringen */ }
    report.pendingApproval = true;
    report.pendingItems = pages.length;
    await redis().set(LAST_RUN_KEY, nowIso);
    return report;
  }

  const resend = new Resend(process.env.RESEND_API_KEY);
  const { from, replyTo } = senderFields();
  const pace = createSendPacer(); // Resend: max. 2 Requests/Sekunde
  // Zustellung 12:00 deutscher Zeit über Resend scheduledAt; nach 12:00 sofort.
  // Testversand (?to=) geht immer sofort.
  const sendAt = opts.onlyTo ? undefined : scheduleAt(SEND_HOUR_BERLIN, new Date(nowIso));
  report.scheduledAt = sendAt;
  let fwSent = false;

  // Lauf-Sperre gegen parallele Freigabe-Klicks (Doppelklick, Mail-Scanner).
  if (writable && !(await acquireSendLock("updates"))) {
    report.locked = true;
    return report;
  }
  const startedAt = new Date().toISOString();
  const progress = async (done: boolean) => {
    if (!writable) return;
    await writeProgress({
      kind: "updates", total: report.recipients, sent: report.sent,
      skipped: report.skipped, errors: report.errors.length, done, startedAt,
    });
  };

  // Name des Resend-Fehlers, sobald der Sendelauf am Tages-/Monatslimit
  // gescheitert ist — dann bricht die Schleife ab, statt den Rest der Liste
  // garantiert erfolglos durchzuprobieren.
  let quotaHit: string | null = null;

  try {
    await progress(false);
    for (const sub of subs) {
      if (!dueFor(sub, nowIso, daily)) {
        // Wochen-Abo, noch nicht fällig: Wasserzeichen NICHT vorrücken,
        // die Updates kommen gesammelt mit der nächsten fälligen Mail.
        report.skipped++;
        continue;
      }
      const fresh = freshFor(sub, sorted, seen, nowIso);
      const db = dbFor(sub);
      const praxisDone = writable && praxisDay
        && (await redis().sismember(praxisSetKey(week), sub.email)) === 1;
      const px = praxisDone ? null : praxisFor(sub);
      if (fresh.length === 0 && !db && !px) {
        report.skipped++;
        continue;
      }
      const rel = relevantFor(sub, fresh);
      if (rel.length === 0 && !db && !px) {
        // Nichts Relevantes dabei: Wasserzeichen trotzdem vorrücken, damit
        // diese Updates z. B. nach einer späteren Quellen-Erweiterung nicht
        // nachträglich als "neu" verschickt werden.
        if (writable) await setLastNotified(sub.email, nowIso);
        report.skipped++;
        continue;
      }
      if (opts.dryRun) {
        report.sent++;
        continue;
      }
      const unsubUrl = `${base}/api/unsubscribe?token=${encodeURIComponent(createUnsubToken(sub.email))}`;
      const subject = rel.length === 0 && !db
        ? `Aufsichtspraxis und Fristen: ${px?.summary ?? ""}`
        : rel.length === 0 && db
        ? `Neu bei Regulatory Radar: ${db.heading}`
        : rel.length === 1
          ? `Neues regulatorisches Update: ${rel[0].u.ti.de.slice(0, 80)}`
          : `${rel.length} neue regulatorische Updates`;
      // Einschlägigkeit je Profil des Abonnenten (Konto oder Domain-Vorprofil).
      // Höchstens 20 s KI-Zeit je Mail, danach nur Cache und Regeln; Fehler
      // verhindern den Versand nie.
      let relevance: MailRelevance | null = null;
      try {
        if (rel.length > 0) relevance = await relevanceForMail(sub, rel.slice(0, MAX_PER_MAIL), { deadlineMs: 20_000 });
      } catch (e) {
        console.error("relevance for mail failed:", e);
      }
      const { html, text } = renderNewsletter(rel, unsubUrl, base, freqLinksFor(sub, base), relevance, db, px);
      await pace();
      const { error } = await resend.emails.send({
        from,
        replyTo,
        to: sub.email,
        ...(sendAt ? { scheduledAt: sendAt } : {}),
        subject,
        html: addIdentifyParam(html, base, createIdToken(sub.email)),
        text,
        headers: {
          "List-Unsubscribe": `<${unsubUrl}>`,
          // One-Click-Unsubscribe (RFC 8058) — Gmail/Outlook werten das fürs
          // Spam-Scoring aus; die Route beantwortet den POST ohne Redirect.
          "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        },
      });
      if (error) {
        // Wasserzeichen NICHT vorrücken — der nächste Lauf versucht es erneut.
        report.errors.push(`${sub.email}: ${error.message}`);
        if (isQuotaExceededError(error)) {
          quotaHit = error.name;
          break; // weitere Versuche scheitern garantiert ebenso; Rest bleibt unberührt
        }
      } else {
        report.sent++;
        if (writable) await setLastNotified(sub.email, nowIso);
        if (writable && px) {
          await redis().sadd(praxisSetKey(week), sub.email);
          await redis().expire(praxisSetKey(week), 60 * 60 * 24 * 30);
        }
        if (writable && db) {
          await setLastFwNotified(sub.email, nowIso);
          fwSent = true;
        }
      }
      await progress(false);
    }

    if (writable) {
      if (quotaHit) {
        const remaining = report.recipients - (report.sent + report.skipped + report.errors.length);
        await setQuotaBlock({
          kind: "updates", errorName: quotaHit, blockedAt: nowIso,
          sent: report.sent, remaining,
        });
        if (await acquireQuotaAlert("updates")) {
          try {
            await sendQuotaExceededAlert("updates", quotaHit, report.sent, remaining);
          } catch (e) {
            console.error("quota alert failed:", e);
          }
        }
      } else {
        await clearQuotaBlock("updates");
      }
    }

    if (writable && fwSent) await markFwSent(nowIso);
    if (writable) await redis().set(LAST_RUN_KEY, nowIso);
  } finally {
    if (writable) {
      await progress(true);
      await releaseSendLock("updates");
    }
  }
  return report;
}
