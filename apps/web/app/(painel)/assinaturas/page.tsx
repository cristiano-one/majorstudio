"use client";

import { redirect } from "next/navigation";

import { ModuleGate } from "@/components/module-gate";

function RedirectToSubscribers() {
  redirect("/assinaturas/assinantes");
  return null;
}

export default function SubscriptionsRedirectPage() {
  return (
    <ModuleGate capability="subscriptions">
      <RedirectToSubscribers />
    </ModuleGate>
  );
}
