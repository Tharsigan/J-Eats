import type { Role } from "./types";
import {
  Banknote,
  BarChart3,
  Bike,
  CalendarCheck,
  CalendarDays,
  ClipboardCheck,
  ClipboardList,
  HandCoins,
  House,
  TriangleAlert,
  MessageSquareWarning,
  LayoutGrid,
  Map as MapIcon,
  MapPin,
  Megaphone,
  RotateCcw,
  ScrollText,
  Settings,
  Shield,
  Star,
  Tag,
  ShoppingBag,
  UserRound,
  Users,
  UtensilsCrossed,
  Wallet,
  type LucideIcon,
} from "lucide-react";

export type NavItem = {
  href: string;
  label: string;
  icon: LucideIcon;
  /** Sidebar section heading (cafeteria and admin workspaces). */
  group?: string;
  /** Shown in the phone tab bar (customer and rider workspaces). */
  tab?: boolean;
  /** Shorter label for the phone tab bar. */
  short?: string;
};

export const NAV: Record<Role, NavItem[]> = {
  customer: [
    { href: "/", label: "Home", icon: House, tab: true },
    { href: "/customer/explore", label: "Explore Food", icon: UtensilsCrossed, tab: true, short: "Explore" },
    { href: "/customer/orders", label: "My Orders", icon: ClipboardList, tab: true, short: "Orders" },
    { href: "/customer/pre-orders", label: "Pre-Orders", icon: ShoppingBag },
    { href: "/customer/wallet", label: "Wallet", icon: Wallet },
    { href: "/customer/track", label: "Track Order", icon: MapPin, tab: true, short: "Track" },
    { href: "/customer/stalls", label: "Campus Events", icon: CalendarDays },
    { href: "/customer/profile", label: "Profile", icon: UserRound },
  ],
  courier: [
    { href: "/courier", label: "Dashboard", icon: LayoutGrid, tab: true, short: "Today" },
    { href: "/courier/jobs", label: "Delivery Jobs", icon: Bike, tab: true, short: "Jobs" },
    { href: "/courier/navigate", label: "Active Delivery", icon: MapPin, tab: true, short: "Active" },
    { href: "/courier/map", label: "Campus Map", icon: MapIcon, tab: true, short: "Map" },
    { href: "/courier/earnings", label: "Earnings", icon: Wallet },
    { href: "/courier/profile", label: "Profile", icon: UserRound },
  ],
  cafeteria: [
    { href: "/cafeteria", label: "Dashboard", icon: LayoutGrid, group: "Service" },
    { href: "/cafeteria/menu", label: "Menu Management", icon: UtensilsCrossed, group: "Service" },
    { href: "/cafeteria/orders", label: "Orders", icon: ClipboardList, group: "Service" },
    { href: "/cafeteria/queue", label: "Analytics", icon: BarChart3, group: "Business" },
    { href: "/cafeteria/earnings", label: "Earnings", icon: Wallet, group: "Business" },
    { href: "/cafeteria/promos", label: "Promos", icon: Tag, group: "Business" },
    { href: "/cafeteria/promotions", label: "Featured & Ads", icon: Megaphone, group: "Business" },
    { href: "/cafeteria/reviews", label: "Reviews", icon: Star, group: "Business" },
    { href: "/cafeteria/profile", label: "Profile", icon: UserRound, group: "Account" },
  ],
  admin: [
    { href: "/admin", label: "Overview", icon: LayoutGrid, group: "Operations" },
    { href: "/admin/approvals", label: "Pending Approvals", icon: ClipboardCheck, group: "Operations" },
    { href: "/admin/events", label: "Events Approval", icon: CalendarCheck, group: "Operations" },
    { href: "/admin/ads", label: "Explore Ads", icon: Megaphone, group: "Operations" },
    { href: "/admin/users", label: "Users", icon: Users, group: "Operations" },
    { href: "/admin/delivery-problems", label: "Delivery Problems", icon: TriangleAlert, group: "Operations" },
    { href: "/admin/complaints", label: "Complaints", icon: MessageSquareWarning, group: "Operations" },
    { href: "/admin/ledger", label: "Transactions", icon: ScrollText, group: "Money" },
    { href: "/admin/finance", label: "Finance", icon: Banknote, group: "Money" },
    { href: "/admin/rider-fees", label: "Unpaid Rider Fees", icon: HandCoins, group: "Money" },
    { href: "/admin/refunds", label: "Refunds", icon: RotateCcw, group: "Money" },
    { href: "/admin/analytics", label: "Reports", icon: BarChart3, group: "Platform" },
    { href: "/admin/security", label: "Security Centre", icon: Shield, group: "Platform" },
    { href: "/admin/logs", label: "System Settings", icon: Settings, group: "Platform" },
  ],
};

export const MARKETING_NAV = [
  { href: "/", label: "Home" },
  { href: "/explore", label: "Explore Food", target: "/customer/explore" },
  { href: "/login", label: "My Orders", target: "/customer/orders" },
  { href: "/login", label: "Pre-Orders", target: "/customer/pre-orders" },
  { href: "/login", label: "Wallet", target: "/customer/wallet" },
  { href: "/login", label: "Track Order", target: "/customer/track" },
  { href: "/login", label: "Profile", target: "/customer/profile" },
];

export const WORKSPACE_META: Record<
  Role,
  { workspace: string; account: string; subtitle: string; crumb: string }
> = {
  customer: {
    workspace: "Customer workspace",
    account: "Student account",
    subtitle: "Good food. Right on campus.",
    crumb: "Customer",
  },
  courier: {
    workspace: "Rider workspace",
    account: "Approved rider",
    subtitle: "Good food. Right on campus.",
    crumb: "Rider",
  },
  cafeteria: {
    workspace: "Cafeteria workspace",
    account: "Approved cafeteria",
    subtitle: "Canteen operator workspace",
    crumb: "Cafeteria",
  },
  admin: {
    workspace: "Admin workspace",
    account: "Authorised administrator",
    subtitle: "Campus operations · authorised access",
    crumb: "Admin",
  },
};
