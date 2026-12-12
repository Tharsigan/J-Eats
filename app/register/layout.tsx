import { AuthShell } from "@/components/layout/AuthShell";

/** Every registration page shares the campus frame. */
export default function RegisterLayout({ children }: { children: React.ReactNode }) {
  return <AuthShell variant="campus">{children}</AuthShell>;
}
