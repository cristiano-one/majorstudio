"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from "react";

import {
  ClinicErrorCard,
  ClinicLoadingCard,
  ClinicNotFoundCard,
} from "@/components/clinic/clinic-status-card";
import { useClinicIdentity } from "@/components/clinic/use-clinic-identity";
import { useI18n } from "@/components/i18n-provider";
import {
  ApiError,
  createPublicChatSession,
  getPublicChatMessages,
  getPublicInfo,
  sendPublicChatMessage,
  type PublicChatMessage,
  type PublicChatStatus,
  type PublicTenantInfo,
} from "@/lib/api";
import { formatTime } from "@/lib/agenda";
import { parseChatMessage } from "@/lib/chat-links";
import {
  chatSessionStorageKey,
  clinicBookingPath,
  clinicHomePath,
  normalizeClinicSlug,
} from "@/lib/public";

const POLL_INTERVAL_MS = 4000;
const MAX_MESSAGE_LENGTH = 2000;

function readStoredSession(slug: string): string | null {
  try {
    return window.sessionStorage.getItem(chatSessionStorageKey(slug));
  } catch {
    return null;
  }
}

function writeStoredSession(slug: string, token: string): void {
  try {
    window.sessionStorage.setItem(chatSessionStorageKey(slug), token);
  } catch {
    // Sem sessionStorage: a sessão vive apenas em memória nesta aba.
  }
}

function clearStoredSession(slug: string): void {
  try {
    window.sessionStorage.removeItem(chatSessionStorageKey(slug));
  } catch {
    // Nada a limpar.
  }
}

export default function ClinicPublicChatPage() {
  const params = useParams<{ slug: string }>();
  const rawSlug = Array.isArray(params.slug) ? params.slug[0] : params.slug;
  const slug = useMemo(() => normalizeClinicSlug(rawSlug), [rawSlug]);
  const { t } = useI18n();
  const tRef = useRef(t);

  const [info, setInfo] = useState<PublicTenantInfo | null>(null);
  const [infoLoading, setInfoLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
  const [infoError, setInfoError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const [sessionToken, setSessionToken] = useState<string | null>(null);
  const [messages, setMessages] = useState<PublicChatMessage[]>([]);
  const [status, setStatus] = useState<PublicChatStatus>("OPEN");
  const [chatLoading, setChatLoading] = useState(true);
  const [chatError, setChatError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);

  const sessionRef = useRef<string | null>(null);
  const recoveryRef = useRef(false);
  const inFlightRef = useRef(false);
  const sendingRef = useRef(false);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);

  const themeStyle = useClinicIdentity(info);

  useEffect(() => {
    tRef.current = t;
  }, [t]);

  useEffect(() => {
    sessionRef.current = sessionToken;
  }, [sessionToken]);

  useEffect(() => {
    sendingRef.current = sending;
  }, [sending]);

  useEffect(() => {
    if (!rawSlug || !slug) {
      setNotFound(true);
      setInfoLoading(false);
      return;
    }
    let active = true;
    setInfoLoading(true);
    setInfoError(null);
    setNotFound(false);
    getPublicInfo(slug)
      .then((data) => {
        if (active) setInfo(data);
      })
      .catch((err) => {
        if (!active) return;
        if (err instanceof ApiError && err.status === 404) {
          setNotFound(true);
        } else {
          setInfoError(tRef.current("clinic.loadErrorFallback"));
        }
      })
      .finally(() => {
        if (active) setInfoLoading(false);
      });
    return () => {
      active = false;
    };
  }, [rawSlug, reloadKey, slug]);

  useEffect(() => {
    if (!slug || !info || info.chat_enabled === false) return;
    let active = true;
    setChatLoading(true);
    setChatError(null);
    setNotice(null);

    async function bootstrap() {
      const stored = readStoredSession(slug!);
      if (stored) {
        try {
          const data = await getPublicChatMessages(slug!, stored);
          if (!active) return;
          sessionRef.current = stored;
          setSessionToken(stored);
          setMessages(data.messages);
          setStatus(data.status);
          recoveryRef.current = false;
          setChatLoading(false);
          return;
        } catch (err) {
          if (!active) return;
          if (!(err instanceof ApiError) || err.status !== 401) {
            setChatError(tRef.current("clinic.chatSessionError"));
            setChatLoading(false);
            return;
          }
          clearStoredSession(slug!);
          sessionRef.current = null;
        }
      }

      try {
        const session = await createPublicChatSession(slug!);
        if (!active) return;
        writeStoredSession(slug!, session.session_token);
        sessionRef.current = session.session_token;
        setSessionToken(session.session_token);
        const data = await getPublicChatMessages(
          slug!,
          session.session_token,
        );
        if (!active) return;
        setMessages(data.messages);
        setStatus(data.status);
        recoveryRef.current = false;
        setChatLoading(false);
      } catch {
        if (!active) return;
        setChatError(tRef.current("clinic.chatSessionError"));
        setChatLoading(false);
      }
    }

    void bootstrap();
    return () => {
      active = false;
    };
  }, [info, slug]);

  useEffect(() => {
    if (
      !slug ||
      !sessionToken ||
      status === "CLOSED" ||
      !info ||
      info.chat_enabled === false
    ) {
      return;
    }
    let cancelled = false;

    async function tick() {
      if (cancelled) return;
      if (document.visibilityState !== "visible") return;
      if (inFlightRef.current || sendingRef.current) return;
      const token = sessionRef.current;
      if (!token) return;
      inFlightRef.current = true;
      try {
        const data = await getPublicChatMessages(slug!, token);
        if (cancelled) return;
        setMessages(data.messages);
        setStatus(data.status);
        setChatError(null);
        recoveryRef.current = false;
      } catch (err) {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 401) {
          clearStoredSession(slug!);
          if (recoveryRef.current) {
            setChatError(tRef.current("clinic.chatSessionError"));
            setSessionToken(null);
            return;
          }
          recoveryRef.current = true;
          try {
            const session = await createPublicChatSession(slug!);
            if (cancelled) return;
            writeStoredSession(slug!, session.session_token);
            sessionRef.current = session.session_token;
            const data = await getPublicChatMessages(
              slug!,
              session.session_token,
            );
            if (cancelled) return;
            setSessionToken(session.session_token);
            setMessages(data.messages);
            setStatus(data.status);
            setNotice(tRef.current("clinic.chatSessionRenewed"));
            setChatError(null);
            recoveryRef.current = false;
          } catch {
            if (!cancelled) {
              setChatError(tRef.current("clinic.chatSessionError"));
              setSessionToken(null);
            }
          }
        } else if (err instanceof ApiError && err.status === 409) {
          setStatus("CLOSED");
        }
        // Erros transitórios de polling são ignorados até a próxima rodada.
      } finally {
        inFlightRef.current = false;
      }
    }

    const interval = window.setInterval(() => {
      void tick();
    }, POLL_INTERVAL_MS);
    const handleVisibility = () => {
      if (document.visibilityState === "visible") void tick();
    };
    document.addEventListener("visibilitychange", handleVisibility);

    return () => {
      cancelled = true;
      window.clearInterval(interval);
      document.removeEventListener("visibilitychange", handleVisibility);
    };
  }, [info, sessionToken, slug, status]);

  useEffect(() => {
    const end = messagesEndRef.current;
    if (end && typeof end.scrollIntoView === "function") {
      end.scrollIntoView({ block: "end" });
    }
  }, [messages.length, status]);

  async function handleSend(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = input.trim();
    if (
      !text ||
      sending ||
      !slug ||
      !sessionToken ||
      status === "CLOSED"
    ) {
      return;
    }
    if (text.length > MAX_MESSAGE_LENGTH) {
      setChatError(t("clinic.chatMessageTooLong"));
      return;
    }
    setSending(true);
    sendingRef.current = true;
    setChatError(null);
    setNotice(null);
    try {
      const data = await sendPublicChatMessage(slug, sessionToken, text);
      setMessages(data.messages);
      setStatus(data.status);
      setInput("");
      recoveryRef.current = false;
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 401) {
          clearStoredSession(slug);
          if (recoveryRef.current) {
            setChatError(t("clinic.chatSessionError"));
          } else {
            recoveryRef.current = true;
            try {
              const session = await createPublicChatSession(slug);
              writeStoredSession(slug, session.session_token);
              sessionRef.current = session.session_token;
              const data = await getPublicChatMessages(
                slug,
                session.session_token,
              );
              setSessionToken(session.session_token);
              setMessages(data.messages);
              setStatus(data.status);
              setNotice(t("clinic.chatSessionRenewed"));
              recoveryRef.current = false;
            } catch {
              setChatError(t("clinic.chatSessionError"));
            }
          }
        } else if (err.status === 409) {
          setStatus("CLOSED");
        } else if (err.status === 429) {
          setChatError(t("clinic.chatRateLimited"));
        } else if (err.status === 404) {
          setNotFound(true);
        } else {
          setChatError(t("clinic.chatSendError"));
        }
      } else {
        setChatError(t("clinic.chatSendError"));
      }
    } finally {
      setSending(false);
      sendingRef.current = false;
    }
  }

  function handleComposerKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      event.currentTarget.form?.requestSubmit();
    }
  }

  function statusLabel(value: PublicChatStatus): string {
    if (value === "HUMAN") return t("clinic.chatStatusHuman");
    if (value === "CLOSED") return t("clinic.chatStatusClosed");
    return t("clinic.chatStatusOpen");
  }

  if (infoLoading) {
    return <ClinicLoadingCard message={t("clinic.loading")} />;
  }

  if (notFound) {
    return <ClinicNotFoundCard />;
  }

  if (!info || !slug) {
    return (
      <ClinicErrorCard
        message={infoError ?? t("clinic.loadErrorFallback")}
        onRetry={() => setReloadKey((value) => value + 1)}
      />
    );
  }

  if (info.chat_enabled === false) {
    return (
      <main className="public-shell clinic-home-shell" style={themeStyle}>
        <div className="public-card public-card-narrow clinic-status-card">
          <div className="brand">
            <div className="brand-mark">S</div>
            <div>
              <div className="brand-name">{info.tenant_name}</div>
              <div className="brand-tag">{t("clinic.chatTitle")}</div>
            </div>
          </div>
          <h1>{t("clinic.chatTitle")}</h1>
          <p className="subtitle">{t("clinic.chatDisabled")}</p>
          <Link className="button" href={clinicBookingPath(slug)}>
            {t("clinic.bookOptionTitle")}
          </Link>
          <Link
            className="button button-ghost"
            href={clinicHomePath(slug)}
          >
            {t("clinic.backToClinic")}
          </Link>
        </div>
      </main>
    );
  }

  return (
    <main className="public-shell chat-shell" style={themeStyle}>
      <div className="public-card chat-card">
        <div className="chat-head">
          <div className="brand">
            <div className="brand-mark">S</div>
            <div>
              <div className="brand-name">{info.tenant_name}</div>
              <div className="brand-tag">{t("clinic.brandTag")}</div>
            </div>
          </div>
          <div className="chat-head-actions">
            <Link
              className="button button-ghost button-small"
              href={clinicBookingPath(slug)}
            >
              {t("clinic.bookOptionTitle")}
            </Link>
            <Link
              className="button button-ghost button-small"
              href={clinicHomePath(slug)}
            >
              {t("clinic.backToClinic")}
            </Link>
          </div>
        </div>

        <div className="chat-title-row">
          <div>
            <h1>{t("clinic.chatTitle")}</h1>
            <p className="subtitle">{t("clinic.chatSubtitle")}</p>
          </div>
          <span className={`chat-status chat-status-${status.toLowerCase()}`}>
            {statusLabel(status)}
          </span>
        </div>

        {notice ? <p className="public-notice">{notice}</p> : null}
        {chatError ? (
          <p className="error" role="alert">
            {chatError}
          </p>
        ) : null}

        {chatLoading ? (
          <p className="public-empty">{t("clinic.chatLoading")}</p>
        ) : (
          <div className="chat-messages" aria-live="polite">
            {messages.length === 0 ? (
              <p className="chat-empty">{t("clinic.chatEmpty")}</p>
            ) : null}
            {messages.map((message) => {
              const inbound = message.direction === "INBOUND";
              const parsed = inbound
                ? { text: message.content, actions: [] }
                : parseChatMessage(
                    message.content,
                    typeof window !== "undefined"
                      ? window.location.origin
                      : undefined,
                  );
              const showText = parsed.text.trim().length > 0;
              return (
                <div
                  key={message.id}
                  className={`chat-bubble ${
                    inbound ? "chat-bubble-inbound" : "chat-bubble-outbound"
                  }`}
                >
                  {showText ? (
                    <p className="chat-bubble-text">{parsed.text}</p>
                  ) : null}
                  {parsed.actions.length > 0 ? (
                    <div className="chat-bubble-actions">
                      {parsed.actions.map((action) => (
                        <a
                          key={`${message.id}-${action.href}`}
                          className="button button-small chat-action-button"
                          href={action.href}
                          target={action.external ? "_blank" : undefined}
                          rel={
                            action.external ? "noopener noreferrer" : undefined
                          }
                        >
                          {action.kind === "booking"
                            ? t("clinic.chatOpenBooking")
                            : t("clinic.chatOpenLink")}
                        </a>
                      ))}
                    </div>
                  ) : null}
                  <span className="chat-bubble-time">
                    {formatTime(message.created_at)}
                  </span>
                </div>
              );
            })}
            <div ref={messagesEndRef} />
          </div>
        )}

        {status !== "CLOSED" && sessionToken ? (
          <>
            <form className="chat-composer" onSubmit={handleSend}>
              <textarea
                aria-label={t("clinic.chatInputLabel")}
                value={input}
                onChange={(event) => setInput(event.target.value)}
                onKeyDown={handleComposerKeyDown}
                placeholder={t("clinic.chatInputPlaceholder")}
                maxLength={MAX_MESSAGE_LENGTH}
                rows={1}
                disabled={sending}
              />
              <button
                className="button"
                type="submit"
                disabled={sending || !input.trim()}
              >
                {sending ? t("clinic.chatSending") : t("clinic.chatSend")}
              </button>
            </form>
            <p className="chat-privacy-note">{t("clinic.chatPrivacyNote")}</p>
          </>
        ) : status === "CLOSED" ? (
          <p className="public-empty chat-closed-note">
            {t("clinic.chatClosedNote")}
          </p>
        ) : !chatLoading ? (
          <button
            className="button"
            type="button"
            onClick={() => setReloadKey((value) => value + 1)}
          >
            {t("clinic.retry")}
          </button>
        ) : null}
      </div>
    </main>
  );
}
