import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Chrome, Footer } from "@/components/chrome";
import { GuidePageBody } from "@/components/guide-page";
import { ABOUT_LONG } from "@/lib/data";
import { GUIDE_PAGES, publicTopic } from "@/lib/guide";
import { frameworkById, providerSlug, visibleFrameworks } from "@/lib/logic";
import { buildOverview } from "@/lib/overview";
import {
  breadcrumbLd, description, frameworkPath, ldGraph, organizationLd, pageMeta, SITE_URL, title,
} from "@/lib/seo";

export const dynamicParams = false;

export function generateStaticParams() {
  return GUIDE_PAGES.map(({ slug }) => ({ slug }));
}

/* Nur veröffentlichte Pläne: Ein Entwurf (draft) hat keine Unterseiten. */
function load(slug: string) {
  const page = GUIDE_PAGES.find((p) => p.slug === slug);
  const fw = page && frameworkById(page.fw);
  if (!page || !fw) return null;
  const kids = visibleFrameworks(fw.ents[0], null).filter((x) => x.parent === fw.id);
  const overview = buildOverview(fw, kids, ABOUT_LONG[fw.id] ?? [fw.about]);
  return overview.base ? { page, fw, overview } : null;
}

export async function generateMetadata({ params }: { params: Promise<{ slug: string }> }): Promise<Metadata> {
  const found = load((await params).slug);
  if (!found) return {};
  const { page } = found;
  return pageMeta({
    title: title(page.title),
    ogTitle: page.title,
    description: description(page.topic.summary[0], page.topic.summary[1] ?? ""),
    path: `/leitfaden/${page.slug}`,
    type: "article",
  });
}

export default async function GuidePage({ params }: { params: Promise<{ slug: string }> }) {
  const found = load((await params).slug);
  if (!found) notFound();
  const { page, fw, overview } = found;
  const { topic, guide } = page;
  const back = `/r/${providerSlug(fw.ents[0])}/f/${fw.id}`;
  const url = `${SITE_URL}/leitfaden/${page.slug}`;
  const jsonLd = ldGraph(
    {
      "@type": "Article",
      "@id": `${url}#article`,
      mainEntityOfPage: url,
      url,
      headline: page.title,
      inLanguage: "de-DE",
      about: { "@type": "Thing", name: fw.n.de },
      image: [`${SITE_URL}/og.png`],
      author: { "@id": organizationLd["@id"] },
      publisher: { "@id": organizationLd["@id"] },
    },
    organizationLd,
    breadcrumbLd([[fw.n.de, frameworkPath(fw)], [topic.title, `/leitfaden/${page.slug}`]]),
  );
  return (
    <>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: jsonLd }} />
      <Chrome />
      <main className="mx-auto max-w-4xl px-3 pb-24 sm:px-4">
        <article className="mt-6 min-w-0">
          <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs print:hidden">
            <Link href={`${back}#gesamtuebersicht`} className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 px-3 py-0.5 font-medium text-slate-500 hover:text-slate-900">
              <span aria-hidden>←</span>
              Gesamtübersicht {fw.sn?.de ?? fw.n.de}
            </Link>
            <span className="text-slate-500">{overview.base!.stand && `Stand ${overview.base!.stand}`}</span>
          </p>
          <h1 className="font-heading mt-3 text-balance break-words text-2xl font-medium tracking-tight hyphens-auto sm:text-3xl">{page.title}</h1>
          <p className="mt-1 text-sm text-slate-500">{topic.refs}</p>
          <GuidePageBody
            topic={publicTopic(topic)}
            mandates={overview.guide!.mandates.filter((m) => m.topic === topic.id)}
            additions={overview.additions.filter((a) => a.package === topic.plan)}
            sources={overview.sources.filter((s) => overview.base!.sources.some((b) => b.url === s.url) || guide.laws.some((b) => b.url === s.url)
              || topic.drafts?.some((d) => d.url === s.url) || guide.mandates.some((m) => m.topic === topic.id && m.url === s.url))}
          />
        </article>
      </main>
      <Footer hideSources />
    </>
  );
}
