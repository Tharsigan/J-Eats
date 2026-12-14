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
  /** Customer -> Student only: a faculty code from lib/faculties.ts. Older student accounts may have none. */
  faculty?: string;
  idNumber?: string;
  verificationStatus?: VerificationStatus;
  /** Admin views only: false while the account has not confirmed its email address. */
  emailVerified?: boolean;
  verificationDocUrl?: string;
  verificationDocName?: string;
  /** Cafeteria operators manage exactly one vendor. */
  vendorId?: string;
  status?: "active" | "suspended";
  phone?: string;
  /** Profile picture: "/media/avatars/<file>" from the Flask API, or a data URL in the browser demo. */
  avatarUrl?: string;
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
  /** Customer -> Student only: a faculty code from lib/faculties.ts. */
  faculty?: string;
  idNumber?: string;
  extra?: string;
  documents: VerificationDocument[];
  verificationStatus: VerificationStatus;
  /** False until the applicant confirms their email; approval needs it. Missing means confirmed (demo data). */
  emailVerified?: boolean;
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
  /** Kitchen-only (Menu Management): the stock at or below which the item counts as low (default 3). */
  lowStockThreshold?: number;
  /** Kitchen-only: stock to reset to every morning, or null for none. */
  dailyOpeningStock?: number | null;
  /** Kitchen-only: hidden automatically because it sold out (it comes back when restocked). */
  autoHidden?: boolean;
};

export type Vendor = {
  id: string;
  name: string;
  location: string;
  distanceKm: number;
  /** Taking orders for today: the cafeteria's switch is on and it is before its closing time. */
  openNow: boolean;
  /** The cafeteria's own open/closed switch (live API). Pre-orders for later days need only this. */
  acceptingOrders?: boolean;
  /** Switch is on but today's closing time has passed (live API): pre-orders only. */
  closedForToday?: boolean;
  /** Switch is on but it is before today's opening time (live API). */
  notOpenYet?: boolean;
  /** Opening time, e.g. "6:00 AM" (6:00 AM unless the cafeteria changed it). */
  opensAt?: string;
  /** Closing time, never later than 8:00 PM. */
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
  /** The canteen the item comes from: a cart holds one canteen (lib/orderRules.ts). Older saved carts lack it. */
  vendorId?: string;
  vendorName?: string;
};

/** The people who may cancel an order. */
export type CancelRole = "customer" | "cafeteria" | "admin";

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
  /** From 11 Dec 2026: deliveryFee is the rider's, paid in cash at the door, and is not part of total. */
  riderFeeCash?: boolean;
  /** The delivery fee's parts, saved at checkout and never recalculated (migration 017). Absent on older orders. */
  feeBreakdown?: FeeBreakdown;
  destination?: string;
  /** Live tracking: the verified campus drop-off point chosen at checkout (real API only). */
  dropoff?: { locationId: string; lat: number; lng: number; note?: string | null } | null;
  /** Scheduled pickup / delivery time, e.g. "12:30". */
  slot?: string;
  /** ISO date (yyyy-mm-dd) when the order is scheduled for a later day. */
  scheduledFor?: string;
  preOrder?: boolean;
  /** Pre-orders (live API): ISO time from which the kitchen may start preparing. */
  prepFrom?: string;
  notes?: string;
  courierId?: string;
  courierName?: string;
  jobId?: string;
  cancelReason?: string;
  /** Who cancelled: the customer, the cafeteria, J Eats support (admin) or the system. */
  cancelledBy?: CancelRole | "system";
  paymentRef?: string;
  paymentStatus?: "paid" | "pending" | "refunded" | "part_refunded" | "refund_pending";
  createdAt?: string;
  /** Cash delivery: the food is paid at the cafeteria counter and verified there before delivery. */
  counterPayment?: CounterPayment;
  /** Where the cafeteria is (live API): pay-at-the-counter customers go there to pay for the food. */
  vendorLocation?: string;
  /** Every refund on this order, with where it came from and where it goes back. */
  refunds?: Refund[];
  /** What a cancel did with the money. */
  settlement?: CancelSettlement;
  /** While the customer may still cancel: what a cancel would do now. */
  cancelQuote?: CancelQuote;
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

export type CounterPayment = {
  /** expired: not verified by the deadline (the order was cancelled); cancelled: the order was cancelled first. */
  status: "awaiting" | "verified" | "rejected" | "expired" | "cancelled";
  amount: number;
  /** ISO time: the cafeteria must confirm the payment by then (DIRECT_PAY_LEAD_MINUTES before the slot). */
  payBy?: string;
  /** How many minutes before the slot that deadline is (live API). */
  verifyMinutes?: number;
  receipt?: string;
  verifiedAt?: string;
  note?: string;
};

export type Refund = {
  id: string;
  /** The payment refunded: online (card), wallet, or cash paid at the cafeteria counter. */
  source: "online" | "wallet" | "cafeteria_direct";
  destination: "wallet" | "card" | "cash";
  amount: number;
  status: "pending" | "completed" | "failed";
  /** Why: a cancellation, or a complaint an admin upheld against the cafeteria. */
  kind?: "cancellation" | "complaint";
  complaintId?: string;
  reference?: string;
  createdAt?: string;
  resolvedAt?: string;
  /** Admin list only. */
  orderId?: string;
  customerName?: string;
  paymentRef?: string;
  failureReason?: string;
};

export type CancelQuote = {
  stage: OrderStatus;
  fault: "customer" | "cafeteria" | "system";
  foodTotal: number;
  foodPaid: number;
  cafeteriaKept: number;
  customerRefund: number;
  riderCommitted: boolean;
  riderFee: number;
  riderPayer: "none" | "customer" | "cafeteria";
};

export type CancelSettlement = CancelQuote & { riderPaid: number; cancelledBy: string };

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
  /** The customer pays this job's fee to the rider in cash (orders from 11 Dec 2026). */
  cashFee?: boolean;
  /** The rider's unpaid-fee report on this job, if any. */
  feeClaim?: "open" | "approved" | "rejected";
  /** The food's price. The rider never collects it: it is paid online, from the wallet or at the counter. */
  foodAmount?: number;
  /** True once the food is paid (riders then collect only their fee). */
  foodPaid?: boolean;
  /** Paid to the rider because the order was cancelled after they accepted it. */
  compensation?: number;
  /** The rider's latest delivery-problem report on this job and the admin's answer. */
  problem?: { reason: DeliveryProblemReason; note?: string | null; status: DeliveryProblem["status"]; answer?: string | null } | null;
  /** Automatic assignment: the rider this open job is offered to right now (only shown to that rider and admins). */
  offeredTo?: string;
  /** When that offer ends and the job moves to the next rider. */
  offerExpiresAt?: string;
  /** Browser demo only (lib/demo/dispatch.ts): offers made so far and to whom. */
  offerCount?: number;
  offeredBefore?: string[];
  /** Browser demo only: when the rider accepted and collected the food (drives the simulated GPS). */
  acceptedAt?: string;
  pickedAt?: string;
  /** Open jobs, for a rider who already holds deliveries: the same canteen, a nearby one, or elsewhere. */
  batchHint?: "same_pickup" | "nearby_pickup" | "elsewhere";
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
  /** Read-only, from the API: "unavailable" (online payments off, the default), "simulated" (tests only) or "payhere". */
  paymentGateway?: "unavailable" | "simulated" | "payhere";
  /** Rider fee (11 Dec 2026): set by the J Eats admin; picks the fee column. */
  weatherMode?: WeatherMode;
  /** Rates admins can edit (migration 017); every change is recorded in the pricing history. */
  riderFees?: FeeRate[];
  /** The signed-in customer's rider fee right now, and its parts. */
  myRiderFee?: number;
  myRiderFeeParts?: FeeBreakdown;
};

export type WeatherMode = "normal" | "rainy";

export type FeeRate = { category: CustomerSubRole; label?: string; normal: number; rainy: number };

/** A delivery fee and its parts: final = normal + rainSurcharge. */
export type FeeBreakdown = {
  category: CustomerSubRole;
  weather: WeatherMode;
  normal: number;
  rainSurcharge: number;
  final: number;
};

/** One recorded change to a delivery fee rate or to the rain switch (GET /api/admin/pricing-changes). */
export type PricingChange = {
  id: number | string;
  changedAt: string;
  changedBy?: string | null;
  adminName?: string | null;
  field: "weather_mode" | "rate";
  category?: CustomerSubRole | null;
  column?: "normal" | "rainy" | null;
  oldValue?: string | null;
  newValue: string;
  note?: string | null;
};

export type DeliveryProblemReason = "no_answer" | "address" | "refused" | "other";

/** A rider's report that a delivery can't be completed (GET /api/admin/delivery-problems). Moves no money. */
export type DeliveryProblem = {
  id: string;
  orderId: string;
  jobId: string;
  courierId: string;
  courierName?: string | null;
  customerName?: string | null;
  destination?: string | null;
  orderStatus?: OrderStatus | null;
  reason: DeliveryProblemReason;
  note?: string | null;
  status: "open" | "resolved" | "cancelled";
  createdAt: string;
  resolvedAt?: string | null;
  resolveNote?: string | null;
};

export type Wallet = {
  userId: string;
  balance: number;
  txns: WalletTxn[];
  /** Rider fees this wallet guarantees for delivery orders (set aside, not spent). */
  riderFeeHeld?: number;
  /** balance - riderFeeHeld: what can be spent now. */
  available?: number;
};

/** A rider's report that a customer did not pay the cash fee (GET /api/admin/rider-fee-claims). */
export type RiderFeeClaim = {
  id: string;
  orderId: string;
  amount: number;
  status: "open" | "approved" | "rejected";
  note?: string;
  courierId: string;
  courierName?: string;
  customerId: string;
  customerName?: string;
  customerBalance?: number;
  createdAt?: string;
  resolvedAt?: string;
  resolveNote?: string;
  /** unpaid_cash: fee not paid at the door; cancellation: the rider's cancellation compensation. */
  origin?: "unpaid_cash" | "cancellation";
  payer?: "customer" | "cafeteria";
  payerVendorId?: string;
  feeBasis?: number;
  confirmedAt?: string;
  settledVia?: "cash" | "wallet" | "cafeteria";
  settleReference?: string;
  resolvedBy?: string;
  history?: { action: string; by?: string; amount: number; via?: string; reason?: string; from?: string; to: string; at?: string }[];
};

/** A cancel that owed a rider compensation (GET /api/admin/rider-compensations): 100% of the saved delivery fee. */
export type RiderCompensation = {
  orderId: string;
  cafeteriaId?: string;
  cafeteria?: string;
  riderId?: string;
  rider?: string;
  deliveryFee: number;
  compensation: number;
  payer: "cafeteria" | "customer";
  cancelledBy?: string;
  cafeteriaDebit: "debited" | "pending" | "settled in cash" | "not charged";
  riderCredit: "credited" | "pending" | "rejected";
  reason?: string;
  reference?: string;
  settleReference?: string;
  claimId?: string;
  at?: string;
  settledAt?: string;
};

export type ChargeTotals = { count: number; amount: number };
export type RiderFeeClaimSummary = Record<"cancellation" | "unpaid_cash",
  { pendingReview: ChargeTotals; outstanding: ChargeTotals; riderPaid: ChargeTotals; rejected: ChargeTotals }>;

// ---------------------------------------------------------------- Joe, the AI assistant (/api/ai)
/** GET /api/ai/status. noticeAccepted only when signed in. */
export type AssistantStatus = {
  enabled: boolean;
  languages: string[];
  betaLanguages: string[];
  noticeVersion: number;
  maxMessageChars: number;
  noticeAccepted?: boolean;
  /** Voice input (speech to text). Missing on an older API: no mic button. */
  voice?: { enabled: boolean; maxSeconds: number; languages: string[] };
};

/** Words heard in a voice recording. Never sent on its own: it goes into the message box. */
export type AssistantTranscript = {
  text: string;
  /** What the words are written in: "en", "ta" or "mixed". */
  language: "en" | "ta" | "mixed";
  requestedLanguage: "auto" | "en" | "ta";
};

export type AssistantConversationSummary = {
  id: string;
  title: string;
  lastMessageAt: string;
  language?: string | null;
};

/** Cards under a Joe answer. Every value is read from the database by the server, never written by the model. */
export type AssistantItemCard = {
  kind: "item";
  id: string;
  name: string;
  vendorId: string;
  vendorName: string;
  category: string;
  price: number;
  image: string;
  available: boolean;
  dietTags: string[];
  allergens: string;
  rating: number;
  href: string;
};
export type AssistantOrderCard = {
  kind: "order";
  id: string;
  vendorName: string;
  status: OrderStatus;
  total: number;
  fulfillment?: string;
  paymentStatus?: string;
  placedAt?: string;
  href: string;
};
export type AssistantVendorCard = {
  kind: "vendor";
  id: string;
  name: string;
  location?: string;
  openNow?: boolean;
  closesAt?: string;
  queueLength?: number;
  waitMinutes?: number;
  href?: string | null;
};
export type AssistantWalletCard = { kind: "wallet"; id: string; balance: number; href: string };
export type AssistantPaymentCard = {
  kind: "payment";
  id: string;
  purpose?: string;
  amount?: number;
  status?: string;
  createdAt?: string;
};
/** Joe 2.0: a line of a prepared order or cart, priced from the database. */
export type AssistantActionLine = {
  itemId: string;
  name: string;
  vendorId: string;
  vendorName?: string | null;
  image: string;
  unitPrice: number;
  quantity: number;
  spice: SpiceLevel;
  lineTotal: number;
  stock: number;
};
export type AssistantSlotOption = { id: string; label: string; available: boolean; hint?: string | null };
/** The quote the server stored for an action. Its fields depend on actionKind; every figure comes from the database. */
export type AssistantActionQuote = {
  missing: string[];
  problems: string[];
  ready: boolean;
  notes: string[];
  // place_order and add_to_cart
  lines?: AssistantActionLine[];
  vendorName?: string | null;
  subtotal?: number;
  riderFee?: number;
  payNow?: number;
  fulfillment?: Fulfillment | null;
  slot?: string | null;
  slotLabel?: string | null;
  date?: string;
  preOrder?: boolean;
  payment?: PaymentMethod | null;
  destination?: string | null;
  addressId?: string | null;
  dropLocationId?: string | null;
  walletBalance?: number;
  options?: {
    slots: AssistantSlotOption[];
    payments: PaymentMethod[];
    addresses: { id: string; label?: string | null; destination?: string | null }[];
    dropoffs: { id: string; name: string }[];
    /** Campus buildings and drop-off points the customer can choose ("place:<id>" or "drop:<id>"). */
    buildings?: { id: string; name: string; kind: string }[];
  };
  building?: string | null;
  usesCurrentLocation?: boolean;
  // complaint
  orderId?: string;
  orderStatus?: string;
  items?: string;
  category?: string;
  categoryLabel?: string;
  description?: string;
  categories?: { id: string; label: string }[];
  // job_action
  jobId?: string;
  action?: string;
  actionLabel?: string;
  from?: string | null;
  to?: string | null;
  distanceM?: number | null;
  cashFee?: number | null;
  status?: string;
  // order_step
  target?: string | null;
  targetLabel?: string | null;
};
export type AssistantActionResult = {
  message?: string;
  href?: string;
  orders?: { id: string; status: string; total: number }[];
  total?: number;
  checkout?: { provider: string; url: string; method: string; fields: Record<string, string> };
  payAtCafeteriaBy?: string;
  clientAction?: "add_to_cart";
  lines?: AssistantActionLine[];
  complaintId?: string;
  orderId?: string;
  orderStatus?: string;
  jobStatus?: string;
  status?: string;
};
export type AssistantActionKind = "place_order" | "add_to_cart" | "complaint" | "job_action" | "order_step";
/** Joe 2.0: something Joe prepared. Nothing happens until the user presses Confirm (POST /api/ai/actions/<id>/confirm). */
export type AssistantActionCard = {
  kind: "action";
  id: string;
  actionKind: AssistantActionKind;
  status: "proposed" | "running" | "succeeded" | "failed" | "cancelled" | "expired";
  title: string;
  quote: AssistantActionQuote;
  result: AssistantActionResult | null;
  expiresAt: string | null;
  editable: boolean;
};
export type AssistantStatsCard = {
  kind: "stats";
  id: string;
  title: string;
  range?: string | null;
  asOf: string;
  tiles: { label: string; value: string }[];
  lists: Record<string, string[]>;
};
export type AssistantJobsCard = {
  kind: "jobs";
  id: string;
  title: string;
  href: string;
  jobs: {
    id: string;
    orderId?: string | null;
    from?: string | null;
    to?: string | null;
    status?: string | null;
    distanceM?: number | null;
    cashFee?: number | null;
    items?: string | null;
    offeredToMe?: boolean;
  }[];
};
export type AssistantKitchenCard = {
  kind: "kitchen";
  id: string;
  title: string;
  href: string;
  orders: { id: string; status: OrderStatus; fulfillment: string; slot?: string | null; items: string }[];
};
export type AssistantCard =
  | AssistantItemCard
  | AssistantOrderCard
  | AssistantVendorCard
  | AssistantWalletCard
  | AssistantPaymentCard
  | AssistantActionCard
  | AssistantStatsCard
  | AssistantJobsCard
  | AssistantKitchenCard;

/** Joe the mascot's expressions (components/assistant/JoeMascot.tsx). */
export type JoeState =
  | "idle"
  | "welcome"
  | "thinking"
  | "talking"
  | "happy"
  | "celebrating"
  | "recommending"
  | "confused"
  | "error";

/** GET /api/ai/hint: the page-aware greeting and chips (no Gemini call). */
export type AssistantHint = { page: string | null; greeting: string; suggestions: string[] };
/** How an answer was made: gemini, router (no AI call), or fallback:<reason> (basic mode while Gemini is unavailable). */
export type AssistantMode = string;

export type AssistantAction = { label: string; href: string };
export type AssistantSource = { id: string; title: string; section: string };

/** POST /api/ai/conversations/<id>/messages */
export type AssistantReply = {
  messageId: string;
  conversationId: string;
  reply: string;
  status: "ok" | "blocked" | "error";
  language: string;
  cards: AssistantCard[];
  actions: AssistantAction[];
  suggestions: string[];
  sources: AssistantSource[];
  redacted: boolean;
  createdAt: string;
  mode?: AssistantMode;
};

export type AssistantMessage = {
  id: string;
  role: "user" | "model";
  text: string;
  status: "ok" | "blocked" | "error" | "pending";
  createdAt: string;
  clientMessageId?: string | null;
  replyTo?: string | null;
  language?: string;
  cards?: AssistantCard[];
  actions?: AssistantAction[];
  suggestions?: string[];
  sources?: AssistantSource[];
  redacted?: boolean;
  feedback?: "up" | "down" | null;
  mode?: AssistantMode;
};

/** GET /api/ai/conversations/<id> */
export type AssistantConversation = {
  id: string;
  title: string;
  lastMessageAt: string;
  messages: AssistantMessage[];
};

/** GET /api/admin/ai/usage */
export type AssistantUsage = {
  period: { from: string | null; to: string };
  enabled: boolean;
  adminEnabled: boolean;
  configured: boolean;
  model: string;
  messages: number;
  users: number;
  byStatus: Record<string, number>;
  errors: Record<string, number>;
  byRole: Record<string, number>;
  byLanguage: Record<string, number>;
  tokens: { input: number; output: number };
  costEstimate: { usd: number; priced: boolean };
  latencyMs: { p50: number; p95: number };
  tools: Record<string, number>;
  feedback: { up: number; down: number };
  today: { messages: number; tokens: number; messageCap: number; tokenCap: number };
  /** Joe 2.0: answers by mode (gemini, router, fallback:*), Gemini calls today, and confirmed actions. */
  byMode?: Record<string, number>;
  geminiCalls?: {
    callsToday: number;
    callsThisMinute: number;
    callsPerDayLimit: number;
    callsPerMinuteLimit: number;
    coolingDownSeconds: number;
  };
  actions?: Record<string, Record<string, number>>;
};
