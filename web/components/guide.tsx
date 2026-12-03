"use client";

/** Leitfaden-Fassung der Gesamtübersicht: Hauptseite und Bausteine der Unterseiten.
    Fließtext je Unterkapitel, Normen in den Überschriften, Anpassungsbedarf je Abteilung. */

import Link from "next/link";
import { Fragment } from "react";
import { H2, LOAD_PILL, PILL, SECTION } from "@/components/rich-update";
import type { Guide, GuideMandate, GuideTopic } from "@/lib/guide";
import type { PlanAddition } from "@/lib/overview";
import { fmtDate } from "@/lib/core";

export const A = "text-blue-700 underline-offset-2 hover:underline";
/** Unterüberschriften sind unterstrichen, damit sie im Fließtext auffallen. */
export const U = "underline decoration-1 underline-offset-4";
const H3 = `font-heading text-lg font-bold tracking-tight text-slate-900 ${U}`;
const H4 = `font-heading mt-6 text-base font-semibold tracking-tight text-slate-900 ${U}`;
const TH = "border-b border-slate-300 px-3 py-2 text-left align-bottom text-sm font-semibold text-slate-900";
const TD = "border-b border-slate-200 px-3 py-2 align-top text-sm";
// Auf schmalen Bildschirmen stehen die Zellen untereinander, damit nichts überläuft.
const TABLE = "mt-3 block w-full border-t border-slate-200 sm:table sm:table-fixed";
const TBODY = "block sm:table-row-group";
const TR = "block sm:table-row";
const CELL = `block break-words hyphens-auto sm:table-cell ${TD} max-sm:border-b-0 max-sm:py-1`;

/** Normen klein in Klammern direkt hinter der Überschrift. */
export function Refs({ refs }: { refs: string }) {
  return refs ? <span className="font-sans text-sm font-normal tracking-normal text-slate-500"> ({refs})</span> : null;
}

export function Paragraphs({ items }: { items: string[] }) {
  return <>{items.map((p) => <p key={p} className="mt-3">{p}</p>)}</>;
}

export function Summary({ items }: { items: string[] }) {
  return (
    <section id="kurz" className="scroll-mt-24 rounded-2xl bg-slate-50 px-5 py-4" aria-label="Kurz gesagt">
      <h2 className="text-sm font-semibold tracking-tight text-slate-900">Kurz gesagt</h2>
      <ul className="rich-summary mt-2 list-disc space-y-1.5 pl-5">{items.map((s) => <li key={s}>{s}</li>)}</ul>
    </section>
  );
}

/** Von update_plans() ergänzte Pflichten aus späteren Meldungen, z. B. neuen RTS. */
export function Additions({ items }: { items: PlanAddition[] }) {
  return (
    <>
      {items.map((a) => (
        <div key={a.href + a.obligations[0]} className="mt-4 rounded-2xl bg-slate-50 px-5 py-4">
          <p className="text-sm text-slate-500">
            Ergänzt am {fmtDate("de", a.d)}
            {a.status === "Entwurf" && <b className="font-semibold text-slate-900">, Entwurf, noch nicht verbindlich</b>}
            {": "}
            <Link href={a.href} className={A}>{a.ti.de}</Link>
          </p>
          <p className="mt-2">{a.obligations.join(" ")}</p>
          {a.steps.length > 0 && <p className="mt-2"><b className="font-semibold text-slate-900">Zusätzlicher Anpassungsbedarf: </b>{a.steps.join(" ")}</p>}
        </div>
      ))}
    </>
  );
}

export function Sections({ topic, level }: { topic: GuideTopic; level: 2 | 4 }) {
  const Tag = level === 2 ? "h2" : "h4";
  return (
    <>
      {topic.sections.map((s, i) => (
        <section key={s.heading} id={level === 2 ? `abschnitt-${i + 1}` : undefined} className={level === 2 ? SECTION : undefined}>
          <Tag className={level === 2 ? `${H2} ${U}` : H4}>{s.heading}<Refs refs={s.refs} /></Tag>
          <Paragraphs items={s.rule.map((p) => p.t)} />
          {s.new.map((p, n) => (
            <p key={p} className="mt-3">
              {n === 0 && <b className="font-semibold text-slate-900">{topic.compareLabel ?? "Im Vergleich zu heute"}: </b>}
              {p}
            </p>
          ))}
          {topic.annex && i === topic.sections.length - 1 && <Annex rows={topic.annex} />}
        </section>
      ))}
    </>
  );
}

function Annex({ rows }: { rows: NonNullable<GuideTopic["annex"]> }) {
  return (
    <table className={TABLE}>
      <thead className="hidden sm:table-header-group">
        <tr><th className={`${TH} w-1/4`}>Einordnung</th><th className={TH}>Faktoren</th></tr>
      </thead>
      <tbody className={TBODY}>
        {rows.map((r) => (
          <tr key={r.kind + r.area + r.factors} className={TR}>
            <td className={CELL}><b className="block font-semibold text-slate-900">{r.area}</b>{r.kind}</td>
            <td className={`${CELL} max-sm:!border-b`}>{r.factors}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const AREAS = ["Prozess", "Kontrolle", "Policy", "IT und Daten"];

/** Anpassungsbedarf je Abteilung gruppiert; Abteilung und Bereich schmal, damit der Text Platz hat. */
function Rows({ rows: all }: { rows: GuideTopic["impact"]["rows"] }) {
  const departments = [...new Set(all.map((r) => r.department))];
  if (!departments.length) return null;
  return (
    <table className={TABLE}>
          <thead className="hidden sm:table-header-group">
            <tr><th className={`${TH} w-[7rem] !px-2`}>Abteilung</th><th className={`${TH} w-[4.75rem] !px-2`}>Bereich</th><th className={TH}>Anpassung</th></tr>
          </thead>
          <tbody className={TBODY}>
            {departments.map((d) => {
              const rows = all.filter((r) => r.department === d)
                .sort((a, b) => AREAS.indexOf(a.area) - AREAS.indexOf(b.area));
              return (
                <Fragment key={d}>
                  {rows.map((r, i) => (
                    <tr key={r.todo} className={TR}>
                      {i === 0 && <th scope="rowgroup" rowSpan={rows.length} className={`${CELL} text-left font-semibold text-slate-900 max-sm:pt-3 sm:!px-2 sm:!text-xs`}>{d}</th>}
                      <td className={`${CELL} text-slate-500 sm:!px-2 sm:!text-xs`}>{r.area}</td>
                      <td className={`${CELL} max-sm:!border-b`}>{r.todo}</td>
                    </tr>
                  ))}
                </Fragment>
              );
            })}
          </tbody>
        </table>
  );
}

/** Finale Entwürfe und Konsultationen zum Thema. */
export function Drafts({ drafts, level }: { drafts: NonNullable<GuideTopic["drafts"]>; level: 2 | 4 }) {
  const Tag = level === 2 ? "h2" : "h4";
  const Sub = level === 2 ? "h3" : "h5";
  return (
    <section id={level === 2 ? "entwuerfe" : undefined} className={level === 2 ? SECTION : undefined}>
      <Tag className={level === 2 ? `${H2} ${U}` : H4}>Was die Entwürfe für RTS, ITS und Leitlinien konkretisieren</Tag>
      {drafts.map((d) => (
        <div key={d.key} className="mt-6">
          <div className="rounded-2xl bg-slate-50 px-5 py-3">
            <p className="font-semibold leading-snug text-slate-900">{d.title}</p>
            <p className="mt-1 text-sm text-slate-600">
              {d.state}. <a href={d.url} rel="noopener nofollow" target="_blank" className={A}>Zum Dokument der AMLA</a>
            </p>
          </div>
          <p className="mt-3">{d.intro}</p>
          {d.sections.map((s) => (
            <Fragment key={s.heading}>
              <Sub className={`font-heading mt-5 text-base font-semibold tracking-tight text-slate-900 ${U}`}>{s.heading}</Sub>
              <Paragraphs items={s.paragraphs} />
            </Fragment>
          ))}
          {d.rows.length > 0 && (
            <>
              <p className="mt-5 font-semibold text-slate-900">Zusätzlicher Anpassungsbedarf laut Entwurf</p>
              <Rows rows={d.rows} />
            </>
          )}
        </div>
      ))}
    </section>
  );
}

/** Einordnung und Anpassungsbedarf, je Abteilung gruppiert. */
export function Impact({ impact, level, label = "Gegenüber heute" }: { impact: GuideTopic["impact"]; level: 2 | 4; label?: string }) {
  const Tag = level === 2 ? "h2" : "h4";
  return (
    <section id={level === 2 ? "impact" : undefined} className={level === 2 ? SECTION : undefined}>
      <div className={`flex flex-wrap items-center gap-x-3 gap-y-2 ${level === 4 ? "mt-6" : ""}`}>
        <Tag className={level === 2 ? `${H2} ${U}` : `${H4} !mt-0`}>Impact-Analyse</Tag>
        <span className={`${PILL} border border-slate-300 text-slate-700`}>{label}: {impact.verdict}</span>
        <span className={`${PILL} ${LOAD_PILL[impact.effort]}`}>Aufwand {impact.effort}</span>
      </div>
      <p className="mt-3">{impact.text}</p>
      <Rows rows={impact.rows} />
    </section>
  );
}

const STATE: Record<string, string> = {
  erlassen: "erlassen", "Entwurf vorgelegt": "finaler Entwurf liegt vor", Konsultation: "Konsultationsentwurf",
};

/** Übersicht der RTS, ITS und Leitlinien nach Thema. */
export function Mandates({ rows, topics }: { rows: GuideMandate[]; topics: Pick<GuideTopic, "id" | "title">[] }) {
  return (
    <div className="mt-3 overflow-hidden rounded-2xl border border-slate-300">
    <table className="block w-full sm:table sm:table-fixed sm:[&_td+td]:border-l sm:[&_th+th]:border-l [&_td]:border-slate-300 [&_th]:border-slate-300 [&_tbody:last-child_tr:last-child>*]:border-b-0">
      <thead className="hidden bg-slate-100 sm:table-header-group">
        <tr><th className={TH}>Gegenstand</th><th className={`${TH} w-[19%]`}>Art und Grundlage</th><th className={`${TH} w-[38%]`}>Stand und Termin</th></tr>
      </thead>
      <tbody className={TBODY}>
        {topics.map((t) => {
          const own = rows.filter((m) => m.topic === t.id);
          if (!own.length) return null;
          return (
            <Fragment key={t.id}>
              {topics.length > 1 && (
                <tr className={TR}><th scope="colgroup" colSpan={3} className={`block break-words bg-slate-50 sm:table-cell ${TD} text-left font-semibold text-slate-900`}>{t.title}</th></tr>
              )}
              {own.map((m) => (
                <tr key={`${m.act}${m.ref}${m.type}${m.subject}`} className={TR}>
                  <td className={CELL}>{m.subject}</td>
                  <td className={`${CELL} text-slate-500`}>{m.type}, {m.act} {m.ref}</td>
                  <td className={`${CELL} max-sm:!border-b`}>
                    {[STATE[m.status ?? ""] ?? "offen", m.due && `Termin ${fmtDate("de", m.due)}`].filter(Boolean).join(", ")}
                    {m.note && <span className="mt-1 block text-slate-500">{m.note}</span>}
                    {m.url && <> <a href={m.url} rel="noopener nofollow" target="_blank" title={m.docTitle} className={A}>Dokument</a></>}
                  </td>
                </tr>
              ))}
            </Fragment>
          );
        })}
      </tbody>
    </table>
    </div>
  );
}

/** Die Themen der Hauptseite: Kurzfassung mit Link oder ganzes Kapitel. */
export function GuideTopics({ guide, additions }: { guide: Guide; additions: PlanAddition[] }) {
  const numbered = guide.topics;
  return (
    <>
      {Object.entries(guide.groups).map(([key, name]) => (
        <section key={key} id={`gruppe-${key}`} className={SECTION}>
          <h2 className={H2}>{name}</h2>
          {numbered.filter((t) => t.group === key).map((t) => {
            const own = additions.filter((a) => a.package === t.plan);
            return (
              <article key={t.id} id={t.id} className="mt-12 scroll-mt-24 border-t border-slate-200 pt-6 first-of-type:mt-6">
                <h3 className={H3}>{numbered.indexOf(t) + 1}. {t.title}<Refs refs={t.refs} /></h3>
                {t.page ? (
                  <>
                    <Paragraphs items={t.short.text} />
                    <p className="mt-3"><b className="font-semibold text-slate-900">Wichtigster Anpassungsbedarf: </b>{t.short.action}</p>
                    <Additions items={own} />
                    <div className="mt-4 rounded-2xl border border-slate-300 px-5 py-4">
                      <p className="font-heading font-semibold leading-snug text-slate-900">{t.page.title}</p>
                      <p className="mt-1.5 text-sm">
                        {t.page.teaser}
                        {t.scope && ` Mit ${t.scope.todos} konkreten Anpassungen für ${t.scope.departments} Abteilungen.`}
                        {t.drafts && ` Dazu ausgewertet: ${t.drafts.map((d) => d.title).join("; ")}.`}
                      </p>
                      <Link href={`/leitfaden/${t.page.slug}`} aria-label={`${t.page.button}: ${t.page.title}`} className="mt-3 inline-flex rounded-full bg-slate-900 px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-slate-700 print:hidden">
                        {t.page.button} →
                      </Link>
                    </div>
                  </>
                ) : (
                  <>
                    <div className="mt-3 rounded-2xl bg-slate-50 px-5 py-4">
                      <p className="text-sm font-semibold text-slate-900">Kurz gesagt</p>
                      <ul className="mt-2 list-disc space-y-1.5 pl-5">{t.summary.map((s) => <li key={s}>{s}</li>)}</ul>
                    </div>
                    <Paragraphs items={t.intro} />
                    <Sections topic={t} level={4} />
                    <Additions items={own} />
                    {t.drafts && <Drafts drafts={t.drafts} level={4} />}
                    <Impact impact={t.impact} level={4} label={t.compareLabel ? "Umfang der Anpassung" : undefined} />
                    <Paragraphs items={t.conclusion} />
                  </>
                )}
              </article>
            );
          })}
        </section>
      ))}
    </>
  );
}
