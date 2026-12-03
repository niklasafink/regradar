"use client";

/** Unterseite eines Themas: gleiches Format wie die Hauptseite, dazu Einstieg und Fazit. */

import { useMemo } from "react";
import { DISCLAIMER, Sources } from "@/components/framework-guide";
import { Additions, Drafts, Impact, Mandates, Paragraphs, Sections, Summary, U } from "@/components/guide";
import { H2, SECTION } from "@/components/rich-update";
import { Toc } from "@/components/toc";
import type { GuideMandate, GuideTopic } from "@/lib/guide";
import type { PlanAddition, Source } from "@/lib/overview";

export function GuidePageBody({ topic, mandates, additions, sources }: {
  topic: GuideTopic; mandates: GuideMandate[]; additions: PlanAddition[]; sources: Source[];
}) {
  const toc = useMemo(
    () => [
      { id: "kurz", label: "Kurz gesagt" },
      ...topic.sections.map((s, i) => ({ id: `abschnitt-${i + 1}`, label: s.heading })),
      { id: "impact", label: "Impact-Analyse" },
      ...(topic.drafts ? [{ id: "entwuerfe", label: "Entwürfe der AMLA" }] : []),
      { id: "fazit", label: "Fazit" },
      ...(mandates.length ? [{ id: "rechtsakte", label: "RTS, ITS und Leitlinien" }] : []),
      { id: "quellen", label: "Quellen" },
    ],
    [topic, mandates.length],
  );
  return (
    <>
      <div className="mt-5 text-base leading-relaxed text-slate-700 [&_#quellen_h2]:underline [&_#quellen_h2]:decoration-1 [&_#quellen_h2]:underline-offset-4">
        <Summary items={topic.summary} />
        <Paragraphs items={topic.intro} />
        <Sections topic={topic} level={2} />
        <Additions items={additions} />
        <Impact impact={topic.impact} level={2} label={topic.compareLabel ? "Umfang der Anpassung" : undefined} />
        {topic.drafts && <Drafts drafts={topic.drafts} level={2} />}
        <section id="fazit" className={SECTION}>
          <h2 className={`${H2} ${U}`}>Fazit</h2>
          <Paragraphs items={topic.conclusion} />
        </section>
        {mandates.length > 0 && (
          <section id="rechtsakte" className={SECTION}>
            <h2 className={`${H2} ${U}`}>RTS, ITS und Leitlinien zum Thema</h2>
            <Mandates rows={mandates} topics={[topic]} />
          </section>
        )}
        <Sources items={sources} />
        <p className="mt-10 border-t border-slate-200 pt-4 text-xs leading-relaxed text-slate-500">{DISCLAIMER}</p>
      </div>
      <Toc items={toc} />
    </>
  );
}
