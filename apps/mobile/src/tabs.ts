import type { Me } from "./api";
import { canAccessInbox } from "./inbox";

export type Tab =
  | "home"
  | "agenda"
  | "inbox"
  | "clients"
  | "management"
  | "command"
  | "profile";

export type AppTab = {
  key: Tab;
  label: string;
  icon: string;
  wide?: boolean;
};

export function isManagerRole(role: Me["role"]): boolean {
  return role === "OWNER" || role === "ADMIN";
}

export function canAccessSales(me: Pick<Me, "role">): boolean {
  return isManagerRole(me.role);
}

export function canAccessFinance(me: Pick<Me, "role">): boolean {
  return isManagerRole(me.role);
}

export function canAccessAutomations(me: Pick<Me, "role">): boolean {
  return isManagerRole(me.role);
}

export function canAccessTeam(me: Pick<Me, "role">): boolean {
  return isManagerRole(me.role);
}

export function canAccessManagement(me: Pick<Me, "role">): boolean {
  return isManagerRole(me.role);
}

export function getVisibleTabs(me: Me): AppTab[] {
  const tabs: AppTab[] = [
    { key: "home", label: "Início", icon: "⌂" },
    { key: "agenda", label: "Agenda", icon: "▤" },
  ];
  if (canAccessInbox(me)) {
    tabs.push({
      key: "inbox",
      label: "Atendimento",
      icon: "✉",
      wide: true,
    });
  }
  tabs.push({ key: "clients", label: "Clientes", icon: "◎" });
  if (canAccessManagement(me)) {
    tabs.push({
      key: "management",
      label: "Gestão",
      icon: "▦",
      wide: true,
    });
  }
  tabs.push({ key: "profile", label: "Perfil", icon: "◉" });
  return tabs;
}
