import { ModuleGate } from "@/components/module-gate";
import { SubscriptionsDashboard } from "@/components/subscriptions/subscriptions-dashboard";

export default function ContractPage() {
  return (
    <ModuleGate capability="subscriptions">
      <SubscriptionsDashboard section="contract" />
    </ModuleGate>
  );
}
