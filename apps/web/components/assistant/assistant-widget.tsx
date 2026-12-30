"use client";

import Link from "next/link";
import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent as ReactKeyboardEvent,
} from "react";

import { useI18n } from "@/components/i18n-provider";
import {
  ApiError,
  confirmAiDraft,
  sendAiCommand,
  type AiCommandConfirmation,
  type AiDraft,
  type Me,
} from "@/lib/api";
import {
  assistantAgentSettingsHint,
  assistantIsManager,
  assistantQuickPrompts,
  isAssistantStaleConversationError,
  loadAssistantConversationId,
  saveAssistantConversationId,
} from "@/lib/assistant";
import { getActiveLocale } from "@/lib/i18n";

const PANEL_ID = "major-assistant-panel";
const TITLE_ID = "major-assistant-title";
const INPUT_ID = "major-assistant-input";
const INPUT_HINT_ID = "major-assistant-input-hint";

type AssistantChatMessage = {
  id: string;
  role: "user" | "assistant";
  text: string;
  drafts?: AiDraft[];
  confirmation?: AiCommandConfirmation;
};

type WidgetError = {
  message: string;
  showAgentSettings: boolean;
};

function formatConfirmationDate(value: string | null | undefined): string | null {
  if (!value) return null;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return null;
  try {
    return new Intl.DateTimeFormat(getActiveLocale(), {
      dateStyle: "short",
      timeStyle: "short",
    }).format(date);
  } catch {
    return null;
  }
}

function Paragraphs({ text }: { text: string }) {
  return (
    <>
      {text.split(/\n{2,}/).map((paragraph, index) => (
        <p key={index}>{paragraph}</p>
      ))}
    </>
  );
}

function SparkleChatIcon({ size = 24 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M20.5 11.5a7.5 7.5 0 0 1-10.9 6.7L4 20l1.8-5.6A7.5 7.5 0 1 1 20.5 11.5Z" />
      <path
        d="M12 8.2l.9 2.1 2.1.9-2.1.9-.9 2.1-.9-2.1-2.1-.9 2.1-.9.9-2.1Z"
        fill="currentColor"
        stroke="none"
      />
    </svg>
  );
}

function SendIcon() {
  return (
    <svg
      width="18"
      height="18"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M22 2 11 13" />
      <path d="M22 2 15 22l-4-9-9-4 20-7Z" />
    </svg>
  );
}

function ConfirmationCard({
  confirmation,
}: {
  confirmation: AiCommandConfirmation;
}) {
  const cancelled = confirmation.status === "CANCELLED";
  const dateLabel = formatConfirmationDate(confirmation.starts_at);
  const serviceLine = [confirmation.service_name, confirmation.client_name]
    .filter(Boolean)
    .join(" · ");
  const staffLine = [confirmation.collaborator_name, dateLabel]
    .filter(Boolean)
    .join(" · ");
  const expenseLine = [
    confirmation.expense_description,
    confirmation.expense_category,
    confirmation.expense_amount !== undefined &&
    confirmation.expense_amount !== null &&
    confirmation.expense_amount !== ""
      ? String(confirmation.expense_amount)
      : null,
  ]
    .filter(Boolean)
    .join(" · ");

  return (
    <div
      className={`assistant-confirmation ${
        cancelled ? "is-cancelled" : "is-success"
      }`}
    >
      <strong>
        <span aria-hidden="true">{cancelled ? "✕" : "✓"}</span>{" "}
        {confirmation.message}
      </strong>
      {serviceLine ? <span>{serviceLine}</span> : null}
      {staffLine ? <span>{staffLine}</span> : null}
      {expenseLine ? <span>{expenseLine}</span> : null}
    </div>
  );
}

export function AssistantWidget({ me }: { me: Me }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<AssistantChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [conversationId, setConversationId] = useState<string | null>(() =>
    loadAssistantConversationId(),
  );
  const [sending, setSending] = useState(false);
  const [confirmingDraftId, setConfirmingDraftId] = useState<string | null>(
    null,
  );
  const [error, setError] = useState<WidgetError | null>(null);
  const fabRef = useRef<HTMLButtonElement | null>(null);
  const panelRef = useRef<HTMLElement | null>(null);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);
  const messagesRef = useRef<HTMLDivElement | null>(null);
  const wasOpenRef = useRef(false);
  const messageCounterRef = useRef(0);

  const busy = sending || confirmingDraftId !== null;
  const quickPrompts = assistantQuickPrompts(me);
  const isManager = assistantIsManager(me);

  function nextMessageId(): string {
    messageCounterRef.current += 1;
    return `assistant-message-${Date.now()}-${messageCounterRef.current}`;
  }

  useEffect(() => {
    saveAssistantConversationId(conversationId);
  }, [conversationId]);

  useEffect(() => {
    if (open) {
      wasOpenRef.current = true;
      inputRef.current?.focus();
      return;
    }
    if (wasOpenRef.current) {
      wasOpenRef.current = false;
      fabRef.current?.focus();
    }
  }, [open]);

  useEffect(() => {
    if (!open) return;
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setOpen(false);
        return;
      }
      if (event.key !== "Tab") return;
      const panel = panelRef.current;
      if (!panel) return;
      const focusable = Array.from(
        panel.querySelectorAll<HTMLElement>(
          'button:not([disabled]), a[href], textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])',
        ),
      ).filter((element) => element.offsetParent !== null);
      if (focusable.length === 0) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const container = messagesRef.current;
    if (container) {
      container.scrollTop = container.scrollHeight;
    }
  }, [open, messages, sending, error]);

  async function submitMessage(rawText: string) {
    const text = rawText.trim();
    if (!text || busy) return;
    setInput("");
    setError(null);
    setMessages((current) => [
      ...current,
      { id: nextMessageId(), role: "user", text },
    ]);
    setSending(true);
    try {
      let result;
      try {
        result = await sendAiCommand(text, conversationId);
      } catch (err) {
        if (isAssistantStaleConversationError(err, conversationId)) {
          // Conversa antiga inválida no sessionStorage: recomeça sem o id.
          setConversationId(null);
          result = await sendAiCommand(text, null);
        } else {
          throw err;
        }
      }
      setConversationId(result.conversation_id);
      setMessages((current) => [
        ...current,
        {
          id: nextMessageId(),
          role: "assistant",
          text: result.reply,
          drafts: result.drafts.length > 0 ? result.drafts : undefined,
        },
      ]);
    } catch (err) {
      setError({
        message:
          err instanceof ApiError ? err.message : t("assistant.sendError"),
        showAgentSettings: assistantAgentSettingsHint(err, me),
      });
    } finally {
      setSending(false);
    }
  }

  function handleFormSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void submitMessage(input);
  }

  function handleInputKeyDown(
    event: ReactKeyboardEvent<HTMLTextAreaElement>,
  ) {
    if (event.key !== "Enter" || event.shiftKey) return;
    if (event.nativeEvent.isComposing) return;
    event.preventDefault();
    if (busy) return;
    void submitMessage(input);
  }

  function startNewConversation() {
    if (busy) return;
    setMessages([]);
    setConversationId(null);
    setInput("");
    setError(null);
    inputRef.current?.focus();
  }

  async function handleConfirmDraft(messageId: string, draft: AiDraft) {
    if (busy) return;
    setConfirmingDraftId(draft.id);
    setError(null);
    try {
      const result = await confirmAiDraft(draft.id);
      const confirmationId = nextMessageId();
      setMessages((current) => {
        const updated = current.map((message) =>
          message.id === messageId
            ? {
                ...message,
                drafts: message.drafts?.filter(
                  (item) => item.id !== draft.id,
                ),
              }
            : message,
        );
        return [
          ...updated,
          {
            id: confirmationId,
            role: "assistant",
            text: result.message,
            confirmation: result,
          },
        ];
      });
    } catch (err) {
      setError({
        message:
          err instanceof ApiError ? err.message : t("assistant.confirmError"),
        showAgentSettings: false,
      });
    } finally {
      setConfirmingDraftId(null);
    }
  }

  return (
    <div className="assistant-widget">
      {open ? (
        <section
          ref={panelRef}
          id={PANEL_ID}
          className="assistant-panel"
          role="dialog"
          aria-modal="true"
          aria-labelledby={TITLE_ID}
        >
          <header className="assistant-header">
            <div className="assistant-header-brand">
              <span className="assistant-header-icon" aria-hidden="true">
                <SparkleChatIcon size={20} />
              </span>
              <div>
                <strong id={TITLE_ID}>{t("assistant.title")}</strong>
                <span>{t("assistant.subtitle")}</span>
              </div>
            </div>
            <button
              className="assistant-close"
              type="button"
              onClick={() => setOpen(false)}
              aria-label={t("assistant.close")}
              title={t("assistant.close")}
            >
              <span aria-hidden="true">✕</span>
            </button>
          </header>

          <div className="assistant-toolbar">
            <button
              className="assistant-toolbar-button"
              type="button"
              onClick={startNewConversation}
              disabled={busy}
            >
              {t("assistant.newConversation")}
            </button>
            {isManager ? (
              <Link
                className="assistant-central-link"
                href="/major-ia"
                onClick={() => setOpen(false)}
              >
                {t("assistant.openCentral")}
              </Link>
            ) : null}
          </div>

          <div
            className="assistant-messages"
            ref={messagesRef}
            aria-live="polite"
          >
            {messages.length === 0 && !sending ? (
              <div className="assistant-empty">
                <span className="assistant-empty-icon" aria-hidden="true">
                  ✦
                </span>
                <p className="assistant-empty-title">
                  {t("assistant.welcomeTitle")}
                </p>
                <p className="assistant-empty-text">
                  {t("assistant.welcomeText")}
                </p>
                <div
                  className="assistant-suggestions"
                  role="group"
                  aria-label={t("assistant.suggestionsAria")}
                >
                  {quickPrompts.map((prompt) => {
                    const text = t(prompt.textKey);
                    return (
                      <button
                        key={prompt.id}
                        className="assistant-suggestion"
                        type="button"
                        onClick={() => void submitMessage(text)}
                        disabled={busy}
                      >
                        {text}
                      </button>
                    );
                  })}
                </div>
              </div>
            ) : null}

            {messages.map((message) => (
              <div
                key={message.id}
                className={`assistant-message assistant-message-${message.role}`}
              >
                {message.role === "assistant" ? (
                  <span className="assistant-avatar" aria-hidden="true">
                    ✦
                  </span>
                ) : null}
                <div className="assistant-message-content">
                  {message.confirmation ? (
                    <ConfirmationCard
                      confirmation={message.confirmation}
                    />
                  ) : (
                    <div className="assistant-bubble">
                      {message.role === "assistant" ? (
                        <strong className="assistant-bubble-label">
                          {t("assistant.title")}
                        </strong>
                      ) : null}
                      <Paragraphs text={message.text} />
                    </div>
                  )}
                  {message.drafts && message.drafts.length > 0 ? (
                    <div className="assistant-drafts">
                      <span className="assistant-drafts-title">
                        {t("assistant.pendingActions")}
                      </span>
                      {message.drafts.map((draft) => (
                        <div className="assistant-draft-card" key={draft.id}>
                          <span>{draft.summary}</span>
                          <button
                            className="assistant-draft-confirm"
                            type="button"
                            onClick={() =>
                              void handleConfirmDraft(message.id, draft)
                            }
                            disabled={busy}
                            aria-label={t("assistant.confirmDraftAria", {
                              summary: draft.summary,
                            })}
                          >
                            {confirmingDraftId === draft.id
                              ? t("assistant.confirming")
                              : t("assistant.confirm")}
                          </button>
                        </div>
                      ))}
                    </div>
                  ) : null}
                </div>
              </div>
            ))}

            {sending ? (
              <div
                className="assistant-message assistant-message-assistant assistant-typing"
                aria-label={t("assistant.typing")}
              >
                <span className="assistant-avatar" aria-hidden="true">
                  ✦
                </span>
                <div className="assistant-message-content">
                  <div className="assistant-bubble assistant-typing-bubble">
                    <span
                      className="assistant-typing-dots"
                      aria-hidden="true"
                    >
                      <span />
                      <span />
                      <span />
                    </span>
                    <span className="assistant-sr-only">
                      {t("assistant.typing")}
                    </span>
                  </div>
                </div>
              </div>
            ) : null}
          </div>

          <div className="assistant-footer">
            {error ? (
              <div className="assistant-error" role="alert">
                <p>{error.message}</p>
                {error.showAgentSettings ? (
                  <p className="assistant-error-hint">
                    {t("assistant.agentSettingsHint")}{" "}
                    <Link
                      href="/configuracoes/agente"
                      onClick={() => setOpen(false)}
                    >
                      {t("assistant.openAgentSettings")}
                    </Link>
                  </p>
                ) : null}
              </div>
            ) : null}

            <form className="assistant-input-form" onSubmit={handleFormSubmit}>
              <label className="assistant-sr-only" htmlFor={INPUT_ID}>
                {t("assistant.inputAria")}
              </label>
              <textarea
                id={INPUT_ID}
                ref={inputRef}
                className="assistant-input"
                value={input}
                onChange={(event) => setInput(event.target.value)}
                onKeyDown={handleInputKeyDown}
                placeholder={t("assistant.inputPlaceholder")}
                aria-label={t("assistant.inputAria")}
                aria-describedby={INPUT_HINT_ID}
                rows={1}
                maxLength={2000}
              />
              <button
                className="assistant-send"
                type="submit"
                disabled={busy || !input.trim()}
                aria-label={
                  sending ? t("assistant.sending") : t("assistant.sendAria")
                }
                title={
                  sending ? t("assistant.sending") : t("assistant.sendAria")
                }
              >
                <SendIcon />
                <span className="assistant-sr-only">
                  {t("assistant.send")}
                </span>
              </button>
            </form>
            <p className="assistant-input-hint" id={INPUT_HINT_ID}>
              {t("assistant.inputHint")}
            </p>
          </div>
        </section>
      ) : null}

      <button
        ref={fabRef}
        className={`assistant-fab ${open ? "is-open" : ""}`}
        type="button"
        onClick={() => setOpen((current) => !current)}
        aria-label={open ? t("assistant.close") : t("assistant.openAria")}
        aria-expanded={open}
        aria-controls={open ? PANEL_ID : undefined}
        tabIndex={open ? -1 : 0}
        title={t("assistant.openAria")}
      >
        <SparkleChatIcon size={26} />
      </button>
    </div>
  );
}
