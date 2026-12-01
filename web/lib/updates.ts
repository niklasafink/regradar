// Flacher, stabiler Index über alle Updates (statisch + live) für die
// SEO-Einzelseiten unter /u/[slug] und die Sitemap. Slugs sind deterministisch
// aus Rahmenwerk, Datum und Titel abgeleitet, damit URLs über Rebuilds hinweg
// stabil bleiben.

import type { Framework, Update } from "./data";
import mergedSlugs from "./mergedSlugs.json";
import { dt, FRAMEWORKS } from "./logic";

export const slugify = (s: string): string =>
  s
    .toLowerCase()
    .replaceAll("ä", "ae").replaceAll("ö", "oe").replaceAll("ü", "ue").replaceAll("ß", "ss")
    .normalize("NFD").replace(/[\u0300-\u036f]/g, "")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 80)
    .replace(/-+$/, "");

export { firstParagraph } from "./core";

/** "24.08.2026" -> "2026-08-24" */
export const isoDate = (d: string): string => {
  const [day, month, year] = d.split(".");
  return `${year}-${month.padStart(2, "0")}-${day.padStart(2, "0")}`;
};

export interface UpdatePage {
  slug: string;
  fw: Framework;
  u: Update;
}

function buildIndex(): { list: UpdatePage[]; bySlug: Map<string, UpdatePage> } {
  const list: UpdatePage[] = [];
  const bySlug = new Map<string, UpdatePage>();
  for (const fw of FRAMEWORKS) {
    for (const u of fw.u) {
      const base = [fw.id, isoDate(u.d), u.sl ?? slugify(u.ti.de)]
        .filter(Boolean).join("-");
      let slug = base;
      for (let n = 2; bySlug.has(slug); n++) slug = `${base}-${n}`;
      const page = { slug, fw, u };
      bySlug.set(slug, page);
      list.push(page);
    }
  }
  list.sort((a, b) => dt(b.u.d).getTime() - dt(a.u.d).getTime());
  return { list, bySlug };
}

const idx = buildIndex();

/** Alle Update-Seiten, neueste zuerst. */
export const UPDATE_PAGES: UpdatePage[] = idx.list;

/** Alte Slugs von Updates, die aus einem Eltern- in ein Kind-Rahmenwerk
    gewandert sind (z. B. dora-… → doraincident-…). Werden statisch mit
    erzeugt und auf den neuen Slug weitergeleitet. */
export const LEGACY_SLUGS: Map<string, string> = (() => {
  const out = new Map<string, string>();
  for (const p of idx.list) {
    // Die EU-Meldungen unter dem Dach PSD2 standen bis 30.11.2026 beim ZAG.
    const from = p.fw.id === "psd2" ? "zag" : p.fw.parent;
    if (!from) continue;
    const legacy = p.slug.replace(new RegExp(`^${p.fw.id}-`), `${from}-`);
    if (legacy !== p.slug && !idx.bySlug.has(legacy)) out.set(legacy, p.slug);
  }
  // Zusammengeführte Dubletten (mergedSlugs.json): Links aus verschickten Mails
  // führen auf die verbliebene Fassung.
  for (const [old, now] of Object.entries(mergedSlugs)) {
    if (!idx.bySlug.has(old) && idx.bySlug.has(now)) out.set(old, now);
  }
  return out;
})();

/** Neuer Slug → früherer: Gespeichertes (Einschlägigkeit) hängt am alten. */
export const FORMER_SLUGS: Map<string, string> = new Map([...LEGACY_SLUGS].map(([old, now]) => [now, old]));

export const updateBySlug = (slug: string): UpdatePage | undefined =>
  idx.bySlug.get(slug);

/** Fallback für alte Links: Wandert ein Update in ein Kind-Rahmenwerk
    (z. B. dora → doraincident), ändert sich der Slug-Präfix. Gesucht wird
    dann nach dem Rest aus Datum und Titel-Slug. */
export const updateBySlugLoose = (slug: string): UpdatePage | undefined => {
  const hit = idx.bySlug.get(slug);
  if (hit) return hit;
  const m = slug.match(/(\d{4}-\d{2}-\d{2}-.+)$/);
  if (!m) return undefined;
  return idx.list.find((p) => p.slug.endsWith(`-${m[1]}`));
};

/** Kanonische URL-Pfad-Komponente eines Updates. */
export const updateHref = (fwId: string, u: Update): string => {
  const hit = idx.list.find((p) => p.fw.id === fwId && p.u === u)
    ?? idx.list.find(
      (p) => p.fw.id === fwId && p.u.d === u.d && p.u.ti.de === u.ti.de,
    );
  return hit
    ? `/u/${hit.slug}`
    : `/u/${[fwId, isoDate(u.d), u.sl ?? slugify(u.ti.de)].filter(Boolean).join("-")}`;
};
