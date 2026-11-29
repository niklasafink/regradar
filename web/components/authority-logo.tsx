// Logos der veröffentlichenden Behörden und Organe. Die Dateien liegen in
// public/authorities und stammen von Wikimedia Commons, Wikipedia oder den
// Websites der Stellen (offizielle Logos, nur zur Kennzeichnung der Quelle verwendet).
import { authority } from "@/lib/core";

/* Quelle (Domain) -> Logodatei */
export const LOGOS: Record<string, string> = {
  "eur-lex.europa.eu": "eu.svg",
  "consilium.europa.eu": "eu.svg",
  "esas-joint-committee.europa.eu": "eu.svg",
  "eba.europa.eu": "eba.svg",
  "esma.europa.eu": "esma.png",
  "eiopa.europa.eu": "eiopa.svg",
  "amla.europa.eu": "amla.svg",
  "srb.europa.eu": "srb.svg",
  "bankingsupervision.europa.eu": "ezb.svg",
  "bafin.de": "bafin.svg",
  "bundesbank.de": "bundesbank.svg",
  "bundesfinanzministerium.de": "bmf.svg",
  "bmi.bund.de": "bmi.svg",
  "dip.bundestag.de": "bundestag.svg",
  "bundesgerichtshof.de": "bgh.svg",
  "recht.bund.de": "de.svg",
  "gesetze-im-internet.de": "de.svg",
  "ec.europa.eu": "eu.svg",
  "curia.europa.eu": "eu.svg",
  "edpb.europa.eu": "eu.svg",
  "esrb.europa.eu": "eu.svg",
  "bsi.bund.de": "de.svg",
  "bfdi.bund.de": "de.svg",
  "zoll.de": "de.svg",
  "finance.ec.europa.eu": "eu.svg",
  "digital-strategy.ec.europa.eu": "eu.svg",
  "europarl.europa.eu": "eu.svg",
  "ecb.europa.eu": "ezb.svg",
  "bundestag.de": "bundestag.svg",
  "finma.ch": "finma.svg",
  "snb.ch": "snb.svg",
  "admin.ch": "ch.svg",
  "ris.bka.gv.at": "at.svg",
  "bmf.gv.at": "at.svg",
  "findok.bmf.gv.at": "at.svg",
  "fedlex.admin.ch": "ch.svg",
  "parlament.ch": "ch.svg",
  "sif.admin.ch": "ch.svg",
  "efd.admin.ch": "ch.svg",
  "seco.admin.ch": "ch.svg",
  "bj.admin.ch": "ch.svg",
  "bacs.admin.ch": "ch.svg",
  "bsv.admin.ch": "ch.svg",
  "oak-bv.admin.ch": "ch.svg",
  "edoeb.admin.ch": "ch.svg",
  "rechtsprechung-im-internet.de": "de.svg",
  "publications.europa.eu": "eu.svg",
  "bis.org": "bis.svg",
  "fsb.org": "fsb.svg",
  "iosco.org": "iosco.png",
  "cssf.lu": "cssf.svg",
  "legilux.public.lu": "lu-flag.svg",
  "chd.lu": "chd.svg",
  "crf.public.lu": "crf.png",
  "news.admin.ch": "ch.svg",
  "ser-ag.com": "six.svg",
  "am-switzerland.ch": "amas.jpg",
};

/* Rahmenwerk -> herausgebende Stelle (Domain wie in LOGOS/AUTHORITIES). */
export const FRAMEWORK_AUTH: Record<string, string> = {
  dora: "eur-lex.europa.eu",
  dorarmf: "eur-lex.europa.eu",
  doraincident: "eur-lex.europa.eu",
  dorathirdparty: "eur-lex.europa.eu",
  doratlpt: "eur-lex.europa.eu",
  doraoversight: "eur-lex.europa.eu",
  nis2: "eur-lex.europa.eu",
  ebaict: "eba.europa.eu",
  amla: "amla.europa.eu",
  gwg: "gesetze-im-internet.de",
  crr3: "eur-lex.europa.eu",
  ebadod: "eba.europa.eu",
  ebaconnected: "eba.europa.eu",
  ebaadc: "eba.europa.eu",
  ebaasu: "eba.europa.eu",
  ebatcb: "eba.europa.eu",
  ebagov: "eba.europa.eu",
  srep: "eba.europa.eu",
  irrbb: "eba.europa.eu",
  ebapog: "eba.europa.eu",
  ebarecovery: "eba.europa.eu",
  ebaresolvability: "eba.europa.eu",
  ebaamlrisk: "eba.europa.eu",
  ebaonboarding: "eba.europa.eu",
  ebaamlofficer: "eba.europa.eu",
  ebaderisking: "eba.europa.eu",
  ebasanctions: "eba.europa.eu",
  ebadgsfunds: "eba.europa.eu",
  ebadgsstress: "eba.europa.eu",
  ebaenvscen: "eba.europa.eu",
  ebairb: "eba.europa.eu",
  ebanpe: "eba.europa.eu",
  ebalargeexp: "eba.europa.eu",
  ebaecl: "eba.europa.eu",
  ebaretaildiv: "eba.europa.eu",
  ebamarket: "eba.europa.eu",
  ebadisclosure: "eba.europa.eu",
  ebareporting: "eba.europa.eu",
  ebamicaart: "eba.europa.eu",
  ebamicaholdings: "eba.europa.eu",
  ebamicaclass: "eba.europa.eu",
  ebapsdfraud: "eba.europa.eu",
  ebapsdauth: "eba.europa.eu",
  ebapsdexempt: "eba.europa.eu",
  ebaarrears: "eba.europa.eu",
  ebasalesrem: "eba.europa.eu",
  ebacreditservicers: "eba.europa.eu",
  ebarem: "eba.europa.eu",
  ebaifrem: "eba.europa.eu",
  ebaifprud: "eba.europa.eu",
  ebaqualholdings: "eba.europa.eu",
  ebastresstest: "eba.europa.eu",
  ebasts: "eba.europa.eu",
  ebasrt: "eba.europa.eu",
  ebagroupsupport: "eba.europa.eu",
  ebaliquidity: "eba.europa.eu",
  ebaoprisk: "eba.europa.eu",
  ebacreditrisk: "eba.europa.eu",
  ebaecai: "eba.europa.eu",
  ebaownfunds: "eba.europa.eu",
  ebaauthpass: "eba.europa.eu",
  ebaresolution: "eba.europa.eu",
  ebaamlstd: "eba.europa.eu",
  ficod: "eur-lex.europa.eu",
  marisk: "bafin.de",
  bspkg: "bafin.de",
  brrd: "eur-lex.europa.eu",
  ifr: "eur-lex.europa.eu",
  outsourcing: "eba.europa.eu",
  hinschg: "gesetze-im-internet.de",
  zagmarisk: "bafin.de",
  macomp: "bafin.de",
  instvergv: "gesetze-im-internet.de",
  zag: "gesetze-im-internet.de",
  sanctions: "bundesbank.de",
  tfr: "eur-lex.europa.eu",
  dgsd: "eur-lex.europa.eu",
  prospectus: "eur-lex.europa.eu",
  csdr: "eur-lex.europa.eu",
  crs: "gesetze-im-internet.de",
  fida: "eur-lex.europa.eu",
  bfsg: "gesetze-im-internet.de",
  zkg: "gesetze-im-internet.de",
  interchange: "eur-lex.europa.eu",
  complaints: "bafin.de",
  lksg: "gesetze-im-internet.de",
  mifid: "eur-lex.europa.eu",
  mar: "eur-lex.europa.eu",
  priips: "eur-lex.europa.eu",
  psd3: "eur-lex.europa.eu",
  instant: "eur-lex.europa.eu",
  mica: "eur-lex.europa.eu",
  dltpilot: "eur-lex.europa.eu",
  aifmd2: "eur-lex.europa.eu",
  eltif: "eur-lex.europa.eu",
  mmf: "eur-lex.europa.eu",
  sfdr: "eur-lex.europa.eu",
  itsrep: "eba.europa.eu",
  anacredit: "bankingsupervision.europa.eu",
  solvency: "eur-lex.europa.eu",
  idd: "eur-lex.europa.eu",
  irrd: "eur-lex.europa.eu",
  absfinag: "bafin.de",
  dsgvo: "eur-lex.europa.eu",
  aiact: "eur-lex.europa.eu",
  eidas2: "eur-lex.europa.eu",
  csrd: "eur-lex.europa.eu",
  consumer: "gesetze-im-internet.de",
  // Schweiz: FINMA für Aufsichtsrecht, sonst die zuständige Bundesstelle
  chfidleg: "finma.ch", chverhalten: "finma.ch", chkag: "finma.ch", chkonsol: "finma.ch",
  atgwg: "ris.bka.gv.at", atwiereg: "ris.bka.gv.at",
  chgwg: "finma.ch", chsanktion: "seco.admin.ch", chcrypto: "finma.ch", chident: "finma.ch",
  chict: "finma.ch", chauslag: "finma.ch", chki: "finma.ch", chdsg: "edoeb.admin.ch",
  chtbtf: "admin.ch", chbankrs: "finma.ch", chdepo: "admin.ch", chfinmag: "finma.ch",
  chvag: "finma.ch", chbvg: "bsv.admin.ch", chsnb: "snb.ch", chzahlung: "snb.ch", chhypo: "finma.ch", chnarilo: "finma.ch",
  chkkg: "admin.ch", chbeg: "admin.ch",
  chnachhalt: "finma.ch", chsix: "ser-ag.com",
};

/* Big-4- bzw. Kanzlei-Name (adv.f aus live.json) -> Logodatei in public/firms.
   Höhen pro Firma justiert, damit die Wortmarken optisch gleich groß wirken
   (die Deloitte-Marke ist sonst deutlich dominanter). */
const FIRM_LOGOS: Record<string, { file: string; h: string; hLg: string }> = {
  PwC: { file: "pwc.svg", h: "h-4", hLg: "h-5" },
  "PwC Legal": { file: "pwc.svg", h: "h-4", hLg: "h-5" },
  KPMG: { file: "kpmg.svg", h: "h-3.5", hLg: "h-4" },
  "Deloitte Legal": { file: "deloitte.svg", h: "h-2.5", hLg: "h-3" },
  "Waldeck Rechtsanwälte": { file: "waldeck.png", h: "h-4", hLg: "h-5" },
};

/** Logo einer Beratungsgesellschaft/Kanzlei; Fallback ist der Name als Text. */
export function FirmLogo({
  firm,
  large = false,
}: {
  firm: string;
  /** true = größere Variante (Detailseite), false = Listenzeile */
  large?: boolean;
}) {
  const logo = FIRM_LOGOS[firm];
  if (!logo) {
    return <span className="text-xs font-medium text-slate-600">{firm}</span>;
  }
  return (
    // eslint-disable-next-line @next/next/no-img-element
    <img
      src={`/firms/${logo.file}`}
      alt={firm}
      loading="lazy"
      className={`w-auto max-w-full object-contain object-left ${large ? logo.hLg : logo.h}`}
    />
  );
}

export function AuthorityLogo({
  src,
  className = "h-5",
  decorative = false,
}: {
  /** Quell-Domain, z. B. "eba.europa.eu" */
  src: string;
  className?: string;
  /** true, wenn der Behördenname direkt daneben steht */
  decorative?: boolean;
}) {
  const file = LOGOS[src];
  if (!file) return null;
  return (
    // eslint-disable-next-line @next/next/no-img-element
    <img
      src={`/authorities/${file}`}
      alt={decorative ? "" : authority(src)}
      aria-hidden={decorative || undefined}
      className={`w-auto max-w-28 object-contain object-left ${className}`}
    />
  );
}
