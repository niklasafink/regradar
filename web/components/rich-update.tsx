import { Patrick_Hand } from "next/font/google";
import { Sketch } from "@/components/sketch";
import type { TocItem } from "@/components/toc";
import type { RichAudience, RichImpactAnalysis, RichImpactItem, RichUpdate } from "@/lib/rich";

// Handschrift nur für die Strichgrafik des Zeitplans (zeigt einen Ablauf).
export const hand = Patrick_Hand({ subsets: ["latin"], weight: "400", variable: "--font-hand" });

const SK = { fill: "none", stroke: "currentColor", strokeWidth: 1.6 } as const;
const handText = { fontFamily: "var(--font-hand), 'Comic Sans MS', cursive" } as const;

/** Bricht ein Label in Zeilen mit höchstens `max` Zeichen um; überlange Wörter werden getrennt. */
function wrapLabel(s: string, max: number): string[] {
  const lines: string[] = [];
  let cur = "";
  for (let word of s.split(/\s+/)) {
    if (cur && cur.length + 1 + word.length <= max) {
      cur += ` ${word}`;
      continue;
    }
    if (cur) lines.push(cur);
    while (word.length > max) {
      const hyphen = word.lastIndexOf("-", max - 1);
      const cut = hyphen > 2 ? hyphen + 1 : max - 1;
      lines.push(word.slice(0, cut) + (hyphen > 2 ? "" : "-"));
      word = word.slice(cut);
    }
    cur = word;
  }
  if (cur) lines.push(cur);
  return lines;
}

/** Zeitstrahl: Strichgrafik, die den zeitlichen Ablauf zeigt.
    Texte dürfen nie überlappen: Punkte wechseln oben/unten, jedes Label bekommt höchstens
    den Abstand zum nächsten Label derselben Seite als Breite und wird darin umgebrochen. */
export function Timeline({ items, seed }: { items: RichUpdate["timeline"]; seed: number }) {
  const n = items.length;
  const margin = Math.min(802 / (n + 1) - 1, 124);
  const step = n > 1 ? (800 - 2 * margin) / (n - 1) : 0;
  const width = n > 1 ? Math.min(2 * step - 10, 240) : 240;
  const labels = items.map((t) => wrapLabel(t.label, Math.floor(width / 7.2)));
  const rows = (side: number) => Math.max(1, ...labels.filter((_, i) => i % 2 === side).map((l) => l.length));
  const axis = 56 + rows(0) * 19;
  const height = axis + 70 + rows(1) * 19 + 28;
  return (
    <Sketch seed={seed}>
      <svg viewBox={`0 0 800 ${height}`} role="img" aria-label="Zeitstrahl" className="block h-auto w-full min-w-[560px] text-slate-900" style={handText}>
        <path className="sk arrow" data-w="2" d={`M 30 ${axis} L 785 ${axis}`} {...SK} />
        {items.map((t, i) => {
          const x = n > 1 ? margin + i * step : 400;
          const tone = t.kind === "kern" || t.kind === "frist";
          const stroke = t.kind === "kern" ? "text-blue-600" : t.kind === "frist" ? "text-red-600" : "";
          const fill = t.kind === "kern" ? "fill-blue-600" : t.kind === "frist" ? "fill-red-600" : "fill-slate-900";
          const above = i % 2 === 0;
          // Oben wächst der Block von der Achse weg nach oben, unten nach unten.
          const ly = above ? axis - 20 - (labels[i].length - 1) * 19 : axis + 64;
          const dy = above ? ly - 22 : axis + 42;
          const label = (
            <text textAnchor="middle" style={{ fontSize: 16, textDecoration: t.slug ? "underline" : undefined }} className="fill-slate-500">
              {labels[i].map((line, j) => (
                <tspan key={j} x={x} y={ly + j * 19}>{line}</tspan>
              ))}
            </text>
          );
          return (
            <g key={t.date + i}>
              <circle className={`sk ${stroke}`} data-fill="" data-w="2" cx={x} cy={axis} r={tone ? 11 : 7} {...SK} />
              <text x={x} y={dy} textAnchor="middle" style={{ fontSize: 20 }} className={fill}>{t.date}</text>
              {t.slug ? <a href={`/u/${t.slug}`}>{label}</a> : label}
            </g>
          );
        })}
        <text x={785} y={height - 8} textAnchor="end" style={{ fontSize: 14 }} className="fill-slate-400">nicht maßstabsgetreu</text>
      </svg>
    </Sketch>
  );
}

/** Kurzfassung in Stichpunkten: jeder Satz ein Punkt. */
function bullets(s: string): string[] {
  // Neue Seiten trennen die Stichpunkte per Leerzeile (je bis 3 Sätze), ältere je Satz.
  if (/\n/.test(s.trim())) return s.split(/\n+/).map((x) => x.trim()).filter(Boolean);
  // Nicht nach Abkürzungen trennen (Art., Abs., Buchst., Nr., Ziff., z. B., ggf., bzw., vgl.).
  return s.split(/(?<!\b(?:Art|Abs|Buchst|Nr|Ziff|lit|Anh|vgl|ggf|bzw|ca|inkl|ff|S)\.)(?<!z\. B\.)(?<=[.!?])(?:\[\d+\])*\s+(?=[A-ZÄÖÜ„"])/).map((x) => x.trim()).filter(Boolean);
}

/** Quellenverweise [1] im Text als hochgestellte Links auf die Quellenliste. */
function Cite({ text }: { text: string }) {
  const parts = text.split(/(\[\d+(?:[,\s]+\d+)*\])/g);
  return (
    <>
      {parts.map((p, i) => {
        const m = /^\[(\d+(?:[,\s]+\d+)*)\]$/.exec(p);
        if (!m) return p;
        return (
          <sup key={i} className="ml-0.5 text-[0.7em] font-medium">
            {m[1].split(/[,\s]+/).map((n, j) => (
              <a key={n} href={`#quelle-${n}`} className="text-blue-700 no-underline hover:underline">{j ? "," : ""}{n}</a>
            ))}
          </sup>
        );
      })}
    </>
  );
}

const hasImpact = (ia?: RichImpactAnalysis) =>
  !!ia && (ia.controls.length + ia.processes.length + ia.policies.length > 0);

/** Einträge der Gliederung rechts, passend zu den Abschnitten unten. */
export function richToc(rich: RichUpdate): TocItem[] {
  const ia = rich.impact_analysis;
  return [
    { id: "kurz", label: "Kurz gesagt" },
    { id: "relevanz", label: "Für wen relevant" },
    { id: "worum", label: "Worum es geht" },
    { id: "aenderungen", label: "Was sich ändert" },
    ...(rich.timeline.length >= 2 ? [{ id: "zeitplan", label: "Zeitplan" }] : []),
    ...(rich.outline?.length ? [{ id: "gliederung", label: "Inhalt im Überblick" }] : []),
    ...(hasImpact(ia) ? [{ id: "impact", label: "Impact-Analyse" }] : []),
    ...(hasImpact(ia) ? [] : [{ id: "todos", label: "Was jetzt zu tun ist" }]),
    { id: "faq", label: "Häufige Fragen" },
    ...(rich.sources?.length ? [{ id: "quellen", label: "Quellen" }] : []),
  ];
}

export const H2 = "font-heading text-xl font-bold tracking-tight text-slate-900";
export const SECTION = "mt-12 scroll-mt-24";
export const PILL = "inline-flex shrink-0 rounded-full px-2.5 py-0.5 text-xs font-medium";

export const STATUS_PILL: Record<RichAudience["status"], string> = {
  betroffen: "bg-slate-900 text-white",
  teilweise: "border border-slate-300 text-slate-700",
  "nicht betroffen": "border border-slate-200 text-slate-400",
};
export const LOAD_PILL = {
  hoch: "bg-slate-900 text-white",
  mittel: "border border-slate-300 text-slate-700",
  gering: "border border-slate-200 text-slate-400",
} as const;

/** Tabelle mit einer Spalte je Eintrag; ab fünf Einträgen auf zwei Zeilen verteilt. */
export function Grid({ n, children, className = "" }: { n: number; children: React.ReactNode; className?: string }) {
  const cols = n <= 4 ? n : Math.ceil(n / 2);
  return (
    <div className={`overflow-hidden rounded-2xl border border-slate-200 ${className}`}>
      <ul
        className="-mb-px -mr-px grid grid-cols-1 sm:[grid-template-columns:repeat(var(--c),minmax(0,1fr))]"
        style={{ "--c": cols } as React.CSSProperties}
      >
        {children}
      </ul>
    </div>
  );
}

/** "A/B" -> "A / B": Umbruch nach dem Schrägstrich möglich. */
const slashSpace = (n: string) => n.replace(/\s*\/\s*/g, " / ");

export const CELL = "border-b border-r border-slate-100 px-4 py-3";

export function ImpactGroup({ title, items }: { title: string; items: RichImpactItem[] }) {
  if (items.length === 0) return null;
  return (
    <div className="mt-8">
      <h3 className="font-heading text-lg font-medium tracking-tight text-slate-900">{title}</h3>
      {items.map((x) => (
        <div key={x.name} className="mt-4 pl-5">
          <h4 className="font-semibold text-slate-900">{x.name}</h4>
          <ul className="mt-1.5 list-disc space-y-1.5 pl-5">
            <li><Cite text={x.change} /></li>
            {x.steps?.map((st) => <li key={st}><Cite text={st} /></li>)}
          </ul>
        </div>
      ))}
    </div>
  );
}

/** Angereicherte Abschnitte einer Detailseite (Server-Komponente, volles HTML für Suchmaschinen). */
export function RichUpdateSections(
  { rich, published, extra, seed, beforeSources }: { rich: RichUpdate; published: string; extra: { label: string; value: string }[]; seed: number; beforeSources?: React.ReactNode },
) {
  const ia = rich.impact_analysis;
  const facts = [
    { label: "Veröffentlicht", value: published },
    ...rich.facts.filter((f) => f.label !== "Veröffentlicht"),
    ...extra,
  ];
  return (
    <div className={`${hand.variable} mt-5 text-base leading-relaxed text-slate-700`}>
      <section id="kurz" className="scroll-mt-24 rounded-2xl bg-slate-50 px-5 py-4" aria-label="Kurz gesagt">
        <h2 className="text-sm font-semibold tracking-tight text-slate-900">Kurz gesagt</h2>
        <ul className="rich-summary mt-2 list-disc space-y-1.5 pl-5">
          {bullets(rich.summary).map((b) => <li key={b.slice(0, 40)}><Cite text={b} /></li>)}
        </ul>
      </section>

      {/* Eckdaten in einer Zeile; die Spalten richten sich nach der Länge des Inhalts. */}
      <dl className="mt-4 overflow-hidden rounded-2xl border border-slate-200 text-sm">
        <div className="-mb-px -mr-px grid grid-cols-2 md:flex">
          {facts.map((f) => (
            <div key={f.label} className="border-b border-r border-slate-100 px-3 py-2 md:flex-auto">
              <dt className="text-xs text-slate-500">{f.label}</dt>
              <dd className={`mt-0.5 leading-snug text-slate-900 ${f.value.length <= 24 ? "md:whitespace-nowrap" : ""}`}>{f.value}</dd>
            </div>
          ))}
        </div>
      </dl>

      <section id="relevanz" className={SECTION}>
        <h2 className={H2}>Für wen relevant</h2>
        <Grid n={rich.audience.length} className="mt-4">
          {rich.audience.map((a) => (
            <li key={a.name} className={CELL}>
              <div className="flex flex-col-reverse items-start gap-y-2">
                <b className="font-semibold leading-snug text-slate-900">{slashSpace(a.name)}</b>
                <span className={`${PILL} whitespace-nowrap ${STATUS_PILL[a.status]}`}>{a.status}</span>
              </div>
              <p className="mt-1 text-sm text-slate-600">{a.detail}</p>
            </li>
          ))}
        </Grid>
        {ia && ia.departments.length > 0 && (
          <Grid n={ia.departments.length} className="mt-3">
            {ia.departments.map((d) => (
              <li key={d.name} className={CELL}>
                <div className="flex flex-col-reverse items-start gap-y-2">
                  <b className="font-semibold leading-snug text-slate-900">{slashSpace(d.name)}</b>
                  <span className={`${PILL} whitespace-nowrap ${LOAD_PILL[d.workload]}`}>Aufwand {d.workload}</span>
                </div>
                <p className="mt-1 text-sm text-slate-600">{d.detail}</p>
              </li>
            ))}
          </Grid>
        )}
      </section>

      <section id="worum" className={SECTION}>
        <h2 className={H2}>Worum es geht</h2>
        <div className="mt-3 space-y-3">
          {rich.overview.map((p) => <p key={p.slice(0, 40)}><Cite text={p} /></p>)}
        </div>
      </section>

      <section id="aenderungen" className={SECTION}>
        <h2 className={H2}>Was sich ändert</h2>
        <ul className="mt-3 border-t border-slate-200">
          {rich.changes.map((c) => (
            <li key={c.title} className="grid grid-cols-1 gap-1 border-b border-slate-200 py-3 sm:grid-cols-[9rem_1fr] sm:gap-4">
              <span className="text-sm text-slate-500">{c.ref}</span>
              <div className="min-w-0">
                <b className="block font-heading font-semibold text-slate-900">{c.title}</b>
                <Cite text={c.text} />
              </div>
            </li>
          ))}
        </ul>
      </section>

      {rich.timeline.length >= 2 && (
        <section id="zeitplan" className={SECTION}>
          <h2 className={H2}>Zeitplan</h2>
          <figure className="mt-4">
            <Timeline items={rich.timeline} seed={seed} />
            <figcaption className="mt-2 text-sm text-slate-500">Daten aus der Meldung und dem Originaldokument; verwandte Meldungen sind verlinkt.</figcaption>
          </figure>
        </section>
      )}

      {rich.outline && rich.outline.length > 0 && (
        <section id="gliederung" className={SECTION}>
          <h2 className={H2}>Inhalt im Überblick</h2>
          <p className="mt-2 text-sm text-slate-500">Die Neuerungen entlang der Gliederung des Originaldokuments.</p>
          {rich.outline.map((o) => (
            <div key={o.heading} className="mt-5">
              <h3 className="font-heading font-semibold text-slate-900">{o.heading}</h3>
              <ul className="mt-1.5 list-disc space-y-1.5 pl-5">
                {o.items.map((it) => <li key={it.slice(0, 50)}><Cite text={it} /></li>)}
              </ul>
            </div>
          ))}
        </section>
      )}

      {ia && hasImpact(ia) ? (
        <section id="impact" className={SECTION}>
          <h2 className={H2}>Impact-Analyse</h2>
          <ImpactGroup title="Kontrollen" items={ia.controls} />
          <ImpactGroup title="Prozesse" items={ia.processes} />
          <ImpactGroup title="Policies" items={ia.policies} />
        </section>
      ) : (
        <section id="todos" className={SECTION}>
          <h2 className={H2}>Was jetzt zu tun ist</h2>
          <ol className="mt-3 list-decimal space-y-2 pl-6">
            {rich.todos.map((t) => <li key={t.slice(0, 40)}>{t}</li>)}
          </ol>
        </section>
      )}

      <section id="faq" className={SECTION}>
        <h2 className={H2}>Häufige Fragen</h2>
        <div className="mt-2">
          {rich.faq.map((q) => (
            <div key={q.q} className="mt-4">
              <h3 className="font-semibold text-slate-900">{q.q}</h3>
              <p className="mt-1"><Cite text={q.a} /></p>
            </div>
          ))}
        </div>
      </section>

      {beforeSources}

      {rich.sources && rich.sources.length > 0 && (
        <section id="quellen" className={SECTION}>
          <h2 className={H2}>Quellen</h2>
          <ol className="mt-3 list-decimal space-y-1.5 pl-6 text-sm">
            {rich.sources.map((q, i) => (
              <li key={q.url} id={`quelle-${i + 1}`} className="scroll-mt-24">
                <a href={q.url} rel="noopener nofollow" target="_blank" className="text-blue-700 underline-offset-2 hover:underline">{q.label}</a>
              </li>
            ))}
          </ol>
        </section>
      )}

      <p className="mt-10 border-t border-slate-200 pt-4 text-xs leading-relaxed text-slate-500">
        Hinweis zur Erstellung und Haftung: Dieser Beitrag wurde mit Unterstützung künstlicher Intelligenz aus dem verlinkten
        Originaldokument erstellt und regelbasiert geprüft. Trotz sorgfältiger Prüfung können Fehler, Auslassungen oder
        zwischenzeitliche Rechtsänderungen nicht ausgeschlossen werden. Bitte hinterfragen Sie die Inhalte kritisch und prüfen
        Sie alle Angaben eigenverantwortlich anhand der Primärquellen, bevor Sie Entscheidungen darauf stützen. Der Beitrag
        dient ausschließlich der Information und ersetzt keine Rechtsberatung. Maßgeblich ist allein der Wortlaut der
        Originaldokumente.
      </p>
    </div>
  );
}
