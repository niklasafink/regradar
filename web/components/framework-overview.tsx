"use client";

/** Ansicht „Gesamtübersicht“: Aufbau wie die Meldungs-Detailseite (/u/…): Kurz gesagt,
    Eckdaten, Abschnitte, Quellen, Gliederung rechts. Nichts zum Aufklappen. */

import Link from "next/link";
import { useMemo } from "react";
import { FrameworkGuide } from "@/components/framework-guide";
import { PrintButton } from "@/components/print-button";
import { CELL, Grid, H2, hand, ImpactGroup, LOAD_PILL, PILL, SECTION, STATUS_PILL, Timeline } from "@/components/rich-update";
import { Toc } from "@/components/toc";
import { daysUntil, fmtDate, tx } from "@/lib/core";
import { useStore } from "@/lib/store";
import type { Department, OverviewData } from "@/lib/overview";

const A = "text-blue-700 underline-offset-2 hover:underline";
const H3 = "font-heading text-lg font-medium tracking-tight text-slate-900";
const ROW = "grid grid-cols-1 gap-1 border-b border-slate-200 py-3 sm:grid-cols-[9rem_1fr] sm:gap-4";

function Bullets({ items }: { items: string[] }) {
  return (
    <ul className="mt-1.5 list-disc space-y-1.5 pl-5">
      {items.map((s) => <li key={s}>{s}</li>)}
    </ul>
  );
}

export function Departments({ items }: { items: Department[] }) {
  return (
    <Grid n={Math.min(items.length, 6)} className="mt-3">
      {items.map((d) => (
        <li key={d.name} className={CELL}>
          <div className="flex flex-wrap-reverse items-start gap-x-3 gap-y-1">
            <b className="min-w-0 break-words font-semibold leading-snug text-slate-900">{d.name.replace(/\s*\/\s*/g, " / ")}</b>
            <span className={`${PILL} ml-auto whitespace-nowrap ${LOAD_PILL[d.workload]}`}>Aufwand {d.workload}</span>
          </div>
          <p className="mt-1 text-sm text-slate-600">{d.detail}</p>
        </li>
      ))}
    </Grid>
  );
}

export function FrameworkOverview(props: { data: OverviewData; providerSlug: string }) {
  return props.data.guide ? <FrameworkGuide data={props.data} guide={props.data.guide} /> : <FrameworkPlan {...props} />;
}

function FrameworkPlan({ data, providerSlug }: { data: OverviewData; providerSlug: string }) {
  const { lang } = useStore();
  const L = (de: string, en: string) => (lang === "de" ? de : en);
  const { base } = data;
  // Nur Anstehendes: Die Historie steht in der Chronologie.
  const upcoming = data.dates.filter((d) => daysUntil(d.date) >= 0);
  const next = upcoming[0];

  const summary = base?.summary?.length
    ? base.summary
    : [
        ...data.about.slice(0, 1).map((a) => tx(lang, a)),
        ...(next ? [`${L("Nächster Termin", "Next date")}: ${fmtDate(lang, next.date)}, ${tx(lang, next.label)}.`] : []),
      ];
  const facts = [
    { label: L("Rechtsgrundlage", "Legal basis"), value: data.ref },
    ...(next ? [{ label: L("Nächster Termin", "Next date"), value: fmtDate(lang, next.date) }] : []),
    ...(base ? [{ label: L("Umsetzungspakete", "Work packages"), value: String(base.packages.length) }] : []),
    ...(base?.mandates.length ? [{ label: L("RTS, ITS, Leitlinien u. a.", "RTS, ITS, guidelines"), value: String(base.mandates.length) }] : []),
    { label: L("Meldungen", "Updates"), value: String(data.updates.length) },
    ...(base ? [{ label: L("Stand Umsetzungsplan", "Plan as of"), value: base.stand }] : []),
  ].filter((f) => f.value);
  const audience: { name: string; detail: string; status?: keyof typeof STATUS_PILL; href?: string }[] =
    base?.audience ?? data.audience;
  const packages = base
    ? [
        ...base.packages,
        // Ergänzungen ohne passendes Paket bekommen eigene Pakete am Ende.
        ...[...new Set(data.additions.map((a) => a.package))]
          .filter((t) => !base.packages.some((p) => p.title === t))
          .map((title) => ({ title, refs: "", obligations: [], departments: [], impact: undefined })),
      ]
    : [];
  // Grafik nur mit Kurzlabels und höchstens sieben Terminen, sonst unlesbar; die Liste darunter ist vollständig.
  const graphic = (base?.timeline ?? [])
    .filter((t, i, all) => t.short && all.findIndex((x) => x.date === t.date) === i && daysUntil(t.date) >= 0)
    .slice(0, 7)
    .map((t) => ({ date: t.date, label: t.short!, kind: "schritt" as const }));
  const { updates } = data;

  const sections = [
    ["kurz", L("Kurz gesagt", "In short"), true],
    ["relevanz", L("Für wen relevant", "Who is affected"), audience.length > 0 || !!base?.departments?.length],
    ["worum", L("Worum es geht", "Scope"), true],
    ["zeitplan", L("Zeitplan", "Timeline"), upcoming.length > 0],
    ["pakete", L("Umsetzungsplan", "Implementation plan"), !!base],
    ["rechtsakte", L("RTS, ITS und Leitlinien", "RTS, ITS and guidelines"), data.acts.length > 0 || !!base?.mandates.length],
    ["meldungen", L("Aus den Meldungen", "From the updates"), updates.length > 0],
    ["quellen", L("Quellen", "Sources"), data.sources.length > 0],
  ] as const;
  const tocKey = sections.filter((s) => s[2]).map((s) => `${s[0]}:${s[1]}`).join("|");
  // Stabil halten, sonst meldet sich der Beobachter der Gliederung bei jedem Render neu an.
  const toc = useMemo(
    () => tocKey.split("|").map((x) => ({ id: x.split(":")[0], label: x.slice(x.indexOf(":") + 1) })),
    [tocKey],
  );

  return (
    <>
      <article className={`${hand.variable} mt-5 text-base leading-relaxed text-slate-700`}>
        <section id="kurz" className="scroll-mt-24 rounded-2xl bg-slate-50 px-5 py-4" aria-label={L("Kurz gesagt", "In short")}>
          <h2 className="text-sm font-semibold tracking-tight text-slate-900">{L("Kurz gesagt", "In short")}</h2>
          <Bullets items={summary} />
        </section>

        <dl className="mt-4 overflow-hidden rounded-2xl border border-slate-200 text-sm">
          <div className="-mb-px -mr-px grid grid-cols-2 md:flex">
            {facts.map((f) => (
              <div key={f.label} className="border-b border-r border-slate-100 px-3 py-2 md:flex-auto">
                <dt className="text-xs text-slate-500">{f.label}</dt>
                <dd className="mt-0.5 break-words leading-snug text-slate-900">{f.value}</dd>
              </div>
            ))}
          </div>
        </dl>
        <div className="mt-3 flex justify-end text-xs print:hidden">
          <PrintButton className="rounded-full border border-slate-200 px-3 py-0.5 font-medium text-slate-600 transition-colors hover:border-slate-900 hover:text-slate-900" />
        </div>

        {(audience.length > 0 || !!base?.departments?.length) && (
          <section id="relevanz" className={SECTION}>
            <h2 className={H2}>{L("Für wen relevant", "Who is affected")}</h2>
            <Grid n={Math.min(audience.length, 6)} className="mt-4">
              {audience.map((a) => (
                <li key={a.name} className={CELL}>
                  <div className="flex flex-wrap-reverse items-start gap-x-3 gap-y-1">
                    <b className="min-w-0 break-words font-semibold leading-snug text-slate-900">{a.name}</b>
                    {a.status && <span className={`${PILL} ml-auto whitespace-nowrap ${STATUS_PILL[a.status]}`}>{a.status}</span>}
                  </div>
                  <p className="mt-1 text-sm text-slate-600">
                    {a.detail}
                    {a.href && <> <Link href={a.href} className={A}>{L("Zur Meldung", "To the update")}</Link></>}
                  </p>
                </li>
              ))}
            </Grid>
            {!!base?.departments?.length && (
              <>
                <h3 className={`mt-6 ${H3}`}>{L("Betroffene Abteilungen", "Departments affected")}</h3>
                <Departments items={base.departments} />
              </>
            )}
          </section>
        )}

        <section id="worum" className={SECTION}>
          <h2 className={H2}>{L("Worum es geht", "Scope")}</h2>
          <div className="mt-3 space-y-3">
            {base ? <p>{base.what}</p> : data.about.map((a, i) => <p key={i}>{tx(lang, a)}</p>)}
          </div>
        </section>

        {upcoming.length > 0 && (
          <section id="zeitplan" className={SECTION}>
            <h2 className={H2}>{L("Zeitplan", "Timeline")}</h2>
            {graphic.length >= 2 && (
              <figure className="mt-4">
                <Timeline items={graphic} seed={7} />
                <figcaption className="mt-2 text-sm text-slate-500">
                  {L("Die nächsten Termine aus dem Rechtstext. Die Liste darunter enthält alle anstehenden Termine.", "Next dates from the legal text. The list below has all upcoming dates.")}
                </figcaption>
              </figure>
            )}
            <ul className="mt-4 border-t border-slate-200">
              {upcoming.map((d, i) => (
                <li key={i} className={ROW}>
                  <span className="text-sm">
                    <span className="num block font-medium">{fmtDate(lang, d.date)}</span>
                    {d.ref}
                  </span>
                  {d.href ? (
                    <Link href={d.href} className="min-w-0 break-words underline-offset-2 hover:underline">{tx(lang, d.label)}</Link>
                  ) : (
                    <span className="min-w-0 break-words">{tx(lang, d.label)}</span>
                  )}
                </li>
              ))}
            </ul>
          </section>
        )}

        {base && (
          <section id="pakete" className={SECTION}>
            <h2 className={H2}>{L("Umsetzungsplan", "Implementation plan")}</h2>
            {packages.map((p, i) => {
              const mandates = base.mandates.filter((m) => m.package === p.title);
              return (
                <div key={p.title} className="mt-12 border-t border-slate-200 pt-6 first-of-type:mt-6">
                  <h3 className="font-heading text-lg font-bold tracking-tight text-slate-900">
                    {i + 1}. {p.title}
                    {p.refs && <span className="font-sans text-sm font-normal tracking-normal text-slate-500"> ({p.refs})</span>}
                  </h3>
                  {p.obligations.length > 0 && (
                    <>
                      <h4 className="mt-3 font-semibold text-slate-900">{L("Was gilt", "Requirements")}</h4>
                      <Bullets items={p.obligations} />
                    </>
                  )}
                  {data.additions.filter((a) => a.package === p.title).map((a) => (
                    <div key={a.href + a.obligations[0]} className="mt-4 rounded-2xl bg-slate-50 px-5 py-4">
                      <p className="text-sm text-slate-500">
                        {L("Ergänzt am", "Added")} {fmtDate(lang, a.d)}
                        {a.status === "Entwurf" && <b className="font-semibold text-slate-900">, {L("Entwurf, noch nicht verbindlich", "draft, not yet binding")}</b>}
                        {": "}
                        <Link href={a.href} className={A}>{tx(lang, a.ti)}</Link>
                      </p>
                      <Bullets items={a.obligations} />
                      {a.steps.length > 0 && (
                        <>
                          <h4 className="mt-3 font-semibold text-slate-900">{L("Zusätzlich zu tun", "Additional actions")}</h4>
                          <Bullets items={a.steps} />
                        </>
                      )}
                    </div>
                  ))}
                  {p.impact && (
                    <>
                      <ImpactGroup title={L("Kontrollen", "Controls")} items={p.impact.controls} />
                      <ImpactGroup title={L("Prozesse", "Processes")} items={p.impact.processes} />
                      <ImpactGroup title="Policies" items={p.impact.policies} />
                      <ImpactGroup title={L("IT und Daten", "IT and data")} items={p.impact.systems} />
                    </>
                  )}
                  {p.departments.length > 0 && (
                    <>
                      <h4 className="mt-8 font-heading text-lg font-medium tracking-tight text-slate-900">{L("Betroffene Abteilungen", "Departments affected")}</h4>
                      <Departments items={p.departments} />
                    </>
                  )}
                  {mandates.length > 0 && (
                    <p className="mt-4 text-sm">
                      <b className="font-semibold text-slate-900">{L("Dazu RTS, ITS und Leitlinien", "Related RTS, ITS and guidelines")}:</b>{" "}
                      {mandates.map((m) => `${m.type} (${m.act} ${m.ref})`).join(", ")}, <a href="#rechtsakte" className={A}>{L("Stand in der Liste", "status in the list")}</a>
                    </p>
                  )}
                </div>
              );
            })}
          </section>
        )}

        {(data.acts.length > 0 || !!base?.mandates.length) && (
          <section id="rechtsakte" className={SECTION}>
            <h2 className={H2}>{L("RTS, ITS und Leitlinien", "RTS, ITS and guidelines")}</h2>
            {!!base?.mandates.length && (
              <>
                <p className="mt-2 text-sm text-slate-500">
                  {L("Alle Vorgaben, die laut den Rechtsakten zusätzlich ergehen sollen oder können, mit dem Stand aus unseren Meldungen. Sie zeigen, was Ihr Institut zusätzlich zum Basisrechtsakt umsetzen oder beobachten muss.",
                     "All further measures the legal acts require or allow, with the status from our updates: what to implement or monitor on top of the basic act.")}
                </p>
                {(["erlassen", "Entwurf vorgelegt", "Konsultation", undefined] as const).map((state) => {
                  const rows = base.mandates.filter((m) => m.status === state);
                  if (!rows.length) return null;
                  const title = {
                    erlassen: L("Erlassen", "Adopted"),
                    "Entwurf vorgelegt": L("Finaler Entwurf vorgelegt, noch nicht erlassen", "Final draft submitted"),
                    Konsultation: L("Entwurf in oder nach Konsultation", "Consultation draft"),
                    offen: L("Noch ohne Entwurf in unseren Meldungen", "No draft in our updates yet"),
                  }[state ?? "offen"];
                  return (
                    <div key={title} className="mt-8">
                      <h3 className={H3}>{title} ({rows.length})</h3>
                      <ul className="mt-3 border-t border-slate-200">
                        {rows.map((m) => (
                          <li key={`${m.act}${m.ref}${m.title}`} className={ROW}>
                            <span className="min-w-0 break-words text-sm text-slate-500">
                              <b className="block font-semibold text-slate-900">{m.type}</b>
                              {m.act} {m.ref}
                            </span>
                            <div className="min-w-0">
                              <b className="block font-heading font-semibold text-slate-900">{m.title}</b>
                              <p className="text-sm">{[m.body, m.due && `${L("Termin laut Rechtsakt", "due")} ${fmtDate(lang, m.due)}`, m.note].filter(Boolean).join(", ")}</p>
                              {m.slug && data.linked[m.slug] && (
                                <p className="text-sm"><Link href={data.linked[m.slug].href} className={A}>{tx(lang, data.linked[m.slug].ti)} ({fmtDate(lang, data.linked[m.slug].d)})</Link></p>
                              )}
                            </div>
                          </li>
                        ))}
                      </ul>
                    </div>
                  );
                })}
              </>
            )}
            {data.acts.length > 0 && (
              <>
                {!!base && <h3 className={`mt-8 ${H3}`}>{L("Bestehende Leitlinien und RTS mit eigener Seite", "Existing guidelines and RTS with their own page")}</h3>}
                <ul className="mt-3 border-t border-slate-200">
                  {data.acts.map((a) => (
                    <li key={a.id} className={ROW}>
                      <span className="num min-w-0 break-words text-sm text-slate-500">{a.ref}</span>
                      <div className="min-w-0">
                        <Link href={`/r/${providerSlug}/f/${a.id}`} className="block font-heading font-semibold text-slate-900 underline-offset-2 hover:underline">{tx(lang, a.n)}</Link>
                        {a.latest && (
                          <p>{L("Neueste Meldung", "Latest")} {fmtDate(lang, a.latest.d)}: <Link href={a.latest.href} className={A}>{tx(lang, a.latest.ti)}</Link></p>
                        )}
                      </div>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </section>
        )}

        {updates.length > 0 && (
          <section id="meldungen" className={SECTION}>
            <h2 className={H2}>{L("Aus den Meldungen", "From the updates")}</h2>
            <ul className="mt-3 border-t border-slate-200">
              {updates.map((m) => (
                <li key={m.href} className={ROW}>
                  <span className="text-sm text-slate-500">
                    <span className="num block">{fmtDate(lang, m.d)}</span>
                    {m.owner && tx(lang, m.owner)}
                  </span>
                  <div className="min-w-0">
                    <Link href={m.href} className="block font-heading font-semibold text-slate-900 underline-offset-2 hover:underline">{tx(lang, m.ti)}</Link>
                  </div>
                </li>
              ))}
            </ul>
          </section>
        )}

        {data.sources.length > 0 && (
          <section id="quellen" className={SECTION}>
            <h2 className={H2}>{L("Quellen", "Sources")}</h2>
            <ol className="mt-3 list-decimal space-y-1.5 pl-6 text-sm">
              {data.sources.map((q) => (
                <li key={q.url}>
                  <a href={q.url} rel="noopener nofollow" target="_blank" className={`break-words ${A}`}>{q.label}</a>
                </li>
              ))}
            </ol>
          </section>
        )}

        <p className="mt-10 border-t border-slate-200 pt-4 text-xs leading-relaxed text-slate-500">
          {L("Hinweis zur Erstellung und Haftung: Diese Übersicht wurde mit Unterstützung künstlicher Intelligenz aus den verlinkten Originaldokumenten erstellt. Trotz sorgfältiger Prüfung können Fehler, Auslassungen oder zwischenzeitliche Rechtsänderungen nicht ausgeschlossen werden. Bitte prüfen Sie alle Angaben eigenverantwortlich anhand der Primärquellen. Die Übersicht dient ausschließlich der Information und ersetzt keine Rechtsberatung. Maßgeblich ist allein der Wortlaut der Originaldokumente.",
             "Created with the help of artificial intelligence from the linked original documents. Errors, omissions or later changes in law cannot be ruled out. Check all statements against the primary sources. Information only, not legal advice. The original documents prevail.")}
        </p>
      </article>
      <Toc items={toc} />
    </>
  );
}
