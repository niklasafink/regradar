import Link from "next/link";
import { childrenOf, parentOf, topicById, type frameworkById } from "@/lib/logic";
import { frameworkPath } from "@/lib/seo";

type Framework = NonNullable<ReturnType<typeof frameworkById>>;

const link = "text-blue-700 underline-offset-2 hover:underline";

/* Einordnung unter jeder Meldung (vor den Quellen): Themengebiet, Rahmenwerk
   (ggf. mit Eltern- und Kind-Rahmenwerken), jeweils als schlichter Textlink. */
export function FrameworkContext({ fw }: { fw: Framework }) {
  const topic = topicById(fw.topic);
  const parent = parentOf(fw);
  const children = childrenOf(fw.id);
  const name = (f: Framework) => (f.sn ?? f.n).de;
  return (
    <aside aria-label="Einordnung" className="mt-10 border-y border-slate-200 py-4 text-sm leading-relaxed text-slate-500 print:hidden">
      <p>
        Einordnung: {topic && `${topic.n.de} › `}{parent && `${name(parent)} › `}
        <span className="font-medium text-slate-900">{fw.n.de}</span>
      </p>
      <p className="mt-1 flex flex-wrap gap-x-5 gap-y-1">
        {[fw, ...(parent ? [parent] : [])].map((f) => (
          <Link key={f.id} href={frameworkPath(f)} className={link}>
            Alle Updates zu {name(f)} <span aria-hidden>→</span>
          </Link>
        ))}
      </p>
      {children.length > 0 && (
        <p className="mt-2">
          Untergeordnet:{" "}
          {children.map((c, i) => (
            <span key={c.id}>
              {i > 0 && ", "}
              <Link href={frameworkPath(c)} className={link}>{name(c)}</Link>
            </span>
          ))}
        </p>
      )}
    </aside>
  );
}
