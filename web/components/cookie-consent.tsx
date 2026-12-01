"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useStore } from "@/lib/store";

/**
 * Cookie-/Consent-Banner nach Vorbild vergabehero.eu (Karte unten rechts).
 *
 * Ohne Einwilligung läuft nur notwendige Technik (Hosting, Sprachwahl).
 * DataFast läuft ohne Einwilligung cookielos (reine Reichweitenmessung), die
 * volle Variante und Google Analytics (nur wenn NEXT_PUBLIC_GA_ID gesetzt)
 * laden erst nach der Analyse-Einwilligung; sie deckt auch die Verknüpfung mit der
 * Newsletter-E-Mail ab (identify-Guard in lib/track.ts). So steht es in der
 * Datenschutzerklärung.
 */

const STORAGE_KEY = "rr.consent";
const OPEN_EVENT = "rr-consent-open";
const GRANT_EVENT = "rr-consent-granted";
const GA_ID = process.env.NEXT_PUBLIC_GA_ID;

type Consent = { v: 1; analytics: boolean; ts: string };

function readConsent(): Consent | null {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const c = JSON.parse(raw) as Consent;
    return typeof c?.analytics === "boolean" ? c : null;
  } catch {
    return null;
  }
}

function writeConsent(analytics: boolean): Consent {
  const c: Consent = { v: 1, analytics, ts: new Date().toISOString() };
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(c));
  } catch {}
  return c;
}

let dataFastLoaded = false;

/** Ohne Einwilligung die cookielose Variante (kein Cookie, tägliche Hash-ID
    auf dem Server), mit Einwilligung die volle Variante. Pro Seitenaufruf
    wird nur eine geladen; nach Einwilligung greift die volle ab dem
    nächsten Seitenaufruf. */
function loadDataFast(consented: boolean) {
  if (dataFastLoaded || typeof document === "undefined") return;
  dataFastLoaded = true;
  const s = document.createElement("script");
  s.defer = true;
  s.src = consented
    ? "https://datafa.st/js/script.js"
    : "https://datafa.st/js/script.cookieless.js";
  s.dataset.websiteId = "dfid_7B0yBIFRvLP0qQU8RjMFI";
  s.dataset.domain = "regradar.de";
  document.head.appendChild(s);
}

/** Entfernt DataFast-Cookies ohne Einwilligung (auch Altbestand und Widerruf). */
function dropDataFastCookies() {
  const parts = window.location.hostname.split(".");
  const domains = ["", `; domain=.${parts.slice(-2).join(".")}`];
  for (const name of ["datafast_visitor_id", "datafast_session_id"]) {
    for (const domain of domains) {
      document.cookie = `${name}=; path=/; max-age=0${domain}`;
    }
  }
}

function loadAnalytics() {
  loadDataFast(true);
  loadGoogleAnalytics();
}

let gaLoaded = false;

function loadGoogleAnalytics() {
  if (!GA_ID || gaLoaded || typeof document === "undefined") return;
  gaLoaded = true;
  const s = document.createElement("script");
  s.async = true;
  s.src = `https://www.googletagmanager.com/gtag/js?id=${GA_ID}`;
  document.head.appendChild(s);
  const inline = document.createElement("script");
  inline.textContent = [
    "window.dataLayer=window.dataLayer||[];",
    "function gtag(){dataLayer.push(arguments);}",
    "gtag('js',new Date());",
    `gtag('config','${GA_ID}',{anonymize_ip:true});`,
  ].join("");
  document.head.appendChild(inline);
}

/** Liegt aktuell eine Analyse-Einwilligung vor? (z. B. Guard für identify) */
export function hasAnalyticsConsent(): boolean {
  if (typeof window === "undefined") return false;
  return readConsent()?.analytics === true;
}

/** Hat der Besucher den Banner bereits entschieden (egal wie)? Andere
    Overlays unten rechts (Feedback-Widget) warten darauf. */
export function hasConsentDecision(): boolean {
  if (typeof window === "undefined") return false;
  return readConsent() !== null;
}

/** Erteilt die Analyse-Einwilligung programmatisch — etwa beim Newsletter-
    Abonnieren, wo der Klick als Einwilligung gilt (überschreibt auch eine
    frühere Ablehnung). Schließt einen ggf. offenen Banner. */
export function grantAnalyticsConsent() {
  writeConsent(true);
  loadAnalytics();
  window.dispatchEvent(new Event(GRANT_EVENT));
}

/** Öffnet den Banner erneut, z. B. aus Footer oder Datenschutzerklärung. */
export function openConsentSettings() {
  window.dispatchEvent(new Event(OPEN_EVENT));
}

/** Text-Link „Cookie-Einstellungen", der den Banner wieder öffnet. */
export function ConsentSettingsLink({ className = "" }: { className?: string }) {
  const { lang } = useStore();
  return (
    <button
      type="button"
      onClick={openConsentSettings}
      className={`hover:text-slate-900 ${className}`}
    >
      {lang === "de" ? "Cookie-Einstellungen" : "Cookie settings"}
    </button>
  );
}

export function CookieConsent() {
  const { lang } = useStore();
  const de = lang === "de";
  const [visible, setVisible] = useState(false);
  const [settings, setSettings] = useState(false);
  const [analytics, setAnalytics] = useState(false);

  useEffect(() => {
    const stored = readConsent();
    if (!stored) setVisible(true);
    if (stored?.analytics) loadAnalytics();
    else {
      dropDataFastCookies();
      loadDataFast(false);
    }
    const open = () => {
      setAnalytics(readConsent()?.analytics ?? false);
      setSettings(true);
      setVisible(true);
    };
    const granted = () => {
      setVisible(false);
      setSettings(false);
    };
    window.addEventListener(OPEN_EVENT, open);
    window.addEventListener(GRANT_EVENT, granted);
    return () => {
      window.removeEventListener(OPEN_EVENT, open);
      window.removeEventListener(GRANT_EVENT, granted);
    };
  }, []);

  const decide = (allowAnalytics: boolean) => {
    writeConsent(allowAnalytics);
    if (allowAnalytics) {
      window.datafast?.("cookie_consent_decided", { analytics: "granted" });
      loadAnalytics();
    } else {
      dropDataFastCookies();
    }
    setVisible(false);
    setSettings(false);
  };

  if (!visible) return null;

  return (
    <div
      role="dialog"
      aria-label={de ? "Datenschutzeinstellungen" : "Privacy settings"}
      className="fixed bottom-4 right-4 left-4 z-50 max-w-sm rounded-2xl border border-slate-200 bg-white p-5 shadow-2xl sm:left-auto"
    >
      <p className="text-sm font-medium text-slate-900">
        {de ? "Datenschutzeinstellungen" : "Privacy settings"}
      </p>
      <p className="mt-2 text-[13px] leading-relaxed text-slate-600">
        {de
          ? "Wir verwenden notwendige Cookies für die Grundfunktionen der Website. Mit Ihrer Einwilligung messen wir die Nutzung mit Analyse-Cookies und dürfen Ihre Nutzungsdaten mit Ihrer E-Mail-Adresse verknüpfen, z. B. bei der Newsletter-Anmeldung."
          : "We use necessary cookies for the basic functions of this website. With your consent, we measure usage with analytics cookies and may link your usage data with your email address, e.g. when you sign up for the newsletter."}
      </p>

      {settings && (
        <div className="mt-4 space-y-2">
          <label className="flex items-start gap-2.5 text-[13px] text-slate-600">
            <input type="checkbox" checked disabled className="mt-0.5 accent-slate-900" />
            <span>
              <span className="font-medium text-slate-900">
                {de ? "Notwendig" : "Necessary"}
              </span>
              {" — "}
              {de
                ? "Grundfunktionen wie Sprachwahl und das Speichern dieser Einstellung. Immer aktiv."
                : "Basic functions such as language choice and saving this setting. Always active."}
            </span>
          </label>
          <label className="flex items-start gap-2.5 text-[13px] text-slate-600">
            <input
              type="checkbox"
              checked={analytics}
              onChange={(e) => setAnalytics(e.target.checked)}
              className="mt-0.5 accent-slate-900"
            />
            <span>
              <span className="font-medium text-slate-900">
                {de ? "Analyse" : "Analytics"}
              </span>
              {" — "}
              {de
                ? "Nutzungsanalyse mit DataFast (und Google Analytics, falls aktiv) sowie die Verknüpfung Ihrer Nutzungsdaten mit Ihrer E-Mail-Adresse (z. B. bei Newsletter-Anmeldung)."
                : "Usage analysis with DataFast (and Google Analytics, if enabled), and linking your usage data with your email address (e.g. on newsletter sign-up)."}
            </span>
          </label>
        </div>
      )}

      <div className="mt-4 flex flex-col gap-2">
        <button
          type="button"
          onClick={() => decide(true)}
          className="w-full rounded-full bg-slate-900 px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-slate-700"
        >
          {de ? "Alle akzeptieren" : "Accept all"}
        </button>
        {settings ? (
          <button
            type="button"
            onClick={() => decide(analytics)}
            className="w-full rounded-full border border-slate-200 bg-white px-4 py-2 text-sm font-medium text-slate-600 transition-colors hover:border-slate-400 hover:text-slate-900"
          >
            {de ? "Auswahl speichern" : "Save selection"}
          </button>
        ) : (
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => decide(false)}
              className="flex-1 rounded-full border border-slate-200 bg-white px-4 py-2 text-sm font-medium text-slate-600 transition-colors hover:border-slate-400 hover:text-slate-900"
            >
              {de ? "Nur notwendige" : "Necessary only"}
            </button>
            <button
              type="button"
              onClick={() => setSettings(true)}
              className="flex-1 rounded-full border border-slate-200 bg-white px-4 py-2 text-sm font-medium text-slate-600 transition-colors hover:border-slate-400 hover:text-slate-900"
            >
              {de ? "Einstellungen" : "Settings"}
            </button>
          </div>
        )}
      </div>

      <p className="mt-3 flex gap-3 text-xs text-slate-400">
        <Link href="/datenschutz" className="hover:text-slate-900">
          {de ? "Datenschutzerklärung" : "Privacy policy"}
        </Link>
        <Link href="/impressum" className="hover:text-slate-900">
          {de ? "Impressum" : "Legal notice"}
        </Link>
      </p>
    </div>
  );
}
