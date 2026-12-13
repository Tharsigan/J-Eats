import { RiderPresence } from "@/components/courier/RiderPresence";
import { RoleShell } from "@/components/layout/RoleShell";

export default function CourierLayout({ children }: { children: React.ReactNode }) {
  return (
    <RoleShell role="courier">
      <RiderPresence />
      {children}
    </RoleShell>
  );
}
