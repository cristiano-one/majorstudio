import { ModuleGate } from "@/components/module-gate";
import { SubscriptionsDashboard } from "@/components/subscriptions/subscriptions-dashboard";

export default function PlansPage() {
  return (
    <ModuleGate capability="subscriptions">
      <SubscriptionsDashboard section="plans" />
    </ModuleGate>
  );
}
