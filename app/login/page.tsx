import { AuthHeading } from "@/components/auth/AuthHeading";
import { DemoQuickLogin } from "@/components/auth/DemoQuickLogin";
import { LoginFooterLink } from "@/components/auth/RoleLoginForm";
import { RolePicker } from "@/components/auth/RolePicker";
import { AUTH_ROLES } from "@/components/auth/roles";

const CTA: Record<string, string> = {
  customer: "Continue as Customer",
  rider: "Continue as Rider",
  cafeteria: "Continue as Cafeteria",
  admin: "Continue as Administrator",
};

export default function LoginHubPage() {
  return (
    <>
      <AuthHeading
        eyebrow="Sign in"
        title="Welcome back, foodie."
        subtitle="Choose how you sign in to J Eats."
      />
      <div className="mt-7">
        <RolePicker
          label="Sign in as"
          items={AUTH_ROLES.map((r) => ({
            key: r.key,
            tone: r.key,
            title: r.title,
            tagline: r.tagline,
            description: r.description,
            href: r.loginHref,
            cta: CTA[r.key],
          }))}
        />
      </div>
      <DemoQuickLogin />
      <LoginFooterLink prompt="No account yet?" href="/register" label="Create account" />
    </>
  );
}
