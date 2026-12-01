import type { Metadata } from "next";
import { Instrument_Serif, Inter, Manrope } from "next/font/google";
import { CookieConsent } from "@/components/cookie-consent";
import { DatafastIdentify } from "@/components/datafast-identify";
import { FeedbackWidget } from "@/components/feedback-widget";
import { HOME_DESCRIPTION, HOME_TITLE, pageMeta } from "@/lib/seo";
import { StoreProvider } from "@/lib/store";
import "./globals.css";

const inter = Inter({
  subsets: ["latin"],
  variable: "--font-app",
});

const manrope = Manrope({
  subsets: ["latin"],
  variable: "--font-manrope",
});

const instrumentSerif = Instrument_Serif({
  subsets: ["latin"],
  weight: "400",
  style: "italic",
  variable: "--font-instrument",
});

/* Vorgaben für Seiten ohne eigene Metadaten; jede indexierbare Seite setzt
   Titel, Beschreibung und Canonical selbst über pageMeta (lib/seo.ts). */
const defaults = pageMeta({ title: HOME_TITLE, description: HOME_DESCRIPTION, path: "/" });
export const metadata: Metadata = {
  metadataBase: new URL(process.env.APP_URL ?? "http://localhost:3001"),
  ...defaults,
  alternates: undefined,
  openGraph: { ...defaults.openGraph, url: undefined },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="de">
      <body className={`${inter.variable} ${manrope.variable} ${instrumentSerif.variable} font-sans`}>
        {/* DataFast-Queue: puffert Goal-Aufrufe, bis das Script nach Einwilligung
            lädt (components/cookie-consent.tsx) */}
        <script
          id="datafast-queue"
          dangerouslySetInnerHTML={{
            __html:
              "window.datafast=window.datafast||function(){window.datafast.q=window.datafast.q||[];window.datafast.q.push(arguments);};",
          }}
        />
        <StoreProvider>
          {children}
          <CookieConsent />
          <FeedbackWidget />
        </StoreProvider>
        <DatafastIdentify />
      </body>
    </html>
  );
}
