"use client";

import { useEffect, useState } from "react";
import { PROVIDERS } from "@/lib/base";
import { SUBTYPES } from "@/lib/subtypes";
import { DEFAULT_JURIS, JURIS } from "@/lib/juris";
import { Globe } from "lucide-react";
import { PROVIDER_SHORT, tx } from "@/lib/core";
import { framePathLite, useFrameworkIndex } from "@/lib/fwIndex";
import { FrameworkPicker } from "@/components/frameworkPicker";
import { useStore } from "@/lib/store";
import { grantAnalyticsConsent } from "@/components/cookie-consent";
import { identify, track } from "@/lib/track";

type Status =
  | "idle" | "sending" | "sent" | "confirmed" | "unsubscribed"
  | "freq_daily" | "freq_weekly" | "error";

type ErrorCode =
  | "invalid_email"
  | "no_provider"
  | "send_failed"
  | "network"
  | "link_invalid"
  | "unknown";

const ERROR_TEXT: Record<ErrorCode, { de: string; en: string }> = {
  invalid_email: {
    de: "Diese E-Mail-Adresse scheint ungültig zu sein. Bitte prüfen Sie die Eingabe.",
    en: "This email address seems to be invalid. Please check your input.",
  },
  no_provider: {
    de: "Bitte wählen Sie eine Institutsart oder mindestens ein Rahmenwerk aus.",
    en: "Please select an institution type or at least one framework.",
  },
  send_failed: {
    de: "Die Bestätigungs-E-Mail konnte nicht versendet werden. Bitte versuchen Sie es in ein paar Minuten erneut.",
    en: "The confirmation email could not be sent. Please try again in a few minutes.",
  },
  network: {
    de: "Der Server ist gerade nicht erreichbar. Bitte prüfen Sie Ihre Internetverbindung und versuchen Sie es erneut.",
    en: "The server is currently unreachable. Please check your internet connection and try again.",
  },
  link_invalid: {
    de: "Dieser Bestätigungslink ist ungültig oder abgelaufen. Bitte melden Sie sich erneut an.",
    en: "This confirmation link is invalid or has expired. Please sign up again.",
  },
  unknown: {
    de: "Das hat leider nicht geklappt. Bitte versuchen Sie es erneut.",
    en: "That didn't work. Please try again.",
  },
};

export function SubscribeBox({ provider = "" }: { provider?: string }) {
  const { lang } = useStore();
  const [email, setEmail] = useState("");
  const [selected, setSelected] = useState<string[]>(
    PROVIDERS.some((p) => p.id === provider) ? [provider] : [],
  );
  // Institutsarten unter „Weitere Institute“ (optional, nur mit OTH).
  const [arts, setArts] = useState<string[]>([]);
  // Optionale Rahmenwerk-Auswahl: gesetzt = nur Updates zu diesen Rahmenwerken.
  const [frameworks, setFrameworks] = useState<string[]>([]);
  const [juris, setJuris] = useState<string[]>(DEFAULT_JURIS);
  const [jurisHint, setJurisHint] = useState(false);
  const [freq, setFreq] = useState<"weekly" | "daily">("weekly");
  const [status, setStatus] = useState<Status>("idle");
  const [errorCode, setErrorCode] = useState<ErrorCode>("unknown");
  const [hint, setHint] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  // Rahmenwerkliste erst laden, wenn der Dialog offen ist oder Rahmenwerke gewählt sind.
  const FRAMEWORKS = useFrameworkIndex(modalOpen || frameworks.length > 0) ?? [];

  useEffect(() => {
    const abo = new URLSearchParams(window.location.search).get("abo");
    if (abo === "ok") setStatus("confirmed");
    if (abo === "off") setStatus("unsubscribed");
    if (abo === "daily") setStatus("freq_daily");
    if (abo === "weekly") setStatus("freq_weekly");
    if (abo === "invalid") {
      setErrorCode("link_invalid");
      setStatus("error");
    }
  }, []);

  useEffect(() => {
    if (!modalOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setModalOpen(false);
    };
    document.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = "";
    };
  }, [modalOpen]);

  const toggle = (id: string) => {
    setHint(false);
    setSelected((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id],
    );
  };

  const send = async (providers: string[]) => {
    setStatus("sending");
    try {
      const res = await fetch("/api/subscribe", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, providers, frameworks, frequency: freq, arts: providers.includes("OTH") ? arts : [], juris }),
      });
      if (res.ok) {
        // Der Abonnieren-Klick gilt (per Hinweis unterm Formular) als Analyse-
        // Einwilligung — erst erteilen, dann identify (Guard liest den Consent).
        grantAnalyticsConsent();
        identify(email.trim().toLowerCase(), { source: "newsletter" });
        track("newsletter_submitted", {
          provider: providers.join(","),
          frequency: freq,
          frameworks: frameworks.join(","),
        });
        setStatus("sent");
        setModalOpen(false);
        return;
      }
      const data = (await res.json().catch(() => null)) as { error?: string } | null;
      const code = data?.error;
      setErrorCode(
        code === "invalid_email" || code === "no_provider" || code === "send_failed"
          ? code
          : "unknown",
      );
      setStatus("error");
    } catch {
      setErrorCode("network");
      setStatus("error");
    }
  };

  // Immer erst das Dialog-Fenster: dort werden Anbietertyp (falls noch offen)
  // und der Benachrichtigungs-Rhythmus gewählt, dann erst wird abgeschickt.
  const submitEmail = (e: React.FormEvent) => {
    e.preventDefault();
    setHint(false);
    setModalOpen(true);
  };

  const confirmModal = () => {
    if (selected.length === 0 && frameworks.length === 0) {
      setHint(true);
      return;
    }
    if (juris.length === 0 && frameworks.length === 0) {
      setJurisHint(true);
      return;
    }
    void send(selected);
  };

  const body = (
    <>
      {status === "confirmed" ? (
        <p className="mt-4 text-sm font-medium text-slate-900">
          {lang === "de"
            ? "✓ E-Mail bestätigt — Sie erhalten ab jetzt Benachrichtigungen."
            : "✓ Email confirmed — you'll receive notifications from now on."}
        </p>
      ) : status === "unsubscribed" ? (
        <p className="mt-4 text-sm font-medium text-slate-900">
          {lang === "de"
            ? "Sie sind abgemeldet und erhalten keine weiteren E-Mails."
            : "You are unsubscribed and won't receive further emails."}
        </p>
      ) : status === "freq_daily" || status === "freq_weekly" ? (
        <p className="mt-4 text-sm font-medium text-slate-900">
          {lang === "de"
            ? status === "freq_daily"
              ? "✓ Gespeichert — Sie erhalten Updates einmal pro Tag, nur bei neuen Meldungen."
              : "✓ Gespeichert — Sie erhalten Updates montags gesammelt, nur bei neuen Meldungen."
            : status === "freq_daily"
              ? "✓ Saved — you'll receive updates once a day, only when there is news."
              : "✓ Saved — you'll receive a combined digest every Thursday, only when there is news."}
        </p>
      ) : status === "sent" ? (
        <div className="mx-auto mt-4 w-full max-w-md rounded-2xl border border-slate-200 bg-white p-5 text-center">
          <span
            aria-hidden="true"
            className="mx-auto flex size-9 items-center justify-center rounded-full bg-slate-900 text-sm text-white"
          >
            ✓
          </span>
          <p className="mt-3 text-sm font-medium text-slate-900">
            {lang === "de"
              ? "Bitte bestätigen Sie Ihre E-Mail-Adresse."
              : "Please confirm your email address."}
          </p>
          <p className="mt-1 text-xs text-slate-500">
            {lang === "de" ? (
              <>
                Wir haben einen Bestätigungslink an{" "}
                <span className="break-all font-medium text-slate-900">{email.trim()}</span>{" "}
                geschickt. Erst nach dem Klick sind Sie angemeldet.
              </>
            ) : (
              <>
                We sent a confirmation link to{" "}
                <span className="break-all font-medium text-slate-900">{email.trim()}</span>.
                You are only subscribed once you click it.
              </>
            )}
          </p>
          {frameworks.length > 0 && (
            <p className="mt-3 text-xs text-slate-500">
              {lang === "de" ? "Nur Updates zu: " : "Only updates on: "}
              <span className="font-medium text-slate-900">
                {frameworks
                  .map((id) => FRAMEWORKS.find((f) => f.id === id))
                  .filter((f) => !!f)
                  .map((f) => framePathLite(lang, f!, FRAMEWORKS))
                  .join(", ")}
              </span>
            </p>
          )}
        </div>
      ) : (
        <form onSubmit={submitEmail} className="mt-4 w-full">
          <div className="mx-auto flex w-full max-w-md gap-2">
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              aria-label={lang === "de" ? "E-Mail-Adresse" : "Email address"}
              autoComplete="email"
              placeholder={lang === "de" ? "name@unternehmen.de" : "name@company.com"}
              className="min-w-0 flex-1 rounded-full border border-slate-200 bg-white px-4 py-2 text-sm outline-none focus:border-slate-900"
            />
            <button
              type="submit"
              data-fast-goal="newsletter_click"
              data-fast-goal-placement="form"
              disabled={status === "sending"}
              className="shrink-0 rounded-full bg-slate-900 px-5 py-2 text-sm font-medium text-white transition-colors hover:bg-slate-700 disabled:opacity-50"
            >
              {status === "sending"
                ? lang === "de" ? "Sendet…" : "Sending…"
                : lang === "de" ? "Abonnieren" : "Subscribe"}
            </button>
          </div>
          {/* Consent-Hinweis steht im Anmelde-Dialog unter dem Button, nicht hier. */}
        </form>
      )}

      {status === "error" && !modalOpen && (
        <p className="mt-3 text-sm text-red-600">
          {ERROR_TEXT[errorCode][lang === "de" ? "de" : "en"]}
        </p>
      )}

      {modalOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-sm"
          onClick={() => setModalOpen(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label={
              lang === "de" ? "Newsletter einrichten" : "Set up newsletter"
            }
            className="relative max-h-[90dvh] w-full max-w-lg overflow-y-auto rounded-3xl bg-white p-5 text-left shadow-2xl sm:p-8"
            onClick={(e) => e.stopPropagation()}
          >
            <button
              type="button"
              onClick={() => setModalOpen(false)}
              aria-label={lang === "de" ? "Schließen" : "Close"}
              className="absolute right-4 top-4 flex size-8 items-center justify-center rounded-full text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-900"
            >
              ✕
            </button>

            <p className="text-base font-semibold text-slate-900">
              regulatory<em className="font-light">radar</em>
            </p>
            <h2 className="font-heading mt-4 text-xl font-medium tracking-tight text-slate-900 sm:text-2xl">
              {lang === "de" ? "Fast geschafft" : "Almost there"}
            </h2>
            <p className="mt-1 text-sm text-slate-500">
              {lang === "de" ? (
                <>
                  Updates gehen an <span className="break-all font-medium text-slate-900">{email.trim()}</span> — noch ein paar kurze Fragen.
                </>
              ) : (
                <>
                  Updates will go to <span className="break-all font-medium text-slate-900">{email.trim()}</span> — a few quick questions.
                </>
              )}
            </p>

            <p className="mt-6 text-sm font-medium text-slate-900">
              {lang === "de" ? "Für welche Art von Institut?" : "Which type of institution?"}
            </p>
            <div
              className="mt-2.5 flex flex-wrap gap-1.5"
              role="group"
              aria-label={lang === "de" ? "Anbietertyp wählen" : "Choose provider type"}
            >
              {PROVIDERS.map((p) => {
                const active = selected.includes(p.id);
                return (
                  <button
                    key={p.id}
                    type="button"
                    aria-pressed={active}
                    onClick={() => toggle(p.id)}
                    className={`rounded-full border px-3 py-1.5 text-xs font-medium transition-colors ${
                      active
                        ? "border-slate-900 bg-slate-900 text-white"
                        : "border-slate-200 bg-white text-slate-600 hover:border-slate-400 hover:text-slate-900"
                    }`}
                  >
                    {tx(lang, PROVIDER_SHORT[p.id] ?? p.n)}
                  </button>
                );
              })}
            </div>
            {selected.includes("OTH") && (
              <div className="mt-3 rounded-2xl border border-slate-200 p-3">
                <p className="text-xs font-medium text-slate-700">
                  {lang === "de" ? "Welche weiteren Institute?" : "Which other institutions?"}{" "}
                  <span className="font-normal text-slate-400">
                    {lang === "de" ? "(optional, sonst alle)" : "(optional, otherwise all)"}
                  </span>
                </p>
                <div className="mt-2 flex flex-wrap gap-1.5" role="group" aria-label={lang === "de" ? "Institutsart wählen" : "Choose type"}>
                  {SUBTYPES.map((s) => {
                    const on = arts.includes(s.id);
                    return (
                      <button
                        key={s.id}
                        type="button"
                        aria-pressed={on}
                        onClick={() => setArts((prev) => (on ? prev.filter((x) => x !== s.id) : [...prev, s.id]))}
                        className={`rounded-full border px-2.5 py-1 text-xs font-medium transition-colors ${
                          on
                            ? "border-slate-900 bg-slate-900 text-white"
                            : "border-slate-200 bg-white text-slate-600 hover:border-slate-400 hover:text-slate-900"
                        }`}
                      >
                        {tx(lang, s.n)}
                      </button>
                    );
                  })}
                </div>
              </div>
            )}
            {hint && (
              <p className="mt-2 text-xs text-red-600">
                {lang === "de"
                  ? "Bitte wählen Sie eine Institutsart oder unten mindestens ein Rahmenwerk."
                  : "Please select an institution type or at least one framework below."}
              </p>
            )}

            <p className="mt-6 text-sm font-medium text-slate-900">
              {lang === "de" ? "Welche Rechtsräume?" : "Which jurisdictions?"}
            </p>
            <div className="mt-2.5 flex flex-wrap gap-1.5" role="group" aria-label={lang === "de" ? "Rechtsräume wählen" : "Choose jurisdictions"}>
              {JURIS.map((j) => {
                const on = juris.includes(j.id);
                return (
                  <button
                    key={j.id}
                    type="button"
                    aria-pressed={on}
                    onClick={() => {
                      setJurisHint(false);
                      setJuris((prev) => (on ? prev.filter((x) => x !== j.id) : [...prev, j.id]));
                    }}
                    className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium transition-colors ${
                      on
                        ? "border-slate-900 bg-slate-900 text-white"
                        : "border-slate-200 bg-white text-slate-600 hover:border-slate-400 hover:text-slate-900"
                    }`}
                  >
                    {j.flag ? (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img src={j.flag} alt="" className="h-3 w-auto rounded-[2px] ring-1 ring-black/10" />
                    ) : (
                      <Globe aria-hidden className="size-3" strokeWidth={1.5} />
                    )}
                    {tx(lang, j.n)}
                  </button>
                );
              })}
            </div>
            {jurisHint && (
              <p className="mt-2 text-xs text-red-600">
                {lang === "de" ? "Bitte wählen Sie mindestens einen Rechtsraum." : "Please select at least one jurisdiction."}
              </p>
            )}
            {frameworks.length > 0 && (
              <p className="mt-2 text-xs text-slate-500">
                {lang === "de" ? "Ihre Rahmenwerk-Auswahl unten hat Vorrang." : "Your framework selection below takes precedence."}
              </p>
            )}

            <p className="mt-6 text-sm font-medium text-slate-900">
              {lang === "de" ? "Nur bestimmte Rahmenwerke?" : "Only specific frameworks?"}{" "}
              <span className="font-normal text-slate-400">
                (optional)
              </span>
            </p>
            <div className="mt-2.5">
              <FrameworkPicker
                value={frameworks}
                onChange={(ids) => { setHint(false); setFrameworks(ids); }}
                providers={selected}
              />
            </div>
            {frameworks.length > 0 && (
              <p className="mt-2 text-xs text-slate-500">
                {lang === "de"
                  ? "Sie erhalten nur Updates zu diesen Rahmenwerken (inklusive zugehöriger Leitlinien und RTS)."
                  : "You will only receive updates on these frameworks (including related guidelines and RTS)."}
              </p>
            )}

            <p className="mt-6 text-sm font-medium text-slate-900">
              {lang === "de" ? "Wie oft?" : "How often?"}
            </p>
            <div className="mt-2.5 flex flex-wrap gap-1.5" role="group" aria-label={lang === "de" ? "Rhythmus wählen" : "Choose frequency"}>
              {(["weekly", "daily"] as const).map((f) => (
                <button
                  key={f}
                  type="button"
                  aria-pressed={freq === f}
                  onClick={() => setFreq(f)}
                  className={`rounded-full border px-3.5 py-1.5 text-sm transition-colors ${
                    freq === f
                      ? "border-slate-900 bg-slate-900 text-white"
                      : "border-slate-200 bg-white text-slate-700 hover:border-slate-900"
                  }`}
                >
                  {f === "weekly"
                    ? lang === "de" ? "Wöchentlich, montags" : "Weekly, on Mondays"
                    : lang === "de" ? "Täglich, werktags" : "Daily, on weekdays"}
                </button>
              ))}
            </div>
            <p className="mt-2 text-xs text-slate-500">
              {lang === "de"
                ? "Nur wenn es neue Updates gibt. Den Rhythmus können Sie in jeder Mail ändern."
                : "Only when there are new updates. You can change the frequency in any email."}
            </p>

            {status === "error" && (
              <p className="mt-4 text-xs text-red-600">
                {ERROR_TEXT[errorCode][lang === "de" ? "de" : "en"]}
              </p>
            )}

            <button
              type="button"
              onClick={confirmModal}
              disabled={status === "sending"}
              className="mt-7 w-full rounded-full bg-slate-900 px-6 py-3 text-sm font-semibold text-white transition-colors hover:bg-slate-700 disabled:opacity-50"
            >
              {status === "sending"
                ? lang === "de" ? "Sendet…" : "Sending…"
                : lang === "de" ? "Kostenlos abonnieren →" : "Subscribe for free →"}
            </button>
            <p className="mt-3 text-center text-xs leading-relaxed text-slate-400">
              {lang === "de" ? (
                <>
                  Anmeldung wird per E-Mail bestätigt, Abmeldung jederzeit möglich.
                  Mit dem Abonnieren stimmen Sie Analyse-Cookies zu (
                  <a
                    href="/datenschutz"
                    className="underline underline-offset-2 hover:text-slate-900"
                  >
                    Datenschutzerklärung
                  </a>
                  ).
                </>
              ) : (
                <>
                  Subscription confirmed by email, unsubscribe anytime. By
                  subscribing you agree to analytics cookies (
                  <a
                    href="/datenschutz"
                    className="underline underline-offset-2 hover:text-slate-900"
                  >
                    privacy policy
                  </a>
                  ).
                </>
              )}
            </p>
          </div>
        </div>
      )}
    </>
  );

  return (
    <div id="newsletter" className="mx-auto mt-7 scroll-mt-24 text-center">
      {body}
    </div>
  );
}
