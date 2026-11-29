// Alle Meldungen eines Rahmenwerks samt Kindern, so wie die Website sie zeigt
// (gepflegte Chronologien aus data.ts und Live-Meldungen). Für scraper/framework_deepen.py.
import { FRAMEWORKS } from "../lib/logic";
import { richBySlug } from "../lib/rich";
import { updateHref } from "../lib/updates";

const id = process.argv[2];
const out = FRAMEWORKS.filter((f) => f.id === id || f.parent === id).flatMap((f) =>
  f.u.map((u) => {
    const slug = updateHref(f.id, u).slice(3);
    return {
      slug, seite: f.id, datum: u.d, iso: u.d.split(".").reverse().join(""), titel: u.ti.de,
      text: (richBySlug(slug)?.lead ?? u.s.de).slice(0, 600), frist: u.deadline ?? "",
    };
  }),
);
console.log(JSON.stringify(out.sort((a, b) => b.iso.localeCompare(a.iso))));
