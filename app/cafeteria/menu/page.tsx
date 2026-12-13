"use client";

import { PageIntro } from "@/components/layout/PageIntro";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { PillTabs } from "@/components/ui/Panel";
import { SafeImage } from "@/components/ui/SafeImage";
import { StatCard } from "@/components/ui/StatCard";
import { Boxes, EyeOff, History, Image as ImageIcon, Leaf, PackageX, Pencil, Plus, Search, UtensilsCrossed, X } from "lucide-react";
import { ImageUploadField } from "@/components/ui/ImageUploadField";
import { checkImageFile, IMAGE_ACCEPT, imageFileToDataUrl } from "@/lib/image";
import { createMenuItem, deleteMenuItem, listMyMenu, listStockHistory, lowStockAt, patchInventory, type NewMenuItem } from "@/lib/api/cafeteria";
import { isLive } from "@/lib/api/client";
import { listDietaryTags } from "@/lib/api/customer";
import { useAction, useApi } from "@/lib/hooks/useApi";
import type { DietaryTag, MenuItem } from "@/lib/types";
import { formatRs, timeAgo } from "@/lib/utils";
import { useEffect, useRef, useState } from "react";

const CATEGORIES = [
  "Rice & Curry", "Kottu", "South Indian", "Buns", "Student pick", "Quick bite", "Snacks", "Breakfast", "Drinks", "Desserts",
  "Burgers", "Pizza", "Cool down",
];
const EMPTY: NewMenuItem = {
  name: "",
  category: "Snacks",
  description: "",
  price: 450,
  stock: 20,
  maxPerOrder: 5,
  image: "",
  prepMin: 10,
  prepMax: 15,
  dietTags: [],
};

/** Toggle buttons for the dietary labels customers filter and get checkout warnings on. */
function DietTagPicker({ options, value, onChange }: { options: DietaryTag[]; value: string[]; onChange: (next: string[]) => void }) {
  return (
    <div className="flex flex-wrap gap-2">
      {options.map((t) => (
        <Button
          key={t.id}
          type="button"
          size="sm"
          variant={value.includes(t.id) ? "soft" : "outline"}
          title={t.description}
          aria-pressed={value.includes(t.id)}
          onClick={() => onChange(value.includes(t.id) ? value.filter((v) => v !== t.id) : [...value, t.id])}
        >
          {t.label}
        </Button>
      ))}
    </div>
  );
}

const REASON_LABEL: Record<string, string> = {
  sale: "Sold",
  cancel: "Order cancelled, back in stock",
  restock: "Restocked",
  adjustment: "Adjusted by hand",
  opening: "Morning opening stock",
  waste: "Thrown away (waste)",
};

/** The last stock changes of one item: sales, restocks, waste and cancellations. */
function StockHistory({ itemId }: { itemId: string }) {
  const { data, loading, error } = useApi(() => listStockHistory(itemId, 15), [itemId]);
  if (!isLive("cafeteria")) return <p className="text-sm text-muted">Stock history needs the J Eats server (the browser demo keeps none).</p>;
  if (loading && !data) return <p className="text-sm text-muted">Loading stock history…</p>;
  if (error) return <p className="text-sm text-danger">{error}</p>;
  if (!data?.length) return <p className="text-sm text-muted">No stock changes yet.</p>;
  return (
    <ul className="space-y-1 text-sm">
      {data.map((m) => (
        <li key={m.id} className="flex flex-wrap justify-between gap-2">
          <span>
            <span className={m.change < 0 ? "font-semibold text-danger" : "font-semibold text-brand"}>
              {m.change > 0 ? "+" : ""}
              {m.change}
            </span>{" "}
            · {REASON_LABEL[m.reason] ?? m.reason.replaceAll("_", " ")}
            {m.orderId ? ` · ${m.orderId}` : ""}
            {m.actorName ? ` · ${m.actorName}` : ""}
          </span>
          <span className="text-muted">
            {m.stockAfter} left · {timeAgo(m.at)}
          </span>
        </li>
      ))}
    </ul>
  );
}

type Draft = {
  name: string;
  category: string;
  description: string;
  price: string;
  maxPerOrder: string;
  prepMin: string;
  prepMax: string;
  allergens: string;
  lowStockThreshold: string;
  dailyOpeningStock: string;
};

function draftOf(item: MenuItem): Draft {
  return {
    name: item.name,
    category: item.category,
    description: item.description ?? "",
    price: String(item.price),
    maxPerOrder: String(item.maxPerOrder ?? 5),
    prepMin: String(item.prepMinutes?.[0] ?? 10),
    prepMax: String(item.prepMinutes?.[1] ?? 15),
    allergens: item.allergens ?? "",
    lowStockThreshold: String(lowStockAt(item)),
    dailyOpeningStock: item.dailyOpeningStock == null ? "" : String(item.dailyOpeningStock),
  };
}

/** Everything about a menu item that customers see on its card, plus the kitchen's stock settings. */
function EditDetails({ item, onDone }: { item: MenuItem; onDone: () => void }) {
  const [d, setD] = useState<Draft>(() => draftOf(item));
  const { busy, error, run } = useAction();
  const f = (k: keyof Draft) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
    setD((x) => ({ ...x, [k]: e.target.value }));
  const categories = CATEGORIES.includes(item.category) ? CATEGORIES : [item.category, ...CATEGORIES];

  async function save() {
    const prepMin = Number(d.prepMin);
    const prepMax = Math.max(prepMin, Number(d.prepMax));
    const patch: Partial<MenuItem> = {
      name: d.name.trim(),
      category: d.category,
      description: d.description.trim(),
      price: Number(d.price),
      maxPerOrder: Number(d.maxPerOrder),
      prepMinutes: [prepMin, prepMax],
      allergens: d.allergens.trim(),
      lowStockThreshold: Number(d.lowStockThreshold),
      dailyOpeningStock: d.dailyOpeningStock.trim() === "" ? null : Number(d.dailyOpeningStock),
    };
    if (!patch.name) throw new Error("Give the item a name.");
    if (!(Number(patch.price) > 0)) throw new Error("Price must be greater than zero.");
    if (!(prepMin >= 1)) throw new Error("Prep time must be at least 1 minute.");
    return patchInventory(item.id, patch);
  }

  return (
    <form
      className="grid w-full gap-3 border-t border-border pt-3 sm:grid-cols-2"
      onSubmit={(e) => {
        e.preventDefault();
        void run("save", save).then((r) => r && onDone());
      }}
    >
      <p className="text-sm font-semibold sm:col-span-2">Edit {item.name}</p>
      <label className="text-sm font-semibold">
        Name
        <input className="field mt-1" required maxLength={120} value={d.name} onChange={f("name")} />
      </label>
      <label className="text-sm font-semibold">
        Category
        <select className="field mt-1" value={d.category} onChange={f("category")}>
          {categories.map((c) => (
            <option key={c}>{c}</option>
          ))}
        </select>
      </label>
      <label className="text-sm font-semibold sm:col-span-2">
        Description
        <textarea className="field mt-1 min-h-20" value={d.description} onChange={f("description")} />
      </label>
      <label className="text-sm font-semibold">
        Price (Rs.)
        <input className="field mt-1" type="number" min={1} required value={d.price} onChange={f("price")} />
      </label>
      <label className="text-sm font-semibold">
        Max per order
        <input className="field mt-1" type="number" min={1} required value={d.maxPerOrder} onChange={f("maxPerOrder")} />
      </label>
      <label className="text-sm font-semibold">
        Prep time (min–max minutes)
        <span className="mt-1 flex gap-2">
          <input className="field" type="number" min={1} required aria-label="Shortest prep time" value={d.prepMin} onChange={f("prepMin")} />
          <input className="field" type="number" min={1} required aria-label="Longest prep time" value={d.prepMax} onChange={f("prepMax")} />
        </span>
      </label>
      <label className="text-sm font-semibold">
        Allergens
        <input className="field mt-1" maxLength={255} placeholder="e.g. Contains egg and gluten" value={d.allergens} onChange={f("allergens")} />
      </label>
      <label className="text-sm font-semibold">
        Low-stock alert at
        <input className="field mt-1" type="number" min={0} required value={d.lowStockThreshold} onChange={f("lowStockThreshold")} />
        <span className="mt-1 block text-xs font-normal text-muted">You&apos;re warned when stock falls to this many portions.</span>
      </label>
      <label className="text-sm font-semibold">
        Morning opening stock
        <input className="field mt-1" type="number" min={0} placeholder="None" value={d.dailyOpeningStock} onChange={f("dailyOpeningStock")} />
        <span className="mt-1 block text-xs font-normal text-muted">Stock resets to this every morning, from tomorrow. Leave empty to restock by hand.</span>
      </label>
      {error && <p className="note-danger rounded-xl px-3 py-2 text-sm sm:col-span-2">{error}</p>}
      <div className="flex gap-2 sm:col-span-2">
        <Button size="sm" type="submit" disabled={busy === "save"}>
          {busy === "save" ? "Saving…" : "Save changes"}
        </Button>
        <Button size="sm" type="button" variant="ghost" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

type Panel = "edit" | "diet" | "history" | null;

function Row({ item, dietOptions, onError }: { item: MenuItem; dietOptions: DietaryTag[]; onError: (msg: string) => void }) {
  const [priceDraft, setPriceDraft] = useState<string | null>(null);
  const price = priceDraft ?? String(item.price);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [panel, setPanel] = useState<Panel>(null);
  const [dietDraft, setDietDraft] = useState<string[]>([]);
  const labels = (item.dietTags ?? []).map((id) => dietOptions.find((o) => o.id === id)?.label ?? id);
  const photo = useRef<HTMLInputElement>(null);
  const { busy, run, error, setError } = useAction();
  const low = lowStockAt(item);

  async function changePhoto(file: File | undefined) {
    if (photo.current) photo.current.value = "";
    if (!file) return;
    const problem = checkImageFile(file);
    if (problem) {
      setError(problem);
      return;
    }
    await run("photo", async () => patchInventory(item.id, { image: await imageFileToDataUrl(file) }));
  }
  useEffect(() => {
    if (error) onError(error);
  }, [error, onError]);

  const set = (patch: Partial<MenuItem> & { stockReason?: "waste" }, key: string) => run(key, () => patchInventory(item.id, patch));
  const toggle = (p: Exclude<Panel, null>) => {
    if (p === "diet" && panel !== "diet") setDietDraft(item.dietTags ?? []);
    setPanel(panel === p ? null : p);
  };

  function savePrice() {
    const n = Number(price);
    if (priceDraft === null || n === item.price) return setPriceDraft(null);
    if (!(n > 0)) {
      setError("Price must be greater than zero.");
      return setPriceDraft(null);
    }
    void set({ price: n }, "price").then(() => setPriceDraft(null));
  }

  return (
    <Card className={`space-y-3 ${!item.available ? "opacity-90" : ""}`}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 items-center gap-4">
          <div className="relative h-20 w-20 shrink-0 overflow-hidden rounded-xl bg-surface-2">
            <SafeImage src={item.image} alt="" fill sizes="80px" className={`object-cover ${!item.available ? "grayscale-[60%]" : ""}`} />
          </div>
          <div className="min-w-0">
            <p className="flex flex-wrap items-center gap-2 font-display text-base font-bold">
              {item.name}
              <Badge tone={item.available ? "soft" : "muted"} dot>
                {item.available ? "On the menu" : item.autoHidden ? "Hidden while sold out" : "Hidden"}
              </Badge>
            </p>
            <p className="text-sm text-muted">
              {item.category} · {formatRs(item.price)} · {item.available ? "on the menu" : item.autoHidden ? "hidden while sold out" : "hidden"}
              {" · "}
              {item.prepMinutes?.[0]}–{item.prepMinutes?.[1]} min · max {item.maxPerOrder} per order
            </p>
            <p className="mt-1 flex flex-wrap gap-1.5">
              {item.stock === 0 && <Badge tone="danger">Sold out</Badge>}
              {item.stock > 0 && item.stock <= low && <Badge tone="warn">Low stock</Badge>}
              {item.dailyOpeningStock != null && <Badge tone="muted">Resets to {item.dailyOpeningStock} each morning</Badge>}
              <span className="text-xs text-muted">{labels.length ? labels.join(" · ") : "No dietary labels yet"}</span>
            </p>
          </div>
        </div>
        <label className="flex items-center gap-2 whitespace-nowrap text-xs text-muted">
          Price Rs.
          <input
            className="field h-9"
            style={{ width: "6.5rem" }}
            type="number"
            min={1}
            value={price}
            aria-label={`Price of ${item.name}`}
            onChange={(e) => setPriceDraft(e.target.value)}
            onBlur={savePrice}
            onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
          />
        </label>
      </div>
      <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3">
        <span className="mr-1 text-xs font-semibold uppercase tracking-[0.08em] text-subtle">Stock</span>
        <span
          className={`inline-flex items-center gap-1 rounded-full border p-0.5 ${item.stock === 0 ? "border-danger/40 bg-danger-soft" : item.stock <= low ? "border-warn/40 bg-warn-soft" : "border-border bg-surface"}`}
          role="group"
          aria-label={`Stock of ${item.name}`}
        >
          <Button variant="ghost" size="sm" aria-label="One less in stock" disabled={!!busy || item.stock === 0} onClick={() => void set({ stock: item.stock - 1 }, "stock")}>
            −
          </Button>
          <span className={`num min-w-12 text-center font-display text-base font-bold ${item.stock === 0 ? "text-danger" : item.stock <= low ? "text-warn" : ""}`} title="Portions in stock">
            {item.stock}
          </span>
          <Button variant="ghost" size="sm" aria-label="One more in stock" disabled={!!busy} onClick={() => void set({ stock: item.stock + 1 }, "stock")}>
            +
          </Button>
          <Button variant="ghost" size="sm" disabled={!!busy} onClick={() => void set({ stock: item.stock + 10 }, "stock")}>
            +10
          </Button>
        </span>
        <Button
          variant="outline"
          size="sm"
          disabled={!!busy || item.stock === 0}
          title="One portion thrown away (counted as waste in your analytics)"
          onClick={() => void set({ stock: item.stock - 1, stockReason: "waste" }, "stock")}
        >
          Waste 1
        </Button>
        <Button size="sm" variant={item.available ? "soft" : "primary"} disabled={!!busy} onClick={() => void set({ available: !item.available }, "avail")}>
          {item.available ? "Hide from menu" : "Show on menu"}
        </Button>
        <span className="hidden flex-1 sm:block" />
        <Button size="sm" variant={panel === "edit" ? "soft" : "outline"} onClick={() => toggle("edit")}>
          <Pencil aria-hidden className="h-3.5 w-3.5" /> Edit details
        </Button>
        <input
          ref={photo}
          type="file"
          accept={IMAGE_ACCEPT}
          className="hidden"
          aria-label={`New photo for ${item.name}`}
          onChange={(e) => void changePhoto(e.target.files?.[0])}
        />
        <Button size="sm" variant="outline" disabled={!!busy} onClick={() => photo.current?.click()}>
          <ImageIcon aria-hidden className="h-3.5 w-3.5" /> {busy === "photo" ? "Uploading…" : "Photo"}
        </Button>
        <Button size="sm" variant={panel === "diet" ? "soft" : "outline"} title="Dietary labels" onClick={() => toggle("diet")}>
          <Leaf aria-hidden className="h-3.5 w-3.5" /> Diet labels
        </Button>
        <Button size="sm" variant={panel === "history" ? "soft" : "outline"} onClick={() => toggle("history")}>
          <History aria-hidden className="h-3.5 w-3.5" /> Stock history
        </Button>
        {confirmDelete ? (
          <>
            <Button size="sm" variant="danger" disabled={busy === "del"} onClick={() => void run("del", () => deleteMenuItem(item.id))}>
              Delete for good
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setConfirmDelete(false)}>
              Keep
            </Button>
          </>
        ) : (
          <Button size="sm" variant="ghost" className="text-danger" onClick={() => setConfirmDelete(true)}>
            Remove
          </Button>
        )}
      </div>
      {panel === "edit" && <EditDetails item={item} onDone={() => setPanel(null)} />}
      {panel === "diet" && (
        <div className="w-full space-y-2 border-t border-border pt-3">
          <p className="text-sm font-semibold">Dietary labels for {item.name}</p>
          <DietTagPicker options={dietOptions} value={dietDraft} onChange={setDietDraft} />
          <Button
            size="sm"
            disabled={busy === "diet"}
            onClick={() => void run("diet", () => patchInventory(item.id, { dietTags: dietDraft })).then((r) => r && setPanel(null))}
          >
            {busy === "diet" ? "Saving…" : "Save labels"}
          </Button>
        </div>
      )}
      {panel === "history" && (
        <div className="w-full space-y-2 border-t border-border pt-3">
          <p className="text-sm font-semibold">Recent stock changes</p>
          <StockHistory itemId={item.id} />
        </div>
      )}
    </Card>
  );
}

type Filter = "all" | "low" | "out" | "hidden";

export default function MenuOpsPage() {
  const { data: rows, loading } = useApi(listMyMenu);
  const { data: dietOptions } = useApi(listDietaryTags);
  const [form, setForm] = useState<NewMenuItem>(EMPTY);
  const [showForm, setShowForm] = useState(false);
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  const { busy, error, message, run, setError } = useAction();

  const all = rows ?? [];
  const isLow = (r: MenuItem) => r.stock > 0 && r.stock <= lowStockAt(r);
  const FILTERS: { id: Filter; label: string; test: (r: MenuItem) => boolean }[] = [
    { id: "all", label: "All", test: () => true },
    { id: "low", label: "Low stock", test: isLow },
    { id: "out", label: "Sold out", test: (r) => r.stock === 0 },
    { id: "hidden", label: "Hidden", test: (r) => !r.available },
  ];
  const needle = q.trim().toLowerCase();
  const list = all
    .filter(FILTERS.find((f) => f.id === filter)!.test)
    .filter((r) => !needle || r.name.toLowerCase().includes(needle) || r.category.toLowerCase().includes(needle));
  const field = <K extends keyof NewMenuItem>(k: K, v: NewMenuItem[K]) => setForm((f) => ({ ...f, [k]: v }));

  async function create() {
    const item = await run("create", () => createMenuItem(form), (m) => `${m.name} added to your menu and is live on Explore Food.`);
    if (item) {
      setForm(EMPTY);
      setShowForm(false);
    }
  }

  return (
    <div className="space-y-4">
      <PageIntro
        crumb="Cafeteria / Menu Management & Inventory"
        title="Keep the board honest."
        subtitle="Changes publish instantly to the customer menu. Restock before the lunch rush."
      />
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard icon={UtensilsCrossed} tone="brand" label="Menu items" value={String(all.length)} hint={`${all.filter((r) => r.available).length} on the menu`} />
        <StatCard icon={Boxes} tone="info" label="Portions in stock" value={String(all.reduce((n, r) => n + r.stock, 0))} hint="Across every item" />
        <StatCard icon={PackageX} tone="warn" label="Low or sold out" value={String(all.filter((r) => r.stock <= lowStockAt(r)).length)} hint="At or below their alert" />
        <StatCard icon={EyeOff} label="Hidden" value={String(all.filter((r) => !r.available).length)} hint="Not shown to customers" />
      </div>
      <div className="panel flex flex-wrap items-center gap-3 p-3">
        <label className="relative min-w-0 flex-1 basis-56">
          <Search aria-hidden className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-subtle" />
          <input className="field !pl-9" placeholder="Search your menu" aria-label="Search your menu" value={q} onChange={(e) => setQ(e.target.value)} />
        </label>
        <PillTabs label="Menu filters" value={filter} onChange={setFilter} options={FILTERS.map((f) => ({ value: f.id, label: f.label, count: all.filter(f.test).length }))} />
        <Button onClick={() => setShowForm((v) => !v)}>
          {showForm ? <X aria-hidden className="h-4 w-4" /> : <Plus aria-hidden className="h-4 w-4" />}
          {showForm ? "Close form" : "Add menu item"}
        </Button>
      </div>
      {error && <p className="note-danger rounded-xl px-3 py-2 text-sm">{error}</p>}
      {message && <p className="note-ok rounded-xl px-3 py-2 text-sm">{message}</p>}
      {showForm && (
        <Card className="border-t-[3px] border-t-brand">
          <h2 className="flex items-center gap-2 text-lg font-bold"><Plus aria-hidden className="h-5 w-5 text-brand" />New menu item</h2>
          <form
            className="mt-4 grid gap-4 sm:grid-cols-2"
            onSubmit={(e) => {
              e.preventDefault();
              void create();
            }}
          >
            <label className="text-sm font-semibold">
              Name
              <input className="field mt-1" required value={form.name} onChange={(e) => field("name", e.target.value)} />
            </label>
            <label className="text-sm font-semibold">
              Category
              <select className="field mt-1" value={form.category} onChange={(e) => field("category", e.target.value)}>
                {CATEGORIES.map((c) => (
                  <option key={c}>{c}</option>
                ))}
              </select>
            </label>
            <label className="text-sm font-semibold sm:col-span-2">
              Description
              <input className="field mt-1" value={form.description} onChange={(e) => field("description", e.target.value)} />
            </label>
            <label className="text-sm font-semibold">
              Price (Rs.)
              <input className="field mt-1" type="number" min={1} value={form.price} onChange={(e) => field("price", Number(e.target.value))} />
            </label>
            <label className="text-sm font-semibold">
              Opening stock
              <input className="field mt-1" type="number" min={0} value={form.stock} onChange={(e) => field("stock", Number(e.target.value))} />
            </label>
            <label className="text-sm font-semibold">
              Max per order
              <input className="field mt-1" type="number" min={1} value={form.maxPerOrder} onChange={(e) => field("maxPerOrder", Number(e.target.value))} />
            </label>
            <label className="text-sm font-semibold">
              Prep time (min–max minutes)
              <span className="mt-1 flex gap-2">
                <input className="field" type="number" min={1} value={form.prepMin} onChange={(e) => field("prepMin", Number(e.target.value))} />
                <input className="field" type="number" min={1} value={form.prepMax} onChange={(e) => field("prepMax", Number(e.target.value))} />
              </span>
            </label>
            <div className="space-y-2 text-sm font-semibold sm:col-span-2">
              <p>Dietary labels</p>
              <DietTagPicker options={dietOptions ?? []} value={form.dietTags ?? []} onChange={(v) => field("dietTags", v)} />
              <p className="text-xs font-normal text-muted">Customers who set dietary preferences are warned at checkout when a meal doesn&apos;t match.</p>
            </div>
            <div className="sm:col-span-2">
              <ImageUploadField value={form.image ?? ""} onChange={(v) => field("image", v)} />
            </div>
            <div className="flex gap-2 sm:col-span-2">
              <Button type="submit" disabled={busy === "create"}>
                {busy === "create" ? "Saving…" : "Publish item"}
              </Button>
              <Button type="button" variant="ghost" onClick={() => setForm(EMPTY)}>
                Reset
              </Button>
            </div>
          </form>
        </Card>
      )}
      {loading && !rows && <Card className="text-sm text-muted">Loading menu…</Card>}
      {list.map((r) => (
        <Row key={r.id} item={r} dietOptions={dietOptions ?? []} onError={setError} />
      ))}
      {rows && rows.length === 0 && <Card className="text-sm text-muted">Your menu is empty. Add your first item above.</Card>}
      {rows && rows.length > 0 && list.length === 0 && <Card className="text-sm text-muted">No items match.</Card>}
    </div>
  );
}
