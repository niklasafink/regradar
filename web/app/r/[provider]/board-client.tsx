"use client";

import Link from "next/link";
import { useState } from "react";
import { AuthorityLogo, FRAMEWORK_AUTH } from "@/components/authority-logo";
import { Chrome, Footer } from "@/components/chrome";
import { SearchBox } from "@/components/search";
import type { Provider, Topic, Txt } from "@/lib/base";
import { daysAgo, fmtDate, tx } from "@/lib/core";
import { useStore } from "@/lib/store";
import { RelevanceChip } from "@/components/relevance-chip";
import { activeName, hasProfile, relMatches, useMe, useRelevance, useRelFilter } from "@/lib/relevanceClient";
import { RelevanceFilter } from "@/components/relevance-filter";
import { JurFilter, jurMatches } from "@/components/jur-filter";
import { isNational, jurMatches as matchesJur } from "@/lib/juris";

/** Rahmenwerk-Kachel mit den angezeigten Feldern (vom Server vorbereitet). */
export interface BoardFramework {
  id: string; n: Txt; ref: string; jur: string; latest: string;
  /** Ziel der Kachel (eigene Zielgruppe oder kanonische Seite). */
  href: string;
  /** Anzahl Updates und Quelle des neuesten Updates (für das Logo). */
  count: number; src?: string;
  kids: { id: string; jur: string; n: Txt; sn?: Txt }[];
}

/** Vom Server vorbereitete Daten (siehe page.tsx), damit das Client-Bundle
    ohne data.ts/live.json auskommt. */
export interface BoardProps {
  p: Provider;
  frameworkCount: number;
  totalUpdates: number;
  listCount: number;
  topics: (Topic & { fws: BoardFramework[] })[];
  /** Nur „Weitere Institute“: Institutsarten als Leiste über dem Board. */
  subnav?: { slug: string; n: Txt }[];
  activeSub?: string | null;
}

export function Board({ p, frameworkCount, totalUpdates, listCount, topics, subnav, activeSub }: BoardProps) {
  const { lang, jur: jurSel, setJur: setJurSel } = useStore();
  const [selected, setSelected] = useState<string[]>([]);


  const inTopics = selected.length ? topics.filter((t) => selected.includes(t.id)) : topics;
  const jurs = inTopics.flatMap((t) => t.fws.map((f) => f.jur));
  const byTopic = inTopics
    .map((t) => ({ ...t, fws: t.fws.filter((f) => jurMatches(jurSel, f.jur)) }))
    .filter((t) => t.fws.length > 0);
  const me = useMe();
  const withProfile = hasProfile(me);
  const [relFilter, setRelFilter] = useRelFilter();
  // "sonstige" ist ein Sammelbereich ohne Rechtsakt: kein Status, bleibt beim Filtern sichtbar.
  const fwKeys = [...new Set(byTopic.flatMap((t) => t.fws.filter((f) => f.id !== "sonstige").map((f) => `f:${f.id}`)))];
  const rel = useRelevance(fwKeys, withProfile);
  const relName = activeName(me);
  // Filter nach Einschlägigkeit: Themen ohne passende Rahmenwerke entfallen.
  const shown = !withProfile || relFilter === "alle"
    ? byTopic
    : byTopic
        .map((t) => ({ ...t, fws: t.fws.filter((f) => f.id === "sonstige" || relMatches(relFilter, rel[`f:${f.id}`])) }))
        .filter((t) => t.fws.length > 0);

  const toggleTopic = (id: string) => {
    if (id === "ALL") return setSelected([]);
    setSelected((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id],
    );
  };

  const pill = (active: boolean) =>
    `inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
      active
        ? "border-slate-900 bg-slate-900 text-white"
        : "border-slate-200 bg-white text-slate-600 hover:border-slate-400 hover:text-slate-900"
    }`;

  return (
    <>
      <Chrome />

      <main className="mx-auto max-w-6xl px-4 pb-24 sm:px-6">
        {/* Kopfbereich */}
        <div className="flex flex-wrap items-end justify-between gap-4 pt-8">
          <h1 className="font-heading text-2xl font-medium tracking-tight sm:text-3xl">
            {tx(lang, p.n)}
          </h1>
          <div className="flex flex-wrap items-center gap-3">
            <p className="num text-sm text-slate-500">
              {frameworkCount} {lang === "de" ? "Rahmenwerke" : "frameworks"}, {totalUpdates} Updates
            </p>
            <SearchBox provider={p.id} />
          </div>
        </div>

        {subnav && (
          <nav
            className="mt-5 flex flex-wrap items-center gap-1.5"
            aria-label={lang === "de" ? "Institutsart" : "Type of institution"}
          >
            <span className="mr-1 text-xs text-slate-500">
              {lang === "de" ? "Institutsart:" : "Type:"}
            </span>
            <Link
              href={`/r/${p.slug}`}
              className={pill(!activeSub)}
              aria-current={!activeSub ? "page" : undefined}
            >
              {lang === "de" ? "Alle" : "All"}
            </Link>
            {subnav.map((s) => (
              <Link
                key={s.slug}
                href={`/r/${p.slug}/${s.slug}`}
                className={pill(activeSub === s.slug)}
                aria-current={activeSub === s.slug ? "page" : undefined}
              >
                {tx(lang, s.n)}
              </Link>
            ))}
          </nav>
        )}

        {/* Filterleiste */}
        <div className="mt-5 flex flex-wrap items-center gap-2">
          <div className="inline-flex items-center rounded-full border border-slate-200 bg-white p-0.5">
            <span className="rounded-full bg-slate-900 px-3.5 py-1 text-xs font-medium text-white">
              {lang === "de" ? "Rahmenwerke" : "Frameworks"}
            </span>
            <Link
              href={`/updates?type=${p.slug}${activeSub ? `&art=${activeSub}` : ""}`}
              className="rounded-full px-3.5 py-1 text-xs font-medium text-slate-500 transition-colors hover:text-slate-900"
            >
              {lang === "de" ? "Alle Updates" : "All updates"}
            </Link>
          </div>
        </div>

        {/* Themenfilter */}
        <nav
          className="mt-4 flex flex-wrap items-center gap-1.5"
          aria-label={lang === "de" ? "Themenbereiche" : "Topics"}
        >
          <button
            type="button"
            className={pill(selected.length === 0)}
            aria-pressed={selected.length === 0}
            onClick={() => toggleTopic("ALL")}
          >
            {lang === "de" ? "Alle Themen" : "All topics"}
            <span className="num text-xs opacity-70">{listCount}</span>
          </button>
          {topics.map((t) => (
            <button
              key={t.id}
              type="button"
              className={pill(selected.includes(t.id))}
              aria-pressed={selected.includes(t.id)}
              onClick={() => toggleTopic(t.id)}
            >
              {tx(lang, t.n)}
              <span className="num text-xs opacity-70">{t.fws.length}</span>
            </button>
          ))}
        </nav>

        <div className="mt-3 flex flex-wrap items-center gap-1.5">
          <JurFilter lang={lang} jurs={jurs} value={jurSel} onChange={setJurSel} />
          <RelevanceFilter
            keys={fwKeys}
            rel={rel}
            value={relFilter}
            onChange={setRelFilter}
            show={withProfile}
          />
        </div>

        {shown.length === 0 && withProfile && relFilter !== "alle" && byTopic.length > 0 && (
          <p className="py-20 text-center text-sm text-slate-500">
            Keine geprüften Rahmenwerke mit diesem Status{relName ? ` für ${relName}` : ""}.
          </p>
        )}

        {shown.length === 0 && byTopic.length === 0 && (
          <p className="py-20 text-center text-sm text-slate-500">
            {lang === "de"
              ? "Für diesen Anbietertyp sind keine Rahmenwerke hinterlegt."
              : "No frameworks are recorded for this provider type."}
          </p>
        )}

        {shown.map((t) => (
          <section key={t.id} className="mt-10">
            <h2 className="font-heading text-lg font-medium tracking-tight">{tx(lang, t.n)}</h2>
            <div className="mt-3 grid gap-3 lg:grid-cols-2">
              {t.fws.map((f) => {
                const fresh = daysAgo(f.latest) <= 14;
                // Nationales Recht nur im gewählten Rechtsraum (ohne Auswahl: Standard).
                const national = f.kids.filter((k) => isNational(k, f) && matchesJur(k.jur, jurSel));
                const kids = f.kids.filter((k) => !isNational(k, f));
                return (
                  <Link
                    key={f.id}
                    href={f.href}
                    className="group flex flex-col rounded-2xl border border-slate-200 bg-white p-4 shadow-[0_1px_2px_rgb(31_30_26/0.04),0_4px_14px_rgb(31_30_26/0.07)] transition-all hover:border-slate-900 hover:shadow-[0_2px_4px_rgb(31_30_26/0.05),0_8px_24px_rgb(31_30_26/0.1)]"
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <AuthorityLogo
                          src={FRAMEWORK_AUTH[f.id] ?? f.src ?? "eur-lex.europa.eu"}
                          className="mb-2.5 h-5"
                        />
                        <h3 className="text-sm font-semibold tracking-tight">{tx(lang, f.n)}</h3>
                        <p className="mt-0.5 text-xs text-slate-400">
                          {f.ref}, {f.jur}
                        </p>
                      </div>
                      <span className="flex shrink-0 flex-col items-end gap-1.5">
                      <RelevanceChip r={rel[`f:${f.id}`]} name={relName} />
                      {fresh && (
                        <span className="shrink-0 rounded-full bg-blue-600 px-2.5 py-0.5 text-xs font-medium text-white">
                          {lang === "de" ? "Neu" : "New"}
                        </span>
                      )}
                      </span>
                    </div>
                    {kids.length > 0 && (
                      <p className="mt-2.5 flex flex-wrap items-center gap-1.5 text-xs text-slate-500">
                        <span className="shrink-0">
                          {lang === "de" ? "Konkretisiert durch:" : "Specified by:"}
                        </span>
                        {kids.map((k) => (
                          <span
                            key={k.id}
                            className="rounded-full border border-slate-200 px-2 py-0.5 text-[0.6875rem] font-medium text-slate-600"
                          >
                            {tx(lang, k.sn ?? k.n)}
                          </span>
                        ))}
                      </p>
                    )}
                    {national.length > 0 && (
                      <p className="mt-2.5 flex flex-wrap items-center gap-1.5 text-xs text-slate-500">
                        <span className="shrink-0">
                          {lang === "de" ? "Nationales Recht:" : "National law:"}
                        </span>
                        {national.map((k) => (
                          <span
                            key={k.id}
                            className="rounded-full border border-slate-200 px-2 py-0.5 text-[0.6875rem] font-medium text-slate-600"
                          >
                            {tx(lang, k.sn ?? k.n)}
                          </span>
                        ))}
                      </p>
                    )}
                    <div className="mt-3 flex flex-1 items-end justify-between border-t border-slate-100 pt-2.5 text-xs">
                      <span className="num text-slate-400">
                        {f.count === 0
                          ? lang === "de" ? "Neu angebunden" : "Newly connected"
                          : `${lang === "de" ? "Stand" : "Updated"} ${fmtDate(lang, f.latest)}`}
                      </span>
                      <span className="inline-flex items-center gap-1.5 font-medium text-slate-900">
                        {lang === "de"
                          ? `Alle ${f.count} Updates`
                          : `All ${f.count} updates`}
                        <span aria-hidden className="transition-transform group-hover:translate-x-0.5">
                          →
                        </span>
                      </span>
                    </div>
                  </Link>
                );
              })}
            </div>
          </section>
        ))}
      </main>

      <Footer />
    </>
  );
}
