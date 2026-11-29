export type Role = "customer" | "courier" | "cafeteria" | "admin";
export type CustomerSubRole = "student" | "academic" | "non-academic";
export type VerificationStatus = "pending" | "approved" | "rejected";

export type User = {
  id: string;
  name: string;
  email: string;
  role: Role;
  campusId: string;
  customerSubRole?: CustomerSubRole;
  idNumber?: string;
  verificationStatus?: VerificationStatus;
  verificationDocUrl?: string;
  verificationDocName?: string;
  /** Cafeteria operators manage exactly one vendor. */
  vendorId?: string;
  status?: "active" | "suspended";
  phone?: string;
};

export type VerificationDocument = {
  name: string;
  url: string;
  kind: string;
  /** Set by the Flask API for stored files, e.g. "image/png" or "application/pdf". */
  contentType?: string;
};

export type VerificationApplication = {
  id: string;
  userId: string;
  name: string;
  email: string;
  role: Exclude<Role, "admin">;
  customerSubRole?: CustomerSubRole;
  idNumber?: string;
  extra?: string;
  documents: VerificationDocument[];
  verificationStatus: VerificationStatus;
  submittedAt: string;
};

export type SpiceLevel = "mild" | "medium" | "hot";
export type Fulfillment = "pickup" | "delivery";
export type PaymentMethod = "cash" | "card" | "wallet";

export type MenuItem = {
  id: string;
  name: string;
  slug: string;
  category: string;
  description: string;
  price: number;
  currency: "LKR";
  image: string;
  rating: number;
  reviewCount: number;
  prepMinutes: [number, number];
  deliveryFrom: number;
  stock: number;
  maxPerOrder: number;
  favourite: boolean;
  tags: string[];
  vendorId: string;
  allergens: string;
  available: boolean;
  /** Dietary labels the item meets, e.g. ["vegetarian", "nut_free"] (live API). */
  dietTags?: string[];
};

export type Vendor = {
  id: string;
  name: string;
  location: string;
  distanceKm: number;
  openNow: boolean;
  closesAt: string;
  /** Average cleanliness stars from customers' service ratings (live API). */
  cleanlinessRating?: number;
  cleanlinessCount?: number;
};

/** GET /vendors/:id/queue: walk-in line + online orders in the kitchen. */
export type VendorQueue = {
  vendorId: string;
  walkIn: number;
  activeOrders: number;
  queueLength: number;
  waitMinutes: number;
  /** Only for the customer who placed `orderId`. */
  ordersAhead?: number;
  orderWaitMinutes?: number;
};

export type Review = {
  id: string;
  itemId: string;
  author: string;
  rating: number;
  body: string;
  daysAgo: number;
  verified: boolean;
  userId?: string;
  createdAt?: string;
};

export type TimeSlot = {
  id: string;
  label: string;
  hint: string;
  available: boolean;
};

export type CartLine = {
  id: string;
  itemId: string;
  name: string;
  image: string;
  unitPrice: number;
  quantity: number;
  spice: SpiceLevel;
  notes: string;
  fulfillment: Fulfillment;
  slotId: string | null;
};

export type OrderStatus =
  | "placed"
  | "accepted"
  | "preparing"
  | "ready"
  | "out_for_delivery"
  | "delivered"
  | "cancelled";

export type Order = {
  id: string;
  customerName: string;
  items: { name: string; qty: number; price: number }[];
  total: number;
  status: OrderStatus;
  fulfillment: Fulfillment;
  payment: PaymentMethod;
  placedAt: string;
  pickupPoint?: string;
  customerId?: string;
  vendorId?: string;
  vendorName?: string;
  lines?: OrderLine[];
  deliveryFee?: number;
  destination?: string;
  /** Scheduled pickup / delivery time, e.g. "12:30". */
  slot?: string;
  /** ISO date (yyyy-mm-dd) when the order is scheduled for a later day. */
  scheduledFor?: string;
  preOrder?: boolean;
  notes?: string;
  courierId?: string;
  courierName?: string;
  jobId?: string;
  cancelReason?: string;
  paymentRef?: string;
  paymentStatus?: "paid" | "pending" | "refunded";
  createdAt?: string;
  timeline?: { status: OrderStatus; at: string; note?: string; by?: string }[];
  reviewed?: boolean;
  /** Number the counter calls out (per cafeteria per day). */
  pickupToken?: number;
  /** Delivery orders: 4-digit code the customer gives the rider. Only sent to the customer and admins. */
  handoverCode?: string;
  discount?: number;
  promoCode?: string;
  /** The customer's delivery / cleanliness rating, once given (one per order). */
  serviceRating?: ServiceRating;
};

export type ServiceRating = {
  deliveryRating?: number;
  cleanlinessRating?: number;
  comment?: string;
  createdAt?: string;
};

export type DietaryTag = { id: string; label: string; description: string };

export type DietPreferences = { dietTags: string[]; options: DietaryTag[] };

export type SavedAddress = {
  id: string;
  label: string;
  locationId?: string;
  destination: string;
  note: string;
  isDefault: boolean;
  createdAt?: string;
};

export type OrderLine = {
  itemId: string;
  name: string;
  qty: number;
  unitPrice: number;
  spice?: SpiceLevel;
  notes?: string;
  image?: string;
};

export type WalletTxn = {
  id: string;
  label: string;
  amount: number;
  type: "credit" | "debit";
  at: string;
  kind?: "topup" | "payment" | "refund" | "payout" | "earning" | "donation" | "withdrawal";
  ref?: string;
  createdAt?: string;
};

export type CourierJob = {
  id: string;
  from: string;
  to: string;
  payout: number;
  distanceM: number;
  items: number;
  status: "open" | "accepted" | "picked" | "delivered" | "cancelled";
  orderId?: string;
  courierId?: string;
  declinedBy?: string[];
  createdAt?: string;
  completedAt?: string;
  customerName?: string;
};

export type InventoryRow = {
  id: string;
  name: string;
  stock: number;
  price: number;
  available: boolean;
};

export type LedgerEntry = {
  id: string;
  ref: string;
  party: string;
  amount: number;
  type: "sale" | "payout" | "topup" | "refund" | "donation";
  at: string;
  createdAt?: string;
};

export type Stall = {
  id: string;
  name: string;
  faculty: string;
  cause: string;
  raised: number;
  goal: number;
  /** Last day it takes contributions (yyyy-mm-dd), if the admin set one. */
  endsOn?: string;
};

export type Notification = {
  id: string;
  title: string;
  body: string;
  at: string;
  read: boolean;
  userId?: string;
  role?: Role;
  href?: string;
  createdAt?: string;
  /** For role-wide broadcasts: users who have read it. */
  readBy?: string[];
  /** For role-wide broadcasts: users who removed it from their list (mock database only). */
  dismissedBy?: string[];
  /** The event, e.g. order_update or payout_approved. */
  type?: string;
  /** The group a user can switch off: orders, payments, payouts, ... */
  category?: string;
};

/** One on/off row under Notifications on a profile. */
export type NotificationPreference = {
  category: string;
  label: string;
  description: string;
  inApp: boolean;
  email: boolean;
  /** False when J Eats sends no emails for this category. */
  emailAvailable: boolean;
  /** Always on (account decisions). */
  locked: boolean;
};

export type MapPoint = {
  id: string;
  name: string;
  kind: "cafeteria" | "pickup";
  x: number;
  y: number;
};

/** A row of `campus_locations` from GET /api/locations (a MapPoint plus matching info). */
export type CampusLocation = MapPoint & {
  vendorId?: string;
  /** Words that map a typed place name (order destination, vendor name) to this pin. */
  aliases: string[];
  /** Listed on the customer Campus map page; the others are used for routes only. */
  showOnMap: boolean;
  /** Lower is checked first when matching a place name by alias. */
  matchPriority: number;
};

export type SystemLog = { id: string; level: "info" | "warn" | "ok" | "error"; msg: string; at: string; createdAt?: string };

export type PlatformSettings = {
  deliveryFee: number;
  riderPayout: number;
  cashCutoffHour: number;
  orderingOpen: boolean;
  maxActiveJobsPerRider: number;
  /** Timings the Flask API keeps (minutes). The browser demo has none of these. */
  acceptTimeoutMinutes?: number;
  jobAbandonMinutes?: number;
  preorderReminderMinutes?: number;
  deliveryTargetMinutes?: number;
  /** Read-only, from the API: "simulated" (no money moves) or "payhere" (real card payments). */
  paymentGateway?: "simulated" | "payhere";
};

export type Wallet = { userId: string; balance: number; txns: WalletTxn[] };
