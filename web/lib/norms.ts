// Normenbestand je Rahmenwerk: alle einschlägigen Regelwerke, auch ältere,
// die noch (oder für Altfälle) anzuwenden sind. Die Chronologie in data.ts
// zeigt dagegen nur Änderungen. Pflege in norms.json.
import data from "./norms.json";

export interface Norm {
  titel: string;
  kurz: string;
  typ: string;
  fassung?: string;
  status: "gilt" | "teilweise" | "nur_altfaelle" | "nicht_anwendbar" | "ungeprueft";
  /** TT.MM.JJJJ */
  gueltig_ab?: string;
  anwendbar_bis?: string;
  nachfolger?: string;
  url?: string;
}

export const NORMS = data as Record<string, Norm[]>;
