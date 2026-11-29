import Link from "next/link";
import { childrenOf, parentOf, topicById, type frameworkById } from "@/lib/logic";
import { frameworkPath } from "@/lib/seo";

type Framework = NonNullable<ReturnType<typeof frameworkById>>;

const pill = "inline-flex min-h-11 items-center justify-center gap-2 rounded-full px-5 py-2 text-center text-sm font-medium transition-colors";

/* Einordnung am Ende jeder Meldung: Themengebiet, Rahmenwerk (ggf. mit
   Eltern-Rahmenwerk) und die Wege zu allen weiteren Meldungen dazu. */
export function FrameworkContext({ fw }: { fw: Framework }) {
  const topic = topicById(fw.topic);
  const parent = parentOf(fw);
  const children = childrenOf(fw.id);
  return (
    <aside aria-labelledby="einordnung" className="mt-10 rounded-2xl border border-slate-200 p-5 sm:p-6 print:hidden">
      <h2 id="einordnung" className="text-sm font-medium text-slate-500">Einordnung</h2>
      <p className="mt-2 text-sm text-slate-500">
        {[topic?.n.de, parent?.n.de].filter(Boolean).map((n) => `${n} › `).join("")}
      </p>
      <p className="font-heading text-balance text-xl font-medium tracking-tight text-slate-900">{fw.n.de}</p>
      {fw.about && <p className="mt-2 text-sm leading-relaxed text-slate-600">{fw.about.de}</p>}
      <div className="mt-4 flex flex-col gap-2 sm:flex-row sm:flex-wrap">
        <Link href={frameworkPath(fw)} className={`${pill} bg-slate-900 text-white hover:bg-slate-700`}>
          Alle Updates zu {fw.n.de} <span aria-hidden>→</span>
        </Link>
        {parent && (
          <Link href={frameworkPath(parent)} className={`${pill} border border-slate-300 text-slate-900 hover:border-slate-900`}>
            Alle Updates zu {parent.n.de} <span aria-hidden>→</span>
          </Link>
        )}
      </div>
      {children.length > 0 && (
        <div className="mt-5 border-t border-slate-200 pt-4">
          <p className="text-sm font-medium text-slate-500">Untergeordnete Rahmenwerke</p>
          <ul className="mt-2 flex flex-wrap gap-2">
            {children.map((c) => (
              <li key={c.id}>
                <Link href={frameworkPath(c)} className="inline-block rounded-2xl border border-slate-200 px-3 py-1 text-sm text-slate-700 hover:border-slate-900 hover:text-slate-900">
                  {(c.sn ?? c.n).de}
                </Link>
              </li>
            ))}
          </ul>
        </div>
      )}
    </aside>
  );
}
