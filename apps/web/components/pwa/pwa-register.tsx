"use client";

import { useEffect } from "react";

import { initInstallPromptCapture } from "@/lib/pwa";

/**
 * Registra o service worker do canal público e captura o evento de instalação
 * do PWA. Falhas são silenciosas: a aplicação continua funcionando sem PWA.
 */
export function PwaRegister() {
  useEffect(() => {
    if (typeof window === "undefined") return;
    const cleanupInstallPrompt = initInstallPromptCapture();

    if (window.isSecureContext && "serviceWorker" in navigator) {
      try {
        void navigator.serviceWorker
          .register("/cliente/sw.js", { scope: "/cliente/" })
          .then((registration) => {
            void registration.update().catch(() => {
              // Atualização em background indisponível.
            });
          })
          .catch(() => {
            // Sem PWA: não interfere no uso normal.
          });
      } catch {
        // Ambiente sem suporte a service worker.
      }
    }

    return () => {
      cleanupInstallPrompt();
    };
  }, []);

  return null;
}
