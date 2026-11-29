import { createHmac, timingSafeEqual } from "node:crypto";
import { Resend, type ErrorResponse } from "resend";
import { PROVIDERS } from "./data";

const SECRET = process.env.SUBSCRIBE_SECRET ?? "dev-secret";
const TOKEN_TTL_MS = 1000 * 60 * 60 * 48; // Bestätigungslink 48h gültig

// Benachrichtigungs-Rhythmus des Update-Newsletters. Standard ist "weekly"
// (montags 12:00 gesammelt, nach QS und Freigabe); "daily" wählt man bei der
// Anmeldung oder über den Umschalter am Ende der Update-Mails.
export type Frequency = "daily" | "weekly";

export type SubscribePayload = {
  email: string;
  providers: string[];
  freq: Frequency;
  // Rahmenwerk-IDs; leer = keine Einschränkung (alle Updates der Institutsart).
  frameworks: string[];
  // Institutsarten unter „Weitere Institute“ (lib/subtypes.ts); nur mit OTH.
  arts?: string[];
  // Gewählte Rechtsräume (lib/juris.ts).
  juris?: string[];
  exp: number;
};

const escapeHtml = (s: string) =>
  s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

function sign(data: string) {
  return createHmac("sha256", SECRET).update(data).digest("base64url");
}

export function createToken(
  email: string,
  providers: string[],
  freq: Frequency = "weekly",
  frameworks: string[] = [],
  arts: string[] = [],
  juris: string[] = [],
): string {
  const payload = Buffer.from(
    JSON.stringify({ email, providers, freq, frameworks, ...(arts.length ? { arts } : {}), ...(juris.length ? { juris } : {}), exp: Date.now() + TOKEN_TTL_MS }),
  ).toString("base64url");
  return `${payload}.${sign(payload)}`;
}

export function verifyToken(token: string): SubscribePayload | null {
  const [payload, sig] = token.split(".");
  if (!payload || !sig) return null;
  const expected = sign(payload);
  const a = Buffer.from(sig);
  const b = Buffer.from(expected);
  if (a.length !== b.length || !timingSafeEqual(a, b)) return null;
  try {
    const data = JSON.parse(
      Buffer.from(payload, "base64url").toString(),
    ) as SubscribePayload & { provider?: string };
    if (typeof data.email !== "string" || Date.now() > data.exp) return null;
    // Alt-Tokens (bis 48h nach Umstellung) trugen ein einzelnes provider-Feld.
    if (!Array.isArray(data.providers)) {
      data.providers = data.provider ? [data.provider] : [];
    }
    if (data.freq !== "daily") data.freq = "weekly";
    // Alt-Tokens ohne frameworks-Feld: keine Rahmenwerk-Einschränkung.
    if (!Array.isArray(data.frameworks)) data.frameworks = [];
    if (!Array.isArray(data.arts)) data.arts = [];
    if (!Array.isArray(data.juris)) data.juris = [];
    return data;
  } catch {
    return null;
  }
}

// Identify-Token für Newsletter-Links: hängt an Site-Links in Abonnenten-Mails
// (?df=…). Beim Klick verknüpft /api/df die E-Mail server-seitig mit dem
// DataFast-Besucherprofil — so kommen auch Bestandsabonnenten unter "Users".
// Unbegrenzt gültig (wie der Abmelde-Link), eigener act-Wert gegen Missbrauch.
export function createIdToken(email: string): string {
  const payload = Buffer.from(
    JSON.stringify({ email: email.toLowerCase(), act: "df" }),
  ).toString("base64url");
  return `${payload}.${sign(payload)}`;
}

export function verifyIdToken(token: string): string | null {
  const [payload, sig] = token.split(".");
  if (!payload || !sig) return null;
  const a = Buffer.from(sig);
  const b = Buffer.from(sign(payload));
  if (a.length !== b.length || !timingSafeEqual(a, b)) return null;
  try {
    const data = JSON.parse(Buffer.from(payload, "base64url").toString()) as {
      email?: string;
      act?: string;
    };
    return data.act === "df" && typeof data.email === "string" ? data.email : null;
  } catch {
    return null;
  }
}

/** Antwortadresse aller ausgehenden Mails. Seit 02.09.2026 empfängt Resend
    für regradar.de (MX → inbound-smtp.eu-west-1.amazonaws.com), daher ist die
    Absenderadresse selbst die Antwortadresse; /api/inbound leitet alles an den
    Betreiber weiter. Überschreibbar per RESEND_REPLY_TO. */
export function replyToAddress(): string {
  return process.env.RESEND_REPLY_TO ?? process.env.RESEND_FROM ?? "antwort@mordibo.resend.app";
}

/** Absender + Reply-To für alle ausgehenden Mails (eine Stelle statt zehn). */
export function senderFields(): { from: string; replyTo: string } {
  return {
    from: `Niklas von RegRadar <${process.env.RESEND_FROM ?? "onboarding@resend.dev"}>`,
    replyTo: replyToAddress(),
  };
}

// Resend erlaubt 2 API-Requests pro Sekunde. Massenversand-Loops holen sich
// einen Pacer und rufen ihn vor jedem Send auf; er wartet, bis seit dem
// letzten Aufruf mindestens `intervalMs` vergangen sind (600 ms ≈ 1,7/s,
// Puffer für parallele Einzelmails wie Freigabe-/Notify-Sends).
export function createSendPacer(intervalMs = 600): () => Promise<void> {
  let next = 0;
  return async () => {
    const wait = next - Date.now();
    if (wait > 0) await new Promise((r) => setTimeout(r, wait));
    next = Date.now() + intervalMs;
  };
}

// Freigabe-Token für den Newsletter-Versand: Der Cron verschickt zunächst nur
// eine Vorschau an den Betreiber; erst der Klick auf den Freigabe-Link (mit
// diesem Token) löst den Versand an den Verteiler aus. 7 Tage gültig, damit
// eine Freigabe auch später in der Woche noch freigegeben werden kann.
export type ApproveKind = "updates" | "frameworks" | "praxis";

export const APPROVE_LABEL: Record<ApproveKind, string> = {
  updates: "Update-Newsletter",
  frameworks: "Rahmenwerk-Newsletter",
  praxis: "Praxis- und Fristen-Newsletter",
};
const APPROVE_TTL_MS = 1000 * 60 * 60 * 24 * 7;

export function createApproveToken(kind: ApproveKind): string {
  const payload = Buffer.from(
    JSON.stringify({ act: "nl-approve", kind, exp: Date.now() + APPROVE_TTL_MS }),
  ).toString("base64url");
  return `${payload}.${sign(payload)}`;
}

export function verifyApproveToken(token: string): ApproveKind | null {
  const [payload, sig] = token.split(".");
  if (!payload || !sig) return null;
  const a = Buffer.from(sig);
  const b = Buffer.from(sign(payload));
  if (a.length !== b.length || !timingSafeEqual(a, b)) return null;
  try {
    const data = JSON.parse(Buffer.from(payload, "base64url").toString()) as {
      act?: string;
      kind?: string;
      exp?: number;
    };
    if (data.act !== "nl-approve" || Date.now() > (data.exp ?? 0)) return null;
    return data.kind === "updates" || data.kind === "frameworks" || data.kind === "praxis"
      ? data.kind
      : null;
  } catch {
    return null;
  }
}

/** Allgemeines signiertes Token (HMAC wie alle Mail-Links) mit Zweck `act`
    und Ablaufzeit, z. B. für die Freigabe des LinkedIn-Tagesposts. */
export function createSignedToken(act: string, data: Record<string, string>, ttlMs: number): string {
  const payload = Buffer.from(JSON.stringify({ ...data, act, exp: Date.now() + ttlMs })).toString("base64url");
  return `${payload}.${sign(payload)}`;
}

export function verifySignedToken(token: string, act: string): Record<string, string> | null {
  const [payload, sig] = token.split(".");
  if (!payload || !sig) return null;
  const a = Buffer.from(sig);
  const b = Buffer.from(sign(payload));
  if (a.length !== b.length || !timingSafeEqual(a, b)) return null;
  try {
    const data = JSON.parse(Buffer.from(payload, "base64url").toString()) as Record<string, unknown>;
    if (data.act !== act || Date.now() > Number(data.exp ?? 0)) return null;
    return Object.fromEntries(Object.entries(data).map(([k, v]) => [k, String(v)]));
  } catch {
    return null;
  }
}

/** Adresse, die Newsletter vor dem Versand freigeben muss. */
export function approverAddress(): string {
  return (
    process.env.NEWSLETTER_APPROVER ??
    process.env.NOTIFY_EMAIL ??
    "niklas.fink@hotmail.de"
  );
}

/** Freigabe-Anfrage an den Betreiber: Zusammenfassung, Freigeben-Button,
    optional der QS-Bericht und darunter die vollständige Vorschau der
    Newsletter-Mail. */
export async function sendApprovalRequest(
  kind: ApproveKind,
  summary: string,
  previewHtml: string,
  qa?: { ok: boolean; text: string },
  /** Zustellung zu einem festen Zeitpunkt (Resend scheduledAt), sonst sofort. */
  scheduledAt?: string,
): Promise<void> {
  const apiKey = process.env.RESEND_API_KEY;
  if (!apiKey) throw new Error("RESEND_API_KEY fehlt in web/.env.local");
  const resend = new Resend(apiKey);
  const base = process.env.APP_URL ?? "http://localhost:3000";
  const approveUrl = `${base}/api/newsletter/approve?token=${encodeURIComponent(
    createApproveToken(kind),
  )}`;
  const label = APPROVE_LABEL[kind];
  const qaTitle = qa ? (qa.ok ? "Automatische QS abgeschlossen" : "QS mit Hinweisen, bitte prüfen") : "";
  const qaHtml = qa
    ? `<div style="border:1px solid ${qa.ok ? "#bbf7d0" : "#fecaca"};background:${qa.ok ? "#f0fdf4" : "#fef2f2"};border-radius:8px;padding:12px 16px;margin:0 0 20px;font-size:13px;line-height:1.5">
         <strong>${qaTitle}</strong>
         <div style="white-space:pre-wrap;margin-top:6px">${escapeHtml(qa.text).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")}</div>
       </div>`
    : "";
  const qaText = qa ? `\n${qaTitle}:\n${qa.text.replace(/\*\*(.+?)\*\*/g, "$1")}\n` : "";

  const { error } = await resend.emails.send({
    ...senderFields(),
    to: approverAddress(),
    ...(scheduledAt ? { scheduledAt } : {}),
    subject: `${qa && !qa.ok ? "QS-Hinweise · " : ""}Freigabe erforderlich: ${summary}`,
    text: `${label} wartet auf Freigabe: ${summary}

${qaText}
Freigeben (löst den Versand an alle Abonnenten aus):
${approveUrl}

Ohne Klick wird nichts verschickt. Der Link ist 7 Tage gültig; der nächste
Cron-Lauf erinnert mit einer neuen Vorschau, solange nichts freigegeben ist.`,
    html: `
      <div style="font-family:system-ui,sans-serif;max-width:560px;margin:0 auto;color:#0f172a">
        <p style="font-size:18px"><strong>regulatory</strong><em>radar</em></p>
        <p style="background:#fef9c3;border:1px solid #fde047;border-radius:8px;padding:12px 16px;font-size:14px;line-height:1.5">
          <strong>${label} wartet auf Freigabe:</strong> ${summary}.<br>
          Erst dein Klick löst den Versand an den Verteiler aus — ohne Klick geht nichts raus.
        </p>
        <p style="margin:20px 0 28px">
          <a href="${approveUrl}"
             style="background:#0f172a;color:#fff;padding:12px 24px;border-radius:9999px;text-decoration:none;font-weight:600">
            Freigeben und an alle senden →
          </a>
        </p>
        ${qaHtml}
        <p style="color:#64748b;font-size:12px;margin:0 0 20px">
          Link 7 Tage gültig. Unten die Vorschau der Mail, wie Abonnenten sie
          (gefiltert nach ihren Anbietertypen) erhalten.
        </p>
        <div style="border:1px solid #e2e8f0;border-radius:12px;overflow:hidden">
          ${previewHtml}
        </div>
      </div>`,
  });
  if (error) throw new Error(error.message);
}

/** Resend-Tages-/Monatslimit erreicht (Plan-Kontingent) — anders als das
    2/s-Rate-Limit, das der Pacer in createSendPacer schon abfängt, lässt sich
    das nicht durch Warten innerhalb desselben Laufs beheben. */
export function isQuotaExceededError(
  error: Pick<ErrorResponse, "name"> | null | undefined,
): boolean {
  return error?.name === "daily_quota_exceeded" || error?.name === "monthly_quota_exceeded";
}

/** Sofort-Mail an den Betreiber, wenn ein Sendelauf am Resend-Kontingent
    scheitert. Die noch offenen Abonnenten sind sicher: Ihr Wasserzeichen
    wurde nicht vorgerückt (s. Kommentare in den Sendeläufen), es geht nichts
    doppelt oder verloren. Der stündliche Health-Check (lib/health.ts)
    schickt, solange der Block besteht, einmal täglich automatisch eine neue
    Freigabe-Anfrage für den Rest — der eigentliche Versand startet weiterhin
    erst nach einem erneuten Klick des Betreibers. */
export async function sendQuotaExceededAlert(
  kind: ApproveKind,
  errorName: string,
  sent: number,
  remaining: number,
): Promise<void> {
  const apiKey = process.env.RESEND_API_KEY;
  if (!apiKey) return;
  const resend = new Resend(apiKey);
  const label = APPROVE_LABEL[kind];
  const limitLabel = errorName === "monthly_quota_exceeded" ? "Monatslimit" : "Tageslimit";

  const { error } = await resend.emails.send({
    ...senderFields(),
    to: approverAddress(),
    subject: `Resend-${limitLabel} erreicht: ${label} pausiert`,
    text: `${label}: Resend-${limitLabel} erreicht, Versand pausiert.

${sent} Mail(s) sind raus. ${remaining} Abonnenten haben noch nichts erhalten — sie sind sicher: ihr Wasserzeichen wurde nicht vorgerückt, es geht nichts doppelt oder verloren.

Sobald das Limit zurückgesetzt ist, schickt regulatoryradar automatisch (spätestens beim nächsten stündlichen Check) eine neue Freigabe-Anfrage für die restlichen Abonnenten. Es geht wie immer erst nach deiner erneuten Bestätigung etwas raus.`,
    html: `
      <div style="font-family:system-ui,sans-serif;max-width:540px;margin:0 auto;color:#0f172a">
        <p style="font-size:18px"><strong>regulatory</strong><em>radar</em></p>
        <p style="background:#fef2f2;border:1px solid #fecaca;border-radius:8px;padding:12px 16px;font-size:14px;line-height:1.5">
          <strong>${label}: Resend-${limitLabel} erreicht, Versand pausiert.</strong>
        </p>
        <p style="font-size:14px;line-height:1.6;color:#334155">
          <strong>${sent}</strong> Mail(s) sind raus. <strong>${remaining}</strong> Abonnenten haben noch
          nichts erhalten — sie sind sicher: ihr Wasserzeichen wurde nicht vorgerückt, es geht nichts
          doppelt oder verloren.
        </p>
        <p style="font-size:14px;line-height:1.6;color:#334155">
          Sobald das Limit zurückgesetzt ist, schickt regulatoryradar automatisch (spätestens beim nächsten
          stündlichen Check) eine neue Freigabe-Anfrage für die restlichen Abonnenten. Es geht wie immer
          erst nach deiner erneuten Bestätigung etwas raus.
        </p>
      </div>`,
  });
  if (error) throw new Error(error.message);
}

/** Farbiger Hinweis oben in jeder Abonnenten-Mail: Institut hinterlegen
    (Konto per Anmeldelink) bzw. wieder anmelden. Die Links tragen keine
    Query, damit addIdentifyParam den df-Token anhängt; /profil füllt damit
    die E-Mail-Adresse vor. `profile` = Name des Kontoprofils, falls vorhanden. */
export function profileBanner(base: string, profile?: string | null): { html: string; text: string } {
  const a = (href: string, label: string) =>
    `<a href="${href}" style="color:#1d4ed8;font-weight:600;white-space:nowrap">${label}</a>`;
  const body = profile
    ? `<strong>Einschlägigkeit für ${escapeHtml(profile)}:</strong> Der Status steht bei jedem Update. ${a(`${base}/profil#anmelden`, "Profil verwalten")}`
    : `<strong>Für Ihr Institut einschlägig?</strong> Hinterlegen Sie Ihr Institut, dann steht der Status bei jedem Update. ${a(`${base}/profil`, "Institut hinterlegen")}`;
  return {
    html: `<p style="margin:16px 0 8px;background:#eff6ff;border:1px solid #bfdbfe;border-radius:8px;padding:10px 14px;font-size:13px;line-height:1.5;color:#0f172a">${body}</p>`,
    text: profile
      ? `Einschlägigkeit für ${profile}: Profil verwalten unter ${base}/profil#anmelden`
      : `Für Ihr Institut einschlägig? Institut hinterlegen: ${base}/profil`,
  };
}

// Abmelde-Token: unbegrenzt gültig, damit der Link in alten Mails funktioniert.
export function createUnsubToken(email: string): string {
  const payload = Buffer.from(
    JSON.stringify({ email: email.toLowerCase(), act: "unsub" }),
  ).toString("base64url");
  return `${payload}.${sign(payload)}`;
}

export function verifyUnsubToken(token: string): string | null {
  const [payload, sig] = token.split(".");
  if (!payload || !sig) return null;
  const a = Buffer.from(sig);
  const b = Buffer.from(sign(payload));
  if (a.length !== b.length || !timingSafeEqual(a, b)) return null;
  try {
    const data = JSON.parse(Buffer.from(payload, "base64url").toString()) as {
      email?: string;
      act?: string;
    };
    return data.act === "unsub" && typeof data.email === "string"
      ? data.email
      : null;
  } catch {
    return null;
  }
}

// Rhythmus-Umschalter am Ende jeder Update-Mail: Ein Klick auf "täglich" bzw.
// "wöchentlich" stellt den Rhythmus ohne Login um. Der Token trägt Adresse
// und Ziel-Rhythmus, ist unbefristet gültig (wie der Abmelde-Link) und lässt
// sich nicht zum Abmelden missbrauchen (eigener act-Wert).
export function createFreqToken(email: string, freq: Frequency): string {
  const payload = Buffer.from(
    JSON.stringify({ email: email.toLowerCase(), act: "freq", freq }),
  ).toString("base64url");
  return `${payload}.${sign(payload)}`;
}

export function verifyFreqToken(
  token: string,
): { email: string; freq: Frequency } | null {
  const [payload, sig] = token.split(".");
  if (!payload || !sig) return null;
  const a = Buffer.from(sig);
  const b = Buffer.from(sign(payload));
  if (a.length !== b.length || !timingSafeEqual(a, b)) return null;
  try {
    const data = JSON.parse(Buffer.from(payload, "base64url").toString()) as {
      email?: string;
      act?: string;
      freq?: string;
    };
    if (data.act !== "freq" || typeof data.email !== "string") return null;
    if (data.freq !== "daily" && data.freq !== "weekly") return null;
    return { email: data.email, freq: data.freq };
  } catch {
    return null;
  }
}

export async function sendConfirmationEmail(
  email: string,
  providers: string[],
  providerLabels: string[] = [],
  freq: Frequency = "weekly",
  frameworks: string[] = [],
  frameworkLabels: string[] = [],
  arts: string[] = [],
  juris: string[] = [],
) {
  const apiKey = process.env.RESEND_API_KEY;
  if (!apiKey) {
    throw new Error("RESEND_API_KEY fehlt in web/.env.local");
  }
  const resend = new Resend(apiKey);
  const base = process.env.APP_URL ?? "http://localhost:3000";
  const confirmUrl = `${base}/api/confirm?token=${encodeURIComponent(
    createToken(email, providers, freq, frameworks, arts, juris),
  )}`;
  // Mit Rahmenwerk-Auswahl gilt nur diese; sonst die Institutsarten.
  const scopeLabels = frameworkLabels.length ? frameworkLabels : providerLabels;
  const scopeLead = frameworkLabels.length ? "ausschließlich zu Updates für" : "zu Updates für";
  const scope = scopeLabels.length
    ? ` ${scopeLead}: <strong>${scopeLabels.map(escapeHtml).join(", ")}</strong>`
    : "";

  const textScope = scopeLabels.length
    ? ` ${scopeLead}: ${scopeLabels.join(", ")}`
    : "";

  const rhythm =
    freq === "weekly"
      ? "einmal pro Woche, montags gesammelt; dienstags Aufsichtspraxis und Fristen"
      : "täglich, sofern es neue Updates gibt";

  const { error } = await resend.emails.send({
    ...senderFields(),
    to: email,
    subject: "Bitte bestätigen: Update-Benachrichtigungen von Regulatory Radar",
    text: `regulatoryradar

bitte bestätigen Sie mit einem Klick, dass wir Sie kostenlos per E-Mail über neue regulatorische Updates${textScope} benachrichtigen dürfen (${rhythm}):

${confirmUrl}

Der Link ist 48 Stunden gültig. Wenn Sie diese E-Mail nicht angefordert haben, ignorieren Sie sie einfach — es wird nichts gespeichert.

Impressum: ${base}/impressum
Datenschutz: ${base}/datenschutz`,
    html: `
      <div style="font-family:system-ui,sans-serif;max-width:540px;margin:0 auto;color:#0f172a">
        <p style="font-size:18px"><strong>regulatory</strong><em>radar</em></p>
        <p>bitte bestätigen Sie mit einem Klick, dass wir Sie kostenlos per
        E-Mail über neue regulatorische Updates${scope} benachrichtigen dürfen
        (${rhythm}):</p>
        <p style="margin:28px 0">
          <a href="${confirmUrl}"
             style="background:#0f172a;color:#fff;padding:12px 24px;border-radius:9999px;text-decoration:none;font-weight:600">
            Benachrichtigungen aktivieren
          </a>
        </p>
        <p style="color:#64748b;font-size:13px">Der Link ist 48 Stunden gültig.
        Wenn Sie diese E-Mail nicht angefordert haben, ignorieren Sie sie einfach —
        es wird nichts gespeichert.</p>
        <p style="margin:24px 0 0;padding-top:12px;border-top:1px solid #f1f5f9;font-size:12px;color:#94a3b8">
          <a href="${base}/impressum" style="color:#64748b">Impressum</a> &nbsp;
          <a href="${base}/datenschutz" style="color:#64748b">Datenschutz</a>
        </p>
      </div>`,
  });
  if (error) throw new Error(error.message);
}

// Interne Benachrichtigung an den Betreiber: beim Absenden des Formulars
// ("requested"), bei der ersten Bestätigung ("confirmed") und wenn ein
// bestehender Abonnent neue Quellen hinzufügt ("expanded"). Wiederholte
// Aufrufe desselben Bestätigungslinks (z. B. durch Mail-Scanner) ändern
// nichts mehr und lösen daher keine Mail aus.
const NOTIFY_TEXT = {
  requested: {
    subject: "Neue Anmeldung",
    line: "Neue Newsletter-Anmeldung (Bestätigungsmail verschickt)",
  },
  confirmed: {
    subject: "Abo bestätigt",
    line: "Newsletter-Anmeldung bestätigt",
  },
  expanded: {
    subject: "Abo erweitert",
    line: "Bestehender Abonnent hat neue Quellen hinzugefügt",
  },
} as const;

/** Interne Mail an den Betreiber nach einer Abmeldung. Bewusst ohne
    Löschpflicht-Details in der Mail; Hintergrund: Der Upstash-Eintrag ist zu
    diesem Zeitpunkt bereits gelöscht, das DataFast-Profil muss separat
    manuell entfernt werden (kein API-Delete). */
export async function sendUnsubscribeNotification(subscriberEmail: string) {
  const apiKey = process.env.RESEND_API_KEY;
  if (!apiKey) return;
  const resend = new Resend(apiKey);
  const to = process.env.NOTIFY_EMAIL ?? "niklas.fink@hotmail.de";

  const { error } = await resend.emails.send({
    ...senderFields(),
    to,
    subject: `Abmeldung: ${subscriberEmail}`,
    html: `
      <div style="font-family:system-ui,sans-serif;max-width:540px;margin:0 auto;color:#0f172a">
        <p style="font-size:18px"><strong>regulatory</strong><em>radar</em></p>
        <p>Newsletter-Abmeldung:</p>
        <p><strong>${subscriberEmail}</strong></p>
        <p style="color:#64748b;font-size:13px">${new Date().toLocaleString("de-DE", { timeZone: "Europe/Berlin" })} Uhr</p>
      </div>`,
  });
  if (error) throw new Error(error.message);
}

/** Bestätigung an den Abonnenten selbst nach erfolgreicher Abmeldung — damit
    eine (z. B. versehentliche oder durch einen Link-Scanner ausgelöste)
    Abmeldung nicht unbemerkt bleibt. Enthält den Weg zurück zur Anmeldung. */
export async function sendUnsubscribeConfirmation(subscriberEmail: string) {
  const apiKey = process.env.RESEND_API_KEY;
  if (!apiKey) return;
  const resend = new Resend(apiKey);
  const base = process.env.APP_URL ?? "http://localhost:3000";
  const text = [
    "regulatoryradar",
    "",
    "Sie wurden abgemeldet.",
    `${subscriberEmail} erhält ab sofort keine Update-Benachrichtigungen mehr von Regulatory Radar.`,
    "",
    `Das war ein Versehen? Sie können sich jederzeit neu anmelden: ${base}/#newsletter`,
    "",
    `Impressum: ${base}/impressum`,
    `Datenschutz: ${base}/datenschutz`,
  ].join("\n");
  const { error } = await resend.emails.send({
    ...senderFields(),
    to: subscriberEmail,
    subject: "Sie wurden abgemeldet – Regulatory Radar",
    text,
    html: `
      <div style="background:#ffffff;padding:32px 16px">
      <div style="font-family:'Helvetica Neue',Helvetica,Arial,sans-serif;max-width:560px;margin:0 auto;color:#0f172a">
        <p style="margin:0 0 28px;font-size:18px"><strong>regulatory</strong><em style="font-weight:300">radar</em></p>
        <h1 style="margin:0 0 12px;font-size:24px;font-weight:500;letter-spacing:-0.02em">Sie wurden abgemeldet.</h1>
        <p style="margin:0 0 20px;font-size:15px;line-height:1.6;color:#475569">
          <strong style="color:#0f172a">${subscriberEmail}</strong> erhält ab sofort keine
          Update-Benachrichtigungen mehr von Regulatory Radar.
        </p>
        <p style="margin:0 0 8px;font-size:14px;color:#475569">Das war ein Versehen?</p>
        <p style="margin:0 0 32px">
          <a href="${base}/#newsletter"
             style="display:inline-block;white-space:nowrap;background:#0f172a;color:#ffffff;padding:12px 24px;border-radius:9999px;text-decoration:none;font-weight:600;font-size:14px">
            Erneut anmelden →
          </a>
        </p>
        <p style="margin:0;padding-top:16px;border-top:1px solid #f1f5f9;font-size:12px;color:#94a3b8;line-height:1.6">
          <a href="${base}/impressum" style="color:#64748b">Impressum</a> &nbsp;
          <a href="${base}/datenschutz" style="color:#64748b">Datenschutz</a>
        </p>
      </div>
      </div>`,
  });
  if (error) throw new Error(error.message);
}

export async function sendSubscriberNotification(
  subscriberEmail: string,
  providers: string[],
  stage: keyof typeof NOTIFY_TEXT,
  frameworkLabels: string[] = [],
) {
  const apiKey = process.env.RESEND_API_KEY;
  if (!apiKey) return;
  const resend = new Resend(apiKey);
  const to = process.env.NOTIFY_EMAIL ?? "niklas.fink@hotmail.de";
  // Interne IDs ("CI", "IF") ausschreiben ("Bank / Kreditinstitut", …).
  const labels = providers.map(
    (id) => PROVIDERS.find((p) => p.id === id)?.n.de ?? id,
  );

  const { error } = await resend.emails.send({
    ...senderFields(),
    to,
    subject: `${NOTIFY_TEXT[stage].subject}: ${subscriberEmail}`,
    html: `
      <div style="font-family:system-ui,sans-serif;max-width:540px;margin:0 auto;color:#0f172a">
        <p style="font-size:18px"><strong>regulatory</strong><em>radar</em></p>
        <p>${NOTIFY_TEXT[stage].line}:</p>
        <p><strong>${subscriberEmail}</strong></p>
        <p>Zielgruppen: ${labels.join(", ") || "—"}</p>
        <p>Rahmenwerke: ${frameworkLabels.map(escapeHtml).join(", ") || "alle"}</p>
        <p style="color:#64748b;font-size:13px">${new Date().toLocaleString("de-DE", { timeZone: "Europe/Berlin" })} Uhr</p>
      </div>`,
  });
  if (error) throw new Error(error.message);
}
