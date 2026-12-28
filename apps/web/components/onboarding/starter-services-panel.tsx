"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { useI18n } from "@/components/i18n-provider";
import {
  createService,
  getServices,
  getTenantProfile,
  type Me,
  type StarterServiceSuggestion,
} from "@/lib/api";
import { formatPrice } from "@/lib/public";

type StarterItem = StarterServiceSuggestion & {
  status: "idle" | "adding" | "added";
};

function normalizeServiceName(value: string): string {
  return value.trim().toLowerCase();
}

export function StarterServicesPanel({ me }: { me: Me }) {
  const { t } = useI18n();
  const isManager = me.role === "OWNER" || me.role === "ADMIN";
  const [items, setItems] = useState<StarterItem[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!isManager) return;
    let active = true;
    Promise.all([getTenantProfile(), getServices()])
      .then(([profile, services]) => {
        if (!active) return;
        const existingNames = new Set(
          services.map((service) => normalizeServiceName(service.name)),
        );
        const pending = (profile.starter_services ?? [])
          .filter(
            (suggestion) =>
              !existingNames.has(normalizeServiceName(suggestion.name)),
          )
          .map<StarterItem>((suggestion) => ({
            ...suggestion,
            status: "idle",
          }));
        setItems(pending);
      })
      .catch(() => {
        // Sugestões são opcionais; não quebra o dashboard se o perfil falhar.
      });
    return () => {
      active = false;
    };
  }, [isManager]);

  async function handleAdd(index: number) {
    const suggestion = items[index];
    if (!suggestion || suggestion.status !== "idle") return;
    setError(null);
    setItems((current) =>
      current.map((item, itemIndex) =>
        itemIndex === index ? { ...item, status: "adding" } : item,
      ),
    );
    try {
      await createService({
        name: suggestion.name,
        description: suggestion.description,
        duration_minutes: suggestion.duration_minutes,
        buffer_minutes: suggestion.buffer_minutes,
        price: suggestion.price,
        cost: suggestion.cost,
        requires_deposit: false,
        deposit_amount: null,
        show_average_price: true,
        is_active: true,
      });
      setItems((current) =>
        current.map((item, itemIndex) =>
          itemIndex === index ? { ...item, status: "added" } : item,
        ),
      );
    } catch {
      setItems((current) =>
        current.map((item, itemIndex) =>
          itemIndex === index ? { ...item, status: "idle" } : item,
        ),
      );
      setError(t("onboarding.starter.error"));
    }
  }

  if (!isManager) return null;
  if (items.length === 0) return null;
  if (!items.some((item) => item.status !== "added")) return null;

  return (
    <section className="panel">
      <div className="panel-title">
        <h2>{t("onboarding.starter.title")}</h2>
        <Link
          className="button button-ghost button-small"
          href="/catalogo/servicos"
        >
          {t("onboarding.starter.openCatalog")}
        </Link>
      </div>
      <p className="subtitle">{t("onboarding.starter.subtitle")}</p>
      {error ? <p className="error">{error}</p> : null}
      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>{t("catalog.services.colService")}</th>
              <th>{t("catalog.services.colDuration")}</th>
              <th>{t("catalog.services.colPrice")}</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {items.map((item, index) => (
              <tr key={`${normalizeServiceName(item.name)}-${index}`}>
                <td>
                  <strong>{item.name}</strong>
                  {item.description ? (
                    <div className="muted-small">{item.description}</div>
                  ) : null}
                </td>
                <td>
                  {t("onboarding.starter.minutes", {
                    minutes: item.duration_minutes,
                  })}
                </td>
                <td className="price-cell">{formatPrice(item.price)}</td>
                <td>
                  <button
                    className="button button-small"
                    type="button"
                    disabled={item.status !== "idle"}
                    onClick={() => void handleAdd(index)}
                  >
                    {item.status === "adding"
                      ? t("onboarding.starter.adding")
                      : item.status === "added"
                        ? t("onboarding.starter.added")
                        : t("onboarding.starter.add")}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
