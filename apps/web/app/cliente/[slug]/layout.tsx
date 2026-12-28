import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";

import { PwaRegister } from "@/components/pwa/pwa-register";
import { clinicManifestPath, normalizeClinicSlug } from "@/lib/public";

type ClinicLayoutParams = {
  params: Promise<{ slug: string }>;
};

export async function generateMetadata({
  params,
}: ClinicLayoutParams): Promise<Metadata> {
  const { slug } = await params;
  const normalized = normalizeClinicSlug(slug) ?? slug.trim().toLowerCase();
  return {
    title: {
      default: "Sora Studio",
      template: "%s · Sora Studio",
    },
    applicationName: "Sora Studio",
    manifest: clinicManifestPath(normalized),
    appleWebApp: {
      capable: true,
      title: "Sora Studio",
      statusBarStyle: "default",
    },
    icons: {
      icon: [
        {
          url: "/icons/icon-192.png",
          sizes: "192x192",
          type: "image/png",
        },
        {
          url: "/icons/icon-512.png",
          sizes: "512x512",
          type: "image/png",
        },
      ],
      apple: [
        {
          url: "/icons/apple-touch-icon.png",
          sizes: "180x180",
          type: "image/png",
        },
      ],
    },
  };
}

export const viewport: Viewport = {
  themeColor: "#4f46e5",
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
};

export default function ClinicLayout({ children }: { children: ReactNode }) {
  return (
    <>
      {children}
      <PwaRegister />
    </>
  );
}
