import { AuthHeading } from "@/components/auth/AuthHeading";
import { RegisterSteps } from "@/components/auth/RegisterParts";
import { LoginFooterLink } from "@/components/auth/RoleLoginForm";
import { RolePicker } from "@/components/auth/RolePicker";
import { ArrowRight, LockKeyhole } from "lucide-react";
import Link from "next/link";

export default function RegisterHubPage() {
  return (
    <>
      <RegisterSteps step={1} />
      <AuthHeading
        eyebrow="Create account"
        title="Find your place on campus."
        subtitle="Choose how you'll use J Eats. Document verification is required before activation."
      />
      <div className="mt-7">
        <RolePicker
          label="Register as"
          layout="list"
          items={[
            {
              key: "customer",
              tone: "customer",
              title: "Customer",
              tagline: "Students & staff",
              description: "Students and staff: order ahead and choose pickup or campus delivery.",
              href: "/register/customer",
              badge: "ID required",
              cta: "Register as customer",
            },
            {
              key: "rider",
              tone: "rider",
              title: "Delivery Rider",
              tagline: "Peer delivery",
              description: "Earn by helping meals reach your campus community.",
              href: "/register/rider",
              badge: "Approval required",
              cta: "Become a rider",
            },
            {
              key: "cafeteria",
              tone: "cafeteria",
              title: "Cafeteria",
              tagline: "Canteen partners",
              description: "Manage your menu, orders and campus pickup points.",
              href: "/register/cafeteria",
              badge: "Approval required",
              cta: "Register cafeteria",
            },
          ]}
        />
      </div>

      <div
        data-tone="admin"
        className="auth-enter auth-enter-4 mt-5 flex items-start gap-3.5 rounded-[1.25rem] border border-dashed border-[var(--auth-line-strong)] p-4 sm:p-5"
      >
        <span className="role-medallion !h-10 !w-10 shrink-0 !rounded-xl">
          <LockKeyhole className="h-[1.1rem] w-[1.1rem]" />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="font-display text-[15px] font-bold">Administrator · restricted</h2>
            <span className="rounded-full bg-[color-mix(in_srgb,var(--auth-ink)_7%,transparent)] px-2 py-0.5 text-[10.5px] font-semibold text-[var(--auth-ink-soft)]">
              Invitation only
            </span>
          </div>
          <p className="mt-1 text-[13px] font-semibold text-[var(--auth-ink)]">Authorised accounts only</p>
          <p className="mt-0.5 text-[13px] leading-snug text-[var(--auth-ink-soft)]">
            No public administrator registration. Access is issued by secure invitation and approval.
          </p>
          <Link
            href="/login/admin"
            className="mt-2.5 inline-flex items-center gap-1.5 text-[13px] font-semibold text-[var(--auth-green)] hover:underline"
          >
            Secure administrator login <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      </div>

      <LoginFooterLink prompt="Already part of J Eats?" href="/login" label="Log in" />
    </>
  );
}
