import type { Metadata } from "next";
import type { ReactNode } from "react";

import { I18nProvider } from "@/components/i18n-provider";
import { ThemeProvider } from "@/components/theme-provider";

import "./globals.css";

export const metadata: Metadata = {
  title: "Major Studio",
  description: "Painel de gestão para clínicas, salões e barbearias.",
};

const themeInitScript = `(function(){try{var m=localStorage.getItem("sora.theme_mode");var d=window.matchMedia&&window.matchMedia("(prefers-color-scheme: dark)").matches;var t=m==="dark"||(m!=="light"&&d)?"dark":"light";document.documentElement.dataset.theme=t;document.documentElement.style.colorScheme=t;}catch(e){}})();`;

const pwaInstallInitScript = `(function(){try{window.__soraInstallPrompt=null;window.addEventListener("beforeinstallprompt",function(e){e.preventDefault();window.__soraInstallPrompt=e;window.dispatchEvent(new Event("sora:installprompt"));});window.addEventListener("appinstalled",function(){window.__soraInstallPrompt=null;window.dispatchEvent(new Event("sora:installprompt"));});}catch(e){}})();`;

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="pt-BR" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeInitScript }} />
        <script dangerouslySetInnerHTML={{ __html: pwaInstallInitScript }} />
      </head>
      <body>
        <ThemeProvider>
          <I18nProvider>{children}</I18nProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}
