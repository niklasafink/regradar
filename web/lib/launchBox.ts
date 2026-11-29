// Einmaliger Hinweis oben in der Montagsmail vom 30.11.2026 (Nutzerwunsch
// 29.11.2026): Schweiz und Luxemburg sind neu. Nach dem Versand löschbar.
import { berlinParts } from "./schedule";

const WEEKLY_SLOT = "2026-11-30T06:00:00.000Z";

/** Wochenmail: solange der Slot vom 30.11. läuft (auch bei später Freigabe).
    Tages-Abonnenten: nur am 30.11. selbst, sonst stünde die Box täglich da. */
export function launchBox(
  now: Date,
  slot: Date,
  daily: boolean,
  base: string,
): { html: string; text: string[] } | null {
  const b = berlinParts(now);
  const show = daily ? b.y === 2026 && b.m === 11 && b.d === 30 : slot.toISOString() === WEEKLY_SLOT;
  if (!show) return null;
  const title = "Neu: Rahmenwerke aus der Schweiz und aus Luxemburg";
  const body = "Regulatory Radar deckt jetzt auch die Schweiz (u. a. FINMA, GwG, FinfraG) und Luxemburg (u. a. CSSF) ab.";
  const how = "Damit Sie diese Meldungen künftig auch bekommen: Geben Sie auf der Startseite noch einmal Ihre E-Mail-Adresse ein, klicken Sie zusätzlich die Flaggen Schweiz und Luxemburg an und bestätigen Sie den Link in der E-Mail.";
  return {
    html: `<div style="margin:16px 0 8px;border:1px solid #0f172a;border-radius:8px;padding:12px 14px;font-size:13px;line-height:1.55;color:#0f172a">
      <p style="margin:0 0 4px;font-weight:700">${title}</p>
      <p style="margin:0">${body} ${how} <a href="${base}/" style="color:#0f172a;font-weight:600;white-space:nowrap">Zur Startseite</a></p>
    </div>`,
    text: [title, `${body} ${how}`, `Zur Startseite: ${base}/`, ""],
  };
}
