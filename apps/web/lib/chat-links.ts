export type ChatAction = {
  href: string;
  external: boolean;
  kind: "booking" | "link";
};

export type ParsedChatMessage = {
  text: string;
  actions: ChatAction[];
};

const URL_RE = /https?:\/\/[^\s<>"']+/gi;
const TRUSTED_PUBLIC_PREFIXES = ["/cliente/", "/public/", "/checkin/"];

function trimTrailingPunctuation(value: string): string {
  let url = value.trim();
  while (/[.,;:!?]$/.test(url)) {
    url = url.slice(0, -1);
  }
  while (url.endsWith(")") && !url.includes("(")) {
    url = url.slice(0, -1);
  }
  if (url.endsWith(")") && (url.match(/\(/g)?.length ?? 0) < (url.match(/\)/g)?.length ?? 0)) {
    url = url.slice(0, -1);
  }
  return url;
}

export function sanitizeChatUrl(raw: string): URL | null {
  const candidate = trimTrailingPunctuation(raw);
  if (!candidate) return null;
  try {
    const url = new URL(candidate);
    if (url.protocol !== "http:" && url.protocol !== "https:") return null;
    // Rejeita caminhos que o navegador resolveria como URL protocol-relative
    // (//evil.example) ou com barra invertida inicial (/\evil.example).
    if (
      url.pathname.startsWith("//") ||
      url.pathname.startsWith("/\\") ||
      url.pathname.includes("\\")
    ) {
      return null;
    }
    return url;
  } catch {
    return null;
  }
}

export function isTrustedChatUrl(url: URL, origin?: string): boolean {
  const path = url.pathname.toLowerCase();
  if (TRUSTED_PUBLIC_PREFIXES.some((prefix) => path.startsWith(prefix))) {
    return true;
  }
  if (origin) {
    try {
      return url.origin === new URL(origin).origin;
    } catch {
      return false;
    }
  }
  return false;
}

/**
 * Extrai links públicos confiáveis de uma mensagem do chat e devolve o texto
 * sem a URL, para a UI renderizar um botão de ação em vez de texto copiável.
 * URLs externas/não confiáveis permanecem como texto simples.
 */
export function parseChatMessage(
  text: string,
  origin?: string,
): ParsedChatMessage {
  const actions: ChatAction[] = [];
  const seen = new Set<string>();

  const withoutLinks = text.replace(URL_RE, (match) => {
    const url = sanitizeChatUrl(match);
    if (!url || !isTrustedChatUrl(url, origin)) {
      return match;
    }
    const safeRelative =
      url.pathname.startsWith("/") &&
      !url.pathname.startsWith("//") &&
      !url.pathname.startsWith("/\\");
    const internal = safeRelative;
    const href = `${url.pathname}${url.search}${url.hash}`;
    const external = !internal;
    if (!seen.has(href)) {
      seen.add(href);
      actions.push({
        href: internal ? href : url.toString(),
        external,
        kind: /\/agendar\/?$/i.test(url.pathname) ? "booking" : "link",
      });
    }
    return "";
  });

  const cleaned = withoutLinks
    .replace(/\(\s*\)/g, "")
    .replace(/\(\s*([.,;:!?])/g, "$1")
    .replace(/\(\s*$/g, "")
    .replace(/[ \t]+\n/g, "\n")
    .replace(/\n{3,}/g, "\n\n")
    .replace(/[ \t]{2,}/g, " ")
    .replace(/\s+([.,;:!?])/g, "$1")
    .replace(/([:;,\-–—])\.$/, ".")
    .trim();

  return { text: cleaned, actions };
}
