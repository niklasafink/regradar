"use client";

/** Hauptseite der Gesamtübersicht in der Leitfaden-Fassung. */

import { Fragment, useMemo } from "react";
import { Departments } from "@/components/framework-overview";
import { A, Additions, GuideTopics, Mandates, Paragraphs, Summary } from "@/components/guide";
import { PrintButton } from "@/components/print-button";
import { CELL, Grid, H2, hand, SECTION, Timeline } from "@/components/rich-update";
import { Toc } from "@/components/toc";
import { daysUntil, fmtDate } from "@/lib/core";
import type { Guide } from "@/lib/guide";
import type { OverviewData, Source } from "@/lib/overview";

export const DISCLAIMER = "Hinweis zur Erstellung und Haftung: Diese Übersicht wurde mit Unterstützung künstlicher Intelligenz aus den verlinkten Originaldokumenten erstellt. Trotz sorgfältiger Prüfung können Fehler, Auslassungen oder zwischenzeitliche Rechtsänderungen nicht ausgeschlossen werden. Bitte prüfen Sie alle Angaben eigenverantwortlich anhand der Primärquellen. Die Übersicht dient ausschließlich der Information und ersetzt keine Rechtsberatung. Maßgeblich ist allein der Wortlaut der Originaldokumente.";

export function Sources({ items }: { items: Source[] }) {
  const groups = [...new Set(items.map((q) => q.group ?? ""))];
  return (
    <section id="quellen" className={SECTION}>
      <h2 className={H2}>Quellen</h2>
      {groups.map((g) => (
        <Fragment key={g}>
          {g && <h3 className="mt-5 text-sm font-semibold text-slate-900">{g}</h3>}
          <ul className="mt-2 list-disc space-y-1.5 pl-6 text-sm">
            {items.filter((q) => (q.group ?? "") === g).map((q) => (
              <li key={q.url}><a href={q.url} rel="noopener nofollow" target="_blank" className={`break-words ${A}`}>{q.label}</a></li>
            ))}
          </ul>
        </Fragment>
      ))}
    </section>
  );
}

export function FrameworkGuide({ data, guide }: { data: OverviewData; guide: Guide }) {
  const base = data.base!;
  // Nur Termine aus den Rechtstexten, an denen die Bank handeln muss.
  const upcoming = base.timeline.filter((t) => daysUntil(t.date) >= 0);
  const graphic = upcoming
    .filter((t, i, all) => t.short && all.findIndex((x) => x.date === t.date) === i)
    .slice(0, 7)
    .map((t) => ({ date: t.date, label: t.short!, kind: "schritt" as const }));
  const toc = useMemo(
    () => [
      { id: "kurz", label: "Kurz gesagt" },
      { id: "neu", label: guide.changesTitle ? "Worauf es ankommt" : "Was sich ändert" },
      { id: "worum", label: "Worum es geht" },
      { id: "relevanz", label: "Für wen" },
      { id: "zeitplan", label: "Bis wann" },
      { id: "abteilungen", label: "Abteilungen" },
      ...Object.entries(guide.groups).map(([k, label]) => ({ id: `gruppe-${k}`, label })),
      { id: "rechtsakte", label: "RTS, ITS und Leitlinien" },
      { id: "quellen", label: "Quellen" },
    ],
    [guide.groups, guide.changesTitle],
  );
  // Ergänzungen, deren Paket keinem Thema entspricht, dürfen nicht verschwinden.
  const unmatched = data.additions.filter((a) => !guide.topics.some((t) => t.plan === a.package));
  return (
    <>
      <article lang="de" className={`${hand.variable} break-words hyphens-auto [&_li]:min-w-0 mt-5 text-base leading-relaxed text-slate-700`}>
        <Summary items={guide.summary} />
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
          <span>{base.stand && `Stand ${base.stand}`}</span>
          <PrintButton className="rounded-full border border-slate-200 px-3 py-0.5 font-medium text-slate-600 transition-colors hover:border-slate-900 hover:text-slate-900 print:hidden" />
        </div>

        <section id="neu" className={SECTION}>
          <h2 className={H2}>{guide.changesTitle ?? "Was sich gegenüber dem GwG grundlegend ändert"}</h2>
          <Paragraphs items={guide.changes} />
        </section>
        <section id="worum" className={SECTION}>
          <h2 className={H2}>Worum es geht</h2>
          <p className="mt-3">{base.what}</p>
        </section>
        <section id="relevanz" className={SECTION}>
          <h2 className={H2}>Für wen die Pflichten gelten</h2>
          <Grid n={Math.min(base.audience.length, 6)} className="mt-4">
            {base.audience.map((a) => (
              <li key={a.name} className={CELL}>
                <b className="block break-words font-semibold leading-snug text-slate-900">{a.name}</b>
                <p className="mt-1 text-sm text-slate-600">{a.detail}</p>
              </li>
            ))}
          </Grid>
        </section>
        <section id="zeitplan" className={SECTION}>
          <h2 className={H2}>Bis wann die Bank handeln muss</h2>
          {graphic.length >= 2 && <figure className="mt-4"><Timeline items={graphic} seed={7} /></figure>}
          <ul className="mt-4 border-t border-slate-200">
            {upcoming.map((d) => (
              <li key={d.date + d.label} className="grid grid-cols-1 gap-1 border-b border-slate-200 py-3 sm:grid-cols-[9rem_1fr] sm:gap-4">
                <span className="num text-sm font-medium">{fmtDate("de", d.date)}</span>
                <span className="min-w-0 break-words">{d.label}</span>
              </li>
            ))}
          </ul>
        </section>
        <section id="abteilungen" className={SECTION}>
          <h2 className={H2}>Welche Abteilungen was zu tun haben</h2>
          <Departments items={guide.departments} />
        </section>

        <GuideTopics guide={guide} additions={data.additions} />

        {unmatched.length > 0 && (
          <section className={SECTION}>
            <h2 className={H2}>Weitere Ergänzungen</h2>
            <Additions items={unmatched} />
          </section>
        )}

        <section id="rechtsakte" className={SECTION}>
          <h2 className={H2}>RTS, ITS und Leitlinien nach Thema</h2>
          <Mandates rows={guide.mandates} topics={guide.topics} />
        </section>
        <Sources items={data.sources} />
        <p className="mt-10 border-t border-slate-200 pt-4 text-xs leading-relaxed text-slate-500">{DISCLAIMER}</p>
      </article>
      <Toc items={toc} />
    </>
  );
}
