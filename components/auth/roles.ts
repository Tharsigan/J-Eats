import { Bike, ShieldCheck, Store, UtensilsCrossed, type LucideIcon } from "lucide-react";

export type AuthRoleKey = "customer" | "rider" | "cafeteria" | "admin";

export type AuthRole = {
  key: AuthRoleKey;
  title: string;
  /** Shorter label for the compact role switch. */
  short: string;
  description: string;
  /** One-line hint under the title, e.g. who the role is for. */
  tagline: string;
  icon: LucideIcon;
  loginHref: string;
};

/** The four ways into J Eats, in the order they are shown. Routes are the existing /login/* pages. */
export const AUTH_ROLES: AuthRole[] = [
  {
    key: "customer",
    title: "Customer",
    short: "Customer",
    tagline: "Students & staff",
    description: "Order campus meals ahead, then pick up or get them delivered.",
    icon: UtensilsCrossed,
    loginHref: "/login/customer",
  },
  {
    key: "rider",
    title: "Rider",
    short: "Rider",
    tagline: "Peer delivery",
    description: "Collect orders from canteens and drop them across campus.",
    icon: Bike,
    loginHref: "/login/rider",
  },
  {
    key: "cafeteria",
    title: "Cafeteria",
    short: "Cafeteria",
    tagline: "Canteen partners",
    description: "Run your menu, live order queue and pickup counter.",
    icon: Store,
    loginHref: "/login/cafeteria",
  },
  {
    key: "admin",
    title: "Administrator",
    short: "Admin",
    tagline: "Restricted access",
    description: "Campus operations, approvals and verification reviews.",
    icon: ShieldCheck,
    loginHref: "/login/admin",
  },
];

export function roleByKey(key: AuthRoleKey): AuthRole {
  return AUTH_ROLES.find((r) => r.key === key)!;
}
