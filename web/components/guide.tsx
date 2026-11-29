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
const H3 = "font-heading text-lg font-bold tracking-tight text-slate-900";
const H4 = "font-heading mt-6 text-base font-semibold tracking-tight text-slate-900";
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
          <Tag className={level === 2 ? H2 : H4}>{s.heading}<Refs refs={s.refs} /></Tag>
          <Paragraphs items={s.rule.map((p) => p.t)} />
          {s.new.map((p, n) => (
            <p key={p} className="mt-3">
              {n === 0 && <b className="font-semibold text-slate-900">Im Vergleich zu heute: </b>}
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

/** Einordnung und Anpassungsbedarf, je Abteilung gruppiert. */
export function Impact({ impact, level }: { impact: GuideTopic["impact"]; level: 2 | 4 }) {
  const Tag = level === 2 ? "h2" : "h4";
  const departments = [...new Set(impact.rows.map((r) => r.department))];
  return (
    <section id={level === 2 ? "impact" : undefined} className={level === 2 ? SECTION : undefined}>
      <Tag className={level === 2 ? H2 : H4}>Impact-Analyse</Tag>
      <p className="mt-2 flex flex-wrap gap-2">
        <span className={`${PILL} border border-slate-300 text-slate-700`}>Gegenüber heute: {impact.verdict}</span>
        <span className={`${PILL} ${LOAD_PILL[impact.effort]}`}>Aufwand {impact.effort}</span>
      </p>
      <p className="mt-3">{impact.text}</p>
      {departments.length > 0 && (
        <table className={TABLE}>
          <thead className="hidden sm:table-header-group">
            <tr><th className={`${TH} w-[27%]`}>Abteilung</th><th className={`${TH} w-[14%]`}>Bereich</th><th className={TH}>Anpassung</th></tr>
          </thead>
          <tbody className={TBODY}>
            {departments.map((d) => {
              const rows = impact.rows.filter((r) => r.department === d)
                .sort((a, b) => AREAS.indexOf(a.area) - AREAS.indexOf(b.area));
              return (
                <Fragment key={d}>
                  {rows.map((r, i) => (
                    <tr key={r.todo} className={TR}>
                      {i === 0 && <th scope="rowgroup" rowSpan={rows.length} className={`${CELL} text-left font-semibold text-slate-900 max-sm:pt-3`}>{d}</th>}
                      <td className={`${CELL} text-slate-500`}>{r.area}</td>
                      <td className={`${CELL} max-sm:!border-b`}>{r.todo}</td>
                    </tr>
                  ))}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      )}
    </section>
  );
}

const STATE: Record<string, string> = {
  erlassen: "erlassen", "Entwurf vorgelegt": "finaler Entwurf vorgelegt", Konsultation: "Konsultationsentwurf",
};

/** Übersicht der RTS, ITS und Leitlinien nach Thema. */
export function Mandates({ rows, topics }: { rows: GuideMandate[]; topics: Pick<GuideTopic, "id" | "title">[] }) {
  return (
    <table className={TABLE}>
      <thead className="hidden sm:table-header-group">
        <tr><th className={TH}>Gegenstand</th><th className={`${TH} w-1/4`}>Art und Grundlage</th><th className={`${TH} w-1/4`}>Stand und Termin</th></tr>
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
                    {[STATE[m.status ?? ""] ?? "offen", m.due && `Termin ${fmtDate("de", m.due)}`, m.note].filter(Boolean).join(", ")}
                  </td>
                </tr>
              ))}
            </Fragment>
          );
        })}
      </tbody>
    </table>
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
                    <p className="mt-4">
                      <Link href={`/leitfaden/${t.page.slug}`} className="font-heading font-semibold text-blue-700 underline-offset-2 hover:underline">
                        {t.page.title} →
                      </Link>
                    </p>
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
                    <Impact impact={t.impact} level={4} />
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
