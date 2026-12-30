import { describe, expect, it } from "vitest";

import { parseChatMessage, sanitizeChatUrl } from "../lib/chat-links";

const ORIGIN = "http://localhost:3000";

describe("links em mensagens do chat público", () => {
  it("transforma o link de agendamento em botão e remove a URL do texto", () => {
    const result = parseChatMessage(
      "Claro! Escolha seu horário neste link seguro: https://app.major.app/cliente/demo/agendar.",
      ORIGIN,
    );

    expect(result.text).toBe(
      "Claro! Escolha seu horário neste link seguro:",
    );
    expect(result.actions).toEqual([
      {
        href: "/cliente/demo/agendar",
        external: false,
        kind: "booking",
      },
    ]);
    expect(result.text).not.toContain("http");
  });

  it("aceita link do mesmo domínio e classifica links genéricos", () => {
    const result = parseChatMessage(
      "Veja os detalhes em http://localhost:3000/cliente/demo",
      ORIGIN,
    );
    expect(result.text).toBe("Veja os detalhes em");
    expect(result.actions).toEqual([
      {
        href: "/cliente/demo",
        external: false,
        kind: "link",
      },
    ]);
  });

  it("mantém links externos como texto simples", () => {
    const text = "Acesse https://exemplo-externo.com/oferta para saber mais.";
    const result = parseChatMessage(text, ORIGIN);
    expect(result.text).toBe(text);
    expect(result.actions).toEqual([]);
  });

  it("limpa pontuação final e parênteses do link", () => {
    const result = parseChatMessage(
      "Agende aqui: (https://app.major.app/cliente/demo/agendar).",
      ORIGIN,
    );
    expect(result.actions).toHaveLength(1);
    expect(result.actions[0]?.href).toBe("/cliente/demo/agendar");
    expect(result.text).toBe("Agende aqui:");
  });

  it("rejeita protocolos não http(s)", () => {
    expect(sanitizeChatUrl("javascript:alert(1)")).toBeNull();
    expect(sanitizeChatUrl("data:text/html,oi")).toBeNull();
    expect(sanitizeChatUrl("https://app.major.app/cliente/demo")?.pathname).toBe(
      "/cliente/demo",
    );
  });

  it("rejeita path protocol-relative e barra invertida inicial", () => {
    expect(sanitizeChatUrl("https://app.major.app//evil.example")).toBeNull();
    expect(sanitizeChatUrl("http://localhost:3000//evil.example")).toBeNull();
    expect(sanitizeChatUrl("https://app.major.app/\\evil.example")).toBeNull();
    expect(sanitizeChatUrl("https://app.major.app/%5cevil.example")).not.toBeNull();

    for (const url of [
      "https://app.major.app//evil.example",
      "http://localhost:3000//evil.example/oferta",
      "https://app.major.app/\\evil.example",
    ]) {
      const result = parseChatMessage(`Acesse ${url} agora`, ORIGIN);
      expect(result.actions).toEqual([]);
      expect(result.text).toContain(url);
    }
  });

  it("deduplica o mesmo link repetido", () => {
    const result = parseChatMessage(
      "Link: https://app.major.app/cliente/demo/agendar e de novo https://app.major.app/cliente/demo/agendar",
      ORIGIN,
    );
    expect(result.actions).toHaveLength(1);
  });
});
