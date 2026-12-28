import { ModuleGate } from "@/components/module-gate";
import { SubscriptionsDashboard } from "@/components/subscriptions/subscriptions-dashboard";

export default function SubscribersPage() {
  return (
    <ModuleGate capability="subscriptions">
      <SubscriptionsDashboard section="subscribers" />
    </ModuleGate>
  );
}
