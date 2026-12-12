import { RoleRail } from "@/components/auth/RoleRail";
import { AuthShell } from "@/components/layout/AuthShell";

/** Every sign-in page shares the food frame; the role switch persists between roles. */
export default function LoginLayout({ children }: { children: React.ReactNode }) {
  return (
    <AuthShell variant="food">
      <RoleRail />
      {children}
    </AuthShell>
  );
}
