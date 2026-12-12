import type {
  CampusLocation,
  CourierJob,
  InventoryRow,
  LedgerEntry,
  MapPoint,
  MenuItem,
  Order,
  Review,
  Stall,
  TimeSlot,
  User,
  Vendor,
  VerificationApplication,
  WalletTxn,
} from "../types";
import { CANTEEN_MENU, CANTEEN_USERS, CANTEEN_VENDORS } from "./canteens";

export const DEMO_USERS: User[] = [
  {
    id: "u_cus",
    name: "Mira Sen",
    email: "mira.demo@example.edu",
    role: "customer",
    campusId: "SJP-2024-441",
    customerSubRole: "student",
    idNumber: "SJP-2024-441",
    verificationStatus: "approved",
  },
  {
    id: "u_cus_ac",
    name: "Dr. Anika Fernando",
    email: "anika.staff@sjp.ac.lk",
    role: "customer",
    campusId: "AC-STAFF-118",
    customerSubRole: "academic",
    idNumber: "AC-STAFF-118",
    verificationStatus: "approved",
  },
  {
    id: "u_cus_na",
    name: "Ruwan Silva",
    email: "ruwan.ops@sjp.ac.lk",
    role: "customer",
    campusId: "NA-EMP-441",
    customerSubRole: "non-academic",
    idNumber: "NA-EMP-441",
    verificationStatus: "approved",
  },
  {
    id: "u_cus_pending",
    name: "Nimal Jay",
    email: "nimal.pending@sjp.ac.lk",
    role: "customer",
    campusId: "SJP-2025-902",
    customerSubRole: "student",
    idNumber: "SJP-2025-902",
    verificationStatus: "pending",
    verificationDocName: "student-id-card.pdf",
  },
  {
    id: "u_cou",
    name: "Ari Perera",
    email: "ari@sjp.ac.lk",
    role: "courier",
    campusId: "SJP-2023-118",
    idNumber: "SJP-2023-118",
    verificationStatus: "approved",
  },
  {
    id: "u_cou_2",
    name: "Dilan Wick",
    email: "dilan.rider@sjp.ac.lk",
    role: "courier",
    campusId: "SJP-2022-077",
    idNumber: "SJP-2022-077",
    verificationStatus: "approved",
  },
  {
    id: "u_cou_pending",
    name: "Kasun Dias",
    email: "kasun.rider@sjp.ac.lk",
    role: "courier",
    campusId: "199812345V",
    idNumber: "199812345V",
    verificationStatus: "pending",
    verificationDocName: "nic-front.jpg",
  },
  {
    id: "u_caf_pending",
    name: "Faculty Lawn Stall",
    email: "lawn.stall@sjp.ac.lk",
    role: "cafeteria",
    campusId: "OPS-LAWN-02",
    idNumber: "OPS-LAWN-02",
    verificationStatus: "pending",
    verificationDocName: "tender-approval.pdf",
  },
  ...CANTEEN_USERS,
  {
    id: "u_adm",
    name: "J Eats Admin",
    email: "admin@jeats.lk",
    role: "admin",
    campusId: "ADM-01",
    verificationStatus: "approved",
  },
];

export const PENDING_APPLICATIONS: VerificationApplication[] = [
  {
    id: "app_cus_pending",
    userId: "u_cus_pending",
    name: "Nimal Jay",
    email: "nimal.pending@sjp.ac.lk",
    role: "customer",
    customerSubRole: "student",
    idNumber: "SJP-2025-902",
    documents: [{ name: "student-id-card.pdf", url: "", kind: "University Student ID Card" }],
    verificationStatus: "pending",
    submittedAt: "2026-11-16T06:12:00.000Z",
  },
  {
    id: "app_rid_1",
    userId: "u_cou_pending",
    name: "Kasun Dias",
    email: "kasun.rider@sjp.ac.lk",
    role: "courier",
    idNumber: "199812345V",
    extra: "Bicycle",
    documents: [
      { name: "nic-front.jpg", url: "", kind: "NIC / Student ID" },
      { name: "driving-license.pdf", url: "", kind: "Driving License / Vehicle Proof" },
    ],
    verificationStatus: "pending",
    submittedAt: "2026-11-16T05:40:00.000Z",
  },
  {
    id: "app_caf_1",
    userId: "u_caf_pending",
    name: "Faculty Lawn Stall",
    email: "lawn.stall@sjp.ac.lk",
    role: "cafeteria",
    extra: "Owner: S. Perera",
    documents: [
      { name: "tender-approval.pdf", url: "", kind: "University Canteen Tender Approval Letter" },
      { name: "food-handling.pdf", url: "", kind: "Food Handling / Business Registration Certificate" },
    ],
    verificationStatus: "pending",
    submittedAt: "2026-11-15T11:20:00.000Z",
  },
  {
    id: "app_cus_ac",
    userId: "u_cus_ac_pending",
    name: "Prof. Meera de Silva",
    email: "meera.academic@sjp.ac.lk",
    role: "customer",
    customerSubRole: "academic",
    idNumber: "AC-STAFF-220",
    extra: "Faculty of Applied Sciences",
    documents: [{ name: "appointment-letter.pdf", url: "", kind: "Academic Staff ID / Appointment Letter" }],
    verificationStatus: "pending",
    submittedAt: "2026-11-15T09:05:00.000Z",
  },
];

export const VENDORS: Vendor[] = CANTEEN_VENDORS;

export const MENU: MenuItem[] = CANTEEN_MENU;

export const REVIEWS: Review[] = [
  {
    id: "r1",
    itemId: "m_open_chicken_rice",
    author: "Nethmi P.",
    rating: 5,
    body: "My go-to after morning lectures. The portions are generous and the devilled chicken is always so good!",
    daysAgo: 2,
    verified: true,
  },
  {
    id: "r2",
    itemId: "m_open_chicken_rice",
    author: "Kasun D.",
    rating: 4,
    body: "Tastes like home. Arrived warm at the faculty entrance, and the medium spice was just right.",
    daysAgo: 4,
    verified: true,
  },
];

export const TIME_SLOTS: TimeSlot[] = [
  { id: "s1", label: "11:30 AM", hint: "Pickup", available: true },
  { id: "s2", label: "12:00 PM", hint: "Pickup", available: true },
  { id: "s3", label: "12:30 PM", hint: "Pickup · 10 min prep", available: true },
  { id: "s4", label: "1:00 PM", hint: "Unavailable", available: false },
];

export const ORDERS: Order[] = [
  {
    id: "JE-1042",
    customerName: "Nethmi P.",
    items: [{ name: "Chicken Rice", qty: 1, price: 250 }],
    total: 250,
    status: "preparing",
    fulfillment: "pickup",
    payment: "wallet",
    placedAt: "Today · 12:08 PM",
    pickupPoint: "Open Canteen",
  },
  {
    id: "JE-1038",
    customerName: "Isuru M.",
    items: [{ name: "Chicken Kottu", qty: 2, price: 1300 }],
    total: 1400,
    status: "ready",
    fulfillment: "delivery",
    payment: "card",
    placedAt: "Today · 11:41 AM",
    pickupPoint: "Gate 2 · Faculty entrance",
  },
];

export const WALLET_TXNS: WalletTxn[] = [
  { id: "w1", label: "Top-up · Dialog", amount: 2000, type: "credit", at: "Today · 9:12 AM" },
  { id: "w2", label: "Chicken Rice", amount: 250, type: "debit", at: "Yesterday · 1:04 PM" },
  { id: "w3", label: "Courier payout", amount: 180, type: "credit", at: "Yesterday · 5:22 PM" },
];

export const JOBS: CourierJob[] = [
  {
    id: "job_1",
    from: "Green Cafe Canteen",
    to: "Faculty of Management",
    payout: 180,
    distanceM: 650,
    items: 2,
    status: "open",
  },
  {
    id: "job_2",
    from: "Open Canteen",
    to: "Hostel Block C",
    payout: 220,
    distanceM: 900,
    items: 1,
    status: "open",
  },
  {
    id: "job_3",
    from: "Open Canteen",
    to: "Library steps",
    payout: 150,
    distanceM: 420,
    items: 1,
    status: "accepted",
  },
];

export const INVENTORY: InventoryRow[] = MENU.map((m) => ({
  id: m.id,
  name: m.name,
  stock: m.stock,
  price: m.price,
  available: m.available,
}));

export const LEDGER: LedgerEntry[] = [
  { id: "l1", ref: "JE-1042", party: "Nethmi P.", amount: 250, type: "sale", at: "12:08 PM" },
  { id: "l2", ref: "TOP-441", party: "Wallet", amount: 2000, type: "topup", at: "9:12 AM" },
  { id: "l3", ref: "PAY-18", party: "Kasun D.", amount: 180, type: "payout", at: "Yesterday" },
  { id: "l4", ref: "JE-1031", party: "Isuru M.", amount: 380, type: "refund", at: "Yesterday" },
];

export const STALLS: Stall[] = [
  {
    id: "st1",
    name: "AIESEC Bake Sale",
    faculty: "Management",
    cause: "Leadership summit travel fund",
    raised: 42000,
    goal: 80000,
  },
  {
    id: "st2",
    name: "Science Union Kottu Night",
    faculty: "Applied Sciences",
    cause: "Lab equipment drive",
    raised: 18500,
    goal: 50000,
  },
];

export const MAP_POINTS: MapPoint[] = [
  { id: "p1", name: "Central Canteen", kind: "cafeteria", x: 38, y: 42 },
  { id: "p2", name: "Faculty Café", kind: "cafeteria", x: 68, y: 28 },
  { id: "p3", name: "Gate 2 pickup", kind: "pickup", x: 22, y: 70 },
  { id: "p4", name: "Library steps", kind: "pickup", x: 58, y: 62 },
  { id: "p5", name: "Hostel Block C", kind: "pickup", x: 82, y: 78 },
];

/** Mock-mode copy of the `campus_locations` rows (database/migrations/003_campus_locations.sql). */
export const CAMPUS_LOCATIONS: CampusLocation[] = [
  { ...MAP_POINTS[0], vendorId: "v_cc", aliases: [], showOnMap: true, matchPriority: 90 },
  { ...MAP_POINTS[1], vendorId: "v_fc", aliases: ["café", "cafe"], showOnMap: true, matchPriority: 40 },
  { ...MAP_POINTS[2], aliases: ["gate"], showOnMap: true, matchPriority: 20 },
  { ...MAP_POINTS[3], aliases: ["library"], showOnMap: true, matchPriority: 10 },
  { ...MAP_POINTS[4], aliases: ["hostel"], showOnMap: true, matchPriority: 30 },
  { id: "g2", name: "Gate 2 · Faculty entrance", kind: "pickup", x: 22, y: 70, aliases: [], showOnMap: false, matchPriority: 21 },
  { id: "lp", name: "Library pickup zone", kind: "pickup", x: 58, y: 62, aliases: [], showOnMap: false, matchPriority: 11 },
  { id: "fm", name: "Faculty of Management", kind: "pickup", x: 30, y: 24, aliases: ["management"], showOnMap: false, matchPriority: 50 },
  { id: "bl", name: "The Burger Lab", kind: "cafeteria", x: 52, y: 22, vendorId: "v_bl", aliases: ["burger"], showOnMap: false, matchPriority: 60 },
  { id: "ss", name: "Slice Society", kind: "cafeteria", x: 74, y: 50, vendorId: "v_ss", aliases: ["slice", "student centre"], showOnMap: false, matchPriority: 70 },
  { id: "gb", name: "Green Bowl Café", kind: "cafeteria", x: 20, y: 48, vendorId: "v_gb", aliases: ["green", "arts"], showOnMap: false, matchPriority: 80 },
];

export const PEAK_HOURS = [
  { hour: "08", value: 22 },
  { hour: "09", value: 38 },
  { hour: "10", value: 28 },
  { hour: "11", value: 64 },
  { hour: "12", value: 96 },
  { hour: "13", value: 88 },
  { hour: "14", value: 41 },
  { hour: "15", value: 33 },
  { hour: "16", value: 47 },
  { hour: "17", value: 29 },
];
