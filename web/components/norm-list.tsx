import type { Norm } from "@/lib/norms";
import type { Lang } from "@/lib/base";
import { daysUntil } from "@/lib/core";

const TYPES: Record<string, string> = {
  gesetz: "Gesetze", verordnung: "Verordnungen", rundschreiben: "Rundschreiben und Erlasse",
  mindeststandard: "Mindeststandards", leitfaden: "Leitfäden und Analysen", faq: "FAQ und Hinweise",
  meldevorgabe: "Meldevorgaben", branchenstandard: "Branchenstandards",
};
const ORDER = Object.keys(TYPES);

function status(n: Norm): { label: string; active: boolean } {
  // Kundgemacht, aber noch nicht in Kraft
  if (n.gueltig_ab && daysUntil(n.gueltig_ab) > 0) return { label: `Gilt ab ${n.gueltig_ab}`, active: true };
  if (n.status === "gilt") return { label: "Gilt", active: true };
  if (n.status === "teilweise") return { label: "Teilweise anwendbar", active: true };
  if (n.status === "ungeprueft") return { label: "Fortgeltung ungeprüft", active: true };
  if (n.status === "nur_altfaelle") return { label: "Nur für Altfälle", active: false };
  return { label: "Nicht mehr anwendbar", active: false };
}

function Row({ n }: { n: Norm }) {
  const s = status(n);
  return (
    <li className="flex flex-col gap-1.5 px-4 py-3 sm:flex-row sm:items-start sm:justify-between sm:gap-4">
      <div className="min-w-0">
        <p className="text-sm font-medium tracking-tight text-slate-900">
          {n.url ? (
            <a href={n.url} target="_blank" rel="noopener noreferrer" className="underline-offset-2 hover:underline">
              {n.titel} ↗
            </a>
          ) : (
            n.titel
          )}
        </p>
        <p className="mt-0.5 break-words text-xs text-slate-500">
          {[n.kurz !== n.titel ? n.kurz : "", n.fassung, n.anwendbar_bis ? `anwendbar bis ${n.anwendbar_bis}` : "",
            n.nachfolger ? `Nachfolger: ${n.nachfolger}` : ""].filter(Boolean).join(" · ")}
        </p>
      </div>
      <span className={`self-start whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-medium ${
        s.active ? "border border-slate-900 text-slate-900" : "border border-slate-200 text-slate-400"
      }`}>
        {s.label}
      </span>
    </li>
  );
}

/** Normenbestand: geltende Regelwerke nach Art, Altbestand eingeklappt. */
export function NormList({ norms, lang }: { norms: Norm[]; lang: Lang }) {
  const current = norms.filter((n) => status(n).active);
  const old = norms.filter((n) => !status(n).active);
  return (
    <div className="mt-6 space-y-6">
      {lang === "en" && <p className="text-xs text-slate-500">This register is available in German only.</p>}
      {ORDER.map((t) => {
        const rows = current.filter((n) => n.typ === t);
        if (!rows.length) return null;
        return (
          <section key={t}>
            <h2 className="font-heading text-lg font-medium tracking-tight">{TYPES[t]}</h2>
            <ul className="mt-2 divide-y divide-slate-100 rounded-2xl border border-slate-200 bg-white">
              {rows.map((n) => <Row key={n.titel + n.fassung} n={n} />)}
            </ul>
          </section>
        );
      })}
      {old.length > 0 && (
        <details>
          <summary className="cursor-pointer text-sm font-medium text-slate-900">
            Altbestand ({old.length}): nur für Altfälle oder nicht mehr anwendbar
          </summary>
          <ul className="mt-2 divide-y divide-slate-100 rounded-2xl border border-slate-200 bg-white">
            {old.map((n) => <Row key={n.titel + n.fassung} n={n} />)}
          </ul>
        </details>
      )}
    </div>
  );
}
