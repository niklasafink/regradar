// Typen und reine Helfer der Scraper-Überwachung — ohne Server-Abhängigkeiten,
// damit auch die Client-Komponente (/admin/health) sie importieren kann.
// Serverlogik (Redis, Mail, Auth) liegt in lib/health.ts.

export const STALE_MS = 24 * 60 * 60 * 1000;

export type StepName = "crawl" | "big4" | "dedup" | "export" | "push";
export const STEP_NAMES: StepName[] = ["crawl", "big4", "dedup", "export", "push"];
export const STEP_LABEL: Record<StepName, string> = {
  crawl: "Crawl aller Quellen",
  big4: "Big4-Kanzleiartikel",
  dedup: "Dubletten-Abgleich",
  export: "Web-Export (live.json)",
  push: "Commit, Push, Deploy",
};

export type SourceState = {
  id: string;
  name: string;
  enabled: boolean;
  lastSuccessAt: string | null;
  lastDocumentAt: string | null;
  /** Abrufintervall der Quelle; wöchentliche Quellen sind erst nach 2 Intervallen überfällig. */
  pollMinutes?: number | null;
  lastRunAt: string | null;
  lastRunStatus: string | null;
  lastError: string | null;
  docs: number;
  newLast7d: number;
  errorsLast7d: number;
};

export type HeartbeatState = {
  v: number;
  sentAt: string;
  receivedAt: string;
  host?: string;
  run?: {
    startedAt?: string;
    finishedAt?: string;
    exitCode?: number;
    steps?: Partial<Record<StepName, string>>;
  };
  stepsLastOk: Partial<Record<StepName, string>>;
  sources: SourceState[];
  big4?: Big4State[];
  /** Meldungen, für die die Detailseite mehrfach gescheitert ist. */
  richFailed?: { slug: string; error: string }[];
  /** Tote Primärquellen aus dem monatlichen Link-Check (scraper/linkcheck.py). */
  deadLinks?: { url: string; why: string }[];
};

/** Big-4-Kanzlei: lastFoundAt = jüngster neu gefundener Artikel (kein Lebenszeichen);
    lastSuccessAt = letzter Abruf mit lesbaren Einträgen (fehlt bei älteren Scraper-Ständen). */
export type Big4State = {
  firm: string;
  articles: number;
  lastFoundAt: string | null;
  trackedSince?: string | null;
  lastRunAt?: string | null;
  lastSuccessAt?: string | null;
  lastError?: string | null;
};

export type Problem = {
  /** "pipeline" | "step:<name>" | "source:<id>" | "big4:<Kanzlei>" | "richpage:<slug>" | "deadlink:<URL>" */
  key: string;
  label: string;
  since: string | null;
  detail: string;
};

export type AlertRecord = { since: string; lastMailAt: string; label: string };

export type RepairStep = {
  at: string;
  title: string;
  status: "running" | "ok" | "failed" | "info";
  detail?: string;
};

export type RepairState = {
  source: string;
  label: string;
  status: "requested" | "running" | "done" | "failed";
  requestedAt: string;
  updatedAt: string;
  steps: RepairStep[];
  result?: string;
};

export function isStale(iso: string | null | undefined, now = Date.now(), limitMs = STALE_MS): boolean {
  if (!iso) return true;
  const t = Date.parse(iso);
  return Number.isNaN(t) || now - t > limitMs;
}

/** Bewertung: Was ist länger als einen Tag nicht erfolgreich gelaufen?
    Ohne jedes Lebenszeichen wird nichts gemeldet (System noch nicht
    eingerichtet); ist das letzte Lebenszeichen selbst zu alt, gilt nur die
    Pipeline als ausgefallen — die mitgelieferten Quellstände wären veraltet. */
export function evaluate(state: HeartbeatState | null, now = Date.now()): Problem[] {
  if (!state) return [];
  if (isStale(state.receivedAt, now)) {
    return [
      {
        key: "pipeline",
        label: "Stundenlauf (Mac / launchd)",
        since: state.receivedAt,
        detail: "Kein Lebenszeichen mehr vom Rechner: Der stündliche Lauf ist nicht mehr angekommen.",
      },
    ];
  }
  const problems: Problem[] = [];
  for (const step of STEP_NAMES) {
    const last = state.stepsLastOk?.[step] ?? null;
    if (isStale(last, now)) {
      const lastStatus = state.run?.steps?.[step];
      problems.push({
        key: `step:${step}`,
        label: STEP_LABEL[step],
        since: last,
        detail: lastStatus ? `Letzter Lauf: ${lastStatus}` : "Noch nie erfolgreich",
      });
    }
  }
  for (const s of state.sources ?? []) {
    if (!s.enabled) continue;
    const limit = Math.max(STALE_MS, (s.pollMinutes ?? 0) * 2 * 60_000);
    if (isStale(s.lastSuccessAt, now, limit)) {
      problems.push({
        key: `source:${s.id}`,
        label: s.name,
        since: s.lastSuccessAt,
        detail: s.lastError ?? (s.lastRunStatus ? `Letzter Lauf: ${s.lastRunStatus}` : "Noch nie erfolgreich"),
      });
    }
  }
  // Kanzlei-Scraper: zählt der letzte Abruf mit lesbaren Einträgen, nicht der
  // letzte neue Artikel. Ohne Status (älterer Scraper) keine Bewertung; nie
  // erfolgreich → ab Beobachtungsbeginn gerechnet.
  for (const b of state.big4 ?? []) {
    if (b.lastSuccessAt === undefined) continue;
    const since = b.lastSuccessAt ?? b.trackedSince ?? null;
    if (!since || !isStale(since, now)) continue;
    problems.push({
      key: `big4:${b.firm}`,
      label: `Kanzlei ${b.firm}`,
      since: b.lastSuccessAt ?? null,
      detail: b.lastError ?? "Kein erfolgreicher Abruf",
    });
  }
  for (const r of state.richFailed ?? []) {
    problems.push({
      key: `richpage:${r.slug}`,
      label: `Detailseite fehlt: ${r.slug}`,
      since: null,
      detail: r.error,
    });
  }
  for (const d of state.deadLinks ?? []) {
    problems.push({ key: `deadlink:${d.url}`, label: `Toter Link: ${d.url}`, since: null, detail: d.why });
  }
  return problems;
}

/** Ziel eines Reparaturauftrags für ein Problem: Quelle oder die ganze Pipeline. */
export function repairTargetFor(key: string): string {
  return key.startsWith("source:") ? key.slice("source:".length) : "pipeline";
}

export function fmtBerlin(iso: string | null | undefined): string {
  if (!iso) return "nie";
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return iso;
  return new Date(t).toLocaleString("de-DE", {
    timeZone: "Europe/Berlin",
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }) + " Uhr";
}

