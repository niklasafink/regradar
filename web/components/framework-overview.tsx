"use client";

/** Ansicht „Gesamtübersicht“: alles, was zur Umsetzung eines ganzen Rahmenwerks gehört. */

import Link from "next/link";
import { ChevronDown } from "lucide-react";
import { daysUntil, fmtDate, tx } from "@/lib/core";
import { useStore } from "@/lib/store";
import type { OverviewData } from "@/lib/overview";

const CARD = "rounded-2xl border border-slate-200 bg-white";
const H2 = "text-lg font-semibold tracking-tight";
const LINK = "underline-offset-2 hover:underline";

function Fold({ title, meta, children }: { title: React.ReactNode; meta?: React.ReactNode; children: React.ReactNode }) {
  return (
    <details className={`group ${CARD}`}>
      <summary className="flex cursor-pointer list-none items-start gap-3 px-4 py-3 [&::-webkit-details-marker]:hidden">
        <span className="min-w-0 flex-1">
          <span className="block break-words text-sm font-semibold tracking-tight">{title}</span>
          {meta && <span className="mt-0.5 block text-xs text-slate-500">{meta}</span>}
        </span>
        <ChevronDown aria-hidden className="mt-0.5 size-4 shrink-0 text-slate-400 transition-transform group-open:rotate-180" />
      </summary>
      <div className="border-t border-slate-100 px-4 py-3 text-sm leading-relaxed text-slate-600">{children}</div>
    </details>
  );
}

export function FrameworkOverview({ data, providerSlug }: { data: OverviewData; providerSlug: string }) {
  const { lang } = useStore();
  const L = (de: string, en: string) => (lang === "de" ? de : en);
  const { base } = data;
  const packageTitles = new Set(base?.packages.map((p) => p.title));
  // Ergänzungen ohne passendes Paket bekommen eigene Pakete am Ende.
  const packages = base
    ? [
        ...base.packages,
        ...[...new Set(data.additions.map((a) => a.package))]
          .filter((t) => !packageTitles.has(t))
          .map((title) => ({ title, refs: "", obligations: [], steps: [], documents: [], departments: [] })),
      ]
    : [];
  const upcoming = data.dates.filter((d) => daysUntil(d.date) >= 0);
  const past = data.dates.filter((d) => daysUntil(d.date) < 0).reverse();
  const toc = [
    ["worum", L("Worum es geht", "Scope")],
    ...(base?.audience.length || data.audience.length ? [["wer", L("Wer ist betroffen", "Who is affected")]] : []),
    ...(base ? [["pakete", L("Umsetzungsplan", "Implementation plan")]] : []),
    ...(data.dates.length ? [["termine", L("Termine", "Dates")]] : []),
    ...(data.acts.length || base?.mandates.length ? [["rechtsakte", L("RTS, ITS und Leitlinien", "RTS, ITS and guidelines")]] : []),
    ...(data.analyses.length || data.others.length ? [["meldungen", L("Aus den Meldungen", "From the updates")]] : []),
  ];

  const dateRow = (d: OverviewData["dates"][number], i: number) => (
    <li key={i} className="grid gap-x-4 px-4 py-2 sm:grid-cols-[6.5rem_6.5rem_1fr]">
      <span className="num text-xs font-medium leading-5 text-slate-900">{fmtDate(lang, d.date)}</span>
      <span className="text-xs leading-5 text-slate-400">{d.ref}</span>
      {d.href ? (
        <Link href={d.href} className={`break-words text-sm leading-5 text-slate-700 ${LINK}`}>{tx(lang, d.label)}</Link>
      ) : (
        <span className="break-words text-sm leading-5 text-slate-700">{tx(lang, d.label)}</span>
      )}
    </li>
  );

  return (
    <div className="mt-6 max-w-4xl">
      <p className="text-sm leading-relaxed text-slate-500">
        {base
          ? L(`Umsetzung des gesamten Rahmenwerks. Der Umsetzungsplan stammt aus dem Rechtstext (Stand ${base.stand}). Termine, Rechtsakte und Meldungen ergänzt jede neue Meldung automatisch.`,
              `Implementing the whole framework. The plan is based on the legal text (as of ${base.stand}). Dates, acts and updates grow with every new release.`)
          : L("Alles Erfasste zu diesem Rahmenwerk. Die Übersicht ergänzt jede neue Meldung automatisch. Ein Umsetzungsplan aus dem Rechtstext liegt hier noch nicht vor.",
              "Everything recorded for this framework. It grows with every new release. There is no implementation plan from the legal text yet.")}
      </p>

      <nav aria-label={L("Inhalt", "Contents")} className="mt-3 flex flex-wrap gap-1.5">
        {toc.map(([id, label]) => (
          <a key={id} href={`#${id}`} className="rounded-full border border-slate-200 bg-white px-3 py-1 text-xs font-medium text-slate-600 hover:border-slate-900 hover:text-slate-900">
            {label}
          </a>
        ))}
      </nav>

      <section id="worum" className="mt-8 scroll-mt-24">
        <h2 className={H2}>{L("Worum es geht", "Scope")}</h2>
        <div className="mt-2 space-y-3 text-sm leading-relaxed text-slate-600">
          {base ? <p>{base.what}</p> : data.about.map((a, i) => <p key={i}>{tx(lang, a)}</p>)}
        </div>
      </section>

      {(base?.audience.length || data.audience.length) ? (
        <section id="wer" className="mt-8 scroll-mt-24">
          <h2 className={H2}>{L("Wer ist betroffen", "Who is affected")}</h2>
          <ul className={`mt-3 divide-y divide-slate-100 ${CARD}`}>
            {(base?.audience ?? data.audience).map((a) => (
              <li key={a.name} className="grid gap-x-4 px-4 py-2.5 sm:grid-cols-[12rem_1fr]">
                <span className="break-words text-sm font-semibold">{a.name}</span>
                <span className="text-sm leading-relaxed text-slate-600">
                  {a.detail}
                  {"href" in a && typeof a.href === "string" && (
                    <> <Link href={a.href} className="text-xs text-slate-400 underline">{L("Quelle: Meldung", "Source: update")}</Link></>
                  )}
                </span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {base && (
        <section id="pakete" className="mt-8 scroll-mt-24">
          <h2 className={H2}>{L("Umsetzungsplan", "Implementation plan")}</h2>
          <div className="mt-3 space-y-2">
            {packages.map((p, i) => {
              const mandates = base.mandates.filter((m) => m.package === p.title);
              const added = data.additions.filter((a) => a.package === p.title);
              return (
                <Fold
                  key={p.title}
                  title={`${i + 1}. ${p.title}`}
                  meta={[p.refs, added.length && L(`${added.length} Ergänzung(en)`, `${added.length} addition(s)`)].filter(Boolean).join(", ")}
                >
                  {p.obligations.length > 0 && (
                    <>
                      <h3 className="font-semibold text-slate-900">{L("Was gilt", "Requirements")}</h3>
                      <ul className="mt-1 list-disc space-y-1 pl-5">
                        {p.obligations.map((s) => <li key={s}>{s}</li>)}
                      </ul>
                      <h3 className="mt-3 font-semibold text-slate-900">{L("Zu tun", "To do")}</h3>
                      <ul className="mt-1 list-disc space-y-1 pl-5">
                        {p.steps.map((s) => <li key={s}>{s}</li>)}
                      </ul>
                    </>
                  )}
                  {added.map((a) => (
                    <div key={a.href + a.obligations[0]} className="mt-3 rounded-xl bg-slate-50 px-3 py-2.5">
                      <p className="text-xs text-slate-500">
                        {L("Ergänzt am", "Added")} {fmtDate(lang, a.d)}
                        {a.status === "Entwurf" && <span className="font-semibold text-slate-900">, {L("Entwurf, noch nicht verbindlich", "draft, not yet binding")}</span>}
                        {": "}
                        <Link href={a.href} className="underline">{tx(lang, a.ti)}</Link>
                      </p>
                      <ul className="mt-1.5 list-disc space-y-1 pl-5">
                        {a.obligations.map((s) => <li key={s}>{s}</li>)}
                      </ul>
                      {a.steps.length > 0 && (
                        <>
                          <h3 className="mt-2 font-semibold text-slate-900">{L("Zusätzlich zu tun", "Additional actions")}</h3>
                          <ul className="mt-1 list-disc space-y-1 pl-5">
                            {a.steps.map((s) => <li key={s}>{s}</li>)}
                          </ul>
                        </>
                      )}
                    </div>
                  ))}
                  {p.documents.length > 0 && (
                    <p className="mt-3"><span className="font-semibold text-slate-900">{L("Dokumente und Nachweise", "Documents")}:</span> {p.documents.join(", ")}</p>
                  )}
                  {p.departments.length > 0 && (
                    <p className="mt-1.5"><span className="font-semibold text-slate-900">{L("Zuständig", "Owners")}:</span> {p.departments.join(", ")}</p>
                  )}
                  {mandates.length > 0 && (
                    <p className="mt-1.5">
                      <span className="font-semibold text-slate-900">{L("Dazu noch Vorgaben", "Further measures")}:</span>{" "}
                      <a href="#rechtsakte" className="underline">{mandates.length} {L("Aufträge im Rechtstext", "mandates")}</a>
                    </p>
                  )}
                </Fold>
              );
            })}
          </div>
          {base.open?.length ? (
            <p className="mt-3 text-xs leading-relaxed text-slate-500">{L("Offen laut Rechtstext", "Open points")}: {base.open.join(" ")}</p>
          ) : null}
          <p className="mt-3 text-xs leading-relaxed text-slate-500">
            {L("Mit KI aus dem Rechtstext erstellt, keine Rechtsberatung. Maßgeblich ist der Wortlaut", "AI-generated from the legal text, not legal advice. The legal text prevails")}:{" "}
            {base.sources.map((s) => (
              <a key={s.url} href={s.url} target="_blank" rel="noopener noreferrer" className="mr-2 underline">{s.label} ↗</a>
            ))}
          </p>
        </section>
      )}

      {data.dates.length > 0 && (
        <section id="termine" className="mt-8 scroll-mt-24">
          <h2 className={H2}>{L("Fristen und Geltungsbeginn", "Deadlines and application dates")}</h2>
          {upcoming.length > 0 && <ul className={`mt-3 divide-y divide-slate-100 ${CARD}`}>{upcoming.map(dateRow)}</ul>}
          {past.length > 0 && (
            <div className="mt-2">
              <Fold title={L(`Vergangene Termine (${past.length})`, `Past dates (${past.length})`)}>
                <ul className="-mx-4 divide-y divide-slate-100">{past.map(dateRow)}</ul>
              </Fold>
            </div>
          )}
        </section>
      )}

      {(data.acts.length > 0 || !!base?.mandates.length) && (
        <section id="rechtsakte" className="mt-8 scroll-mt-24">
          <h2 className={H2}>{L("RTS, ITS und Leitlinien", "RTS, ITS and guidelines")}</h2>
          {data.acts.length > 0 && (
            <ul className={`mt-3 divide-y divide-slate-100 ${CARD}`}>
              {data.acts.map((a) => (
                <li key={a.id} className="px-4 py-2.5">
                  <Link href={`/r/${providerSlug}/f/${a.id}`} className={`break-words text-sm font-semibold ${LINK}`}>{tx(lang, a.n)}</Link>
                  <p className="num break-words text-xs text-slate-400">{a.ref}</p>
                  {a.latest && (
                    <p className="mt-1 text-xs text-slate-600">
                      {L("Neueste Meldung", "Latest")} {fmtDate(lang, a.latest.d)}:{" "}
                      <Link href={a.latest.href} className="underline">{tx(lang, a.latest.ti)}</Link>
                    </p>
                  )}
                </li>
              ))}
            </ul>
          )}
          {!!base?.mandates.length && (
            <div className="mt-2">
              <Fold title={L(`Aufträge im Rechtstext (${base.mandates.length})`, `Mandates in the legal text (${base.mandates.length})`)}>
                <ul className="-mx-4 divide-y divide-slate-100">
                  {base.mandates.map((m, i) => (
                    <li key={i} className="px-4 py-2">
                      <p className="break-words text-slate-900">{m.title}</p>
                      <p className="text-xs text-slate-500">
                        {[m.type, m.body, m.ref, m.due && `${L("bis", "by")} ${fmtDate(lang, m.due)}`].filter(Boolean).join(", ")}
                      </p>
                    </li>
                  ))}
                </ul>
              </Fold>
            </div>
          )}
        </section>
      )}

      {(data.analyses.length > 0 || data.others.length > 0) && (
        <section id="meldungen" className="mt-8 scroll-mt-24">
          <h2 className={H2}>{L("Umsetzungspunkte aus den Meldungen", "Actions from the updates")}</h2>
          <div className="mt-3 space-y-2">
            {data.analyses.map((m) => (
              <Fold key={m.href} title={tx(lang, m.ti)} meta={[fmtDate(lang, m.d), m.owner && tx(lang, m.owner)].filter(Boolean).join(", ")}>
                {m.areas.map((a) => (
                  <div key={a.area} className="mb-3">
                    <h3 className="font-semibold text-slate-900">{a.area}</h3>
                    <ul className="mt-1 list-disc space-y-1 pl-5">
                      {a.items.map((x) => (
                        <li key={x.name}><span className="font-medium text-slate-900">{x.name}.</span> {x.change}</li>
                      ))}
                    </ul>
                  </div>
                ))}
                <Link href={m.href} className="text-xs font-medium text-slate-900 underline">
                  {L("Impact-Analyse mit Umsetzungsschritten", "Impact analysis with steps")} →
                </Link>
              </Fold>
            ))}
            {data.others.length > 0 && (
              <Fold title={L(`Weitere Meldungen ohne Impact-Analyse (${data.others.length})`, `Further updates without analysis (${data.others.length})`)}>
                <ul className="space-y-1.5">
                  {data.others.map((m) => (
                    <li key={m.href}>
                      <span className="num text-xs text-slate-400">{fmtDate(lang, m.d)}</span>{" "}
                      <Link href={m.href} className={`text-slate-700 ${LINK}`}>{tx(lang, m.ti)}</Link>
                    </li>
                  ))}
                </ul>
              </Fold>
            )}
          </div>
        </section>
      )}
    </div>
  );
}
