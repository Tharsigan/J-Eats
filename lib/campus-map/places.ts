/**
 * Places on the illustrated campus map (/customer/map).
 *
 * The base map is an illustration of the campus (public/images/campus-map/campus-illustrated.webp,
 * 3700 × 2300) drawn from the geometry of the university's own campus map: every road, lawn,
 * ground and building footprint is traced from that map, then redrawn in one style. The artwork
 * has no text; names are rendered by React. Names are the ones written on the original map.
 *
 * The illustrated buildings in the artwork are the stickers from the Drive folder, drawn into it
 * at each building's footprint by tools/render-campus-map.py. Positions here are the centre of
 * each building's sticker, in px on the original campus map (2000 × 1414, so they can be checked
 * against it), converted to fractions (0–1) of the artwork, so names and click areas stay on
 * their buildings at any zoom, window size or orientation.
 *
 * Only map art lives here. Canteen details (name in the app, hours, open now, queue) come from the
 * existing vendors API through `vendorId`, so nothing about a canteen is duplicated.
 * Where each sticker and photo came from: docs/campus-map-assets.md.
 *
 * This is the normal campus map only. The tracking page map (components/tracking/TrackingMap.tsx)
 * still uses the campus_locations table and is not affected by this file.
 */

export const MAP_IMAGE = "/images/campus-map/campus-illustrated.webp";
export const MAP_WIDTH = 3700;
export const MAP_HEIGHT = 2300;

/** The window of the original campus map that the artwork covers (original px). */
const ORIGINAL_WINDOW = { x0: 360, y0: 330, x1: 1840, y1: 1250 };

export type PlaceCategory = "canteen" | "building" | "hostel";

export type CampusPlace = {
  id: string;
  /** Name as written on the original campus map. */
  name: string;
  category: PlaceCategory;
  /** Position on the map, 0–1 from the left edge. */
  x: number;
  /** Position on the map, 0–1 from the top edge. */
  y: number;
  /** Real photograph, cropped to 16:9. */
  photo?: string;
  /** Canteens: the vendor id the store page uses (/customer/explore?canteen=<id>). */
  vendorId?: string;
  /** Hostels are landmarks only; canteens and buildings open a panel. */
  interactive: boolean;
};

const PHOTOS = "/images/campus-map/photos/";

/** px on the original 2000 × 1414 campus map → fraction of the artwork. */
const at = (px: number, py: number) => ({
  x: (px - ORIGINAL_WINDOW.x0) / (ORIGINAL_WINDOW.x1 - ORIGINAL_WINDOW.x0),
  y: (py - ORIGINAL_WINDOW.y0) / (ORIGINAL_WINDOW.y1 - ORIGINAL_WINDOW.y0),
});

function canteen(id: string, name: string, vendorId: string, px: number, py: number, photoFile = id): CampusPlace {
  return {
    id,
    name,
    category: "canteen",
    ...at(px, py),
    photo: `${PHOTOS}${photoFile}.webp`,
    vendorId,
    interactive: true,
  };
}

function building(id: string, name: string, px: number, py: number): CampusPlace {
  return { id, name, category: "building", ...at(px, py), photo: `${PHOTOS}${id}.webp`, interactive: true };
}

/** A named place with no photo in Drive: its name is shown on the map, but it opens no panel. */
function landmark(id: string, name: string, px: number, py: number): CampusPlace {
  return { id, name, category: "building", ...at(px, py), interactive: false };
}

function hostel(id: string, name: string, px: number, py: number): CampusPlace {
  return { id, name, category: "hostel", ...at(px, py), interactive: false };
}

export const CAMPUS_PLACES: CampusPlace[] = [
  // Canteens: the ten canteens seeded by backend/demo_canteens.py, each on its spot on the map.
  canteen("open-canteen", "Open Canteen", "v_open", 1385, 821),
  canteen("rahula-canteen", "Rahula Canteen", "v_raahula", 1181, 644),
  canteen("kale-kade-canteen", "Kale Kade Canteen", "v_aluth", 1060, 852),
  canteen("gym-canteen", "Gym Canteen", "v_gym", 1100, 1047),
  canteen("sky-cafe", "Sky Cafe", "v_sky", 1302, 591),
  canteen("wala-canteen", "Wala Canteen", "v_walla", 1514, 596),
  // "-v2": new file names so browsers and image caches drop the old, swapped photos.
  canteen("suziko", "Suziko", "v_suziko", 1389, 990, "suziko-v2"),
  canteen("green-canteen", "Green Canteen", "v_green", 1498, 1053),
  canteen("grind-cafe", "Grind Cafe", "v_grind", 1140, 851),
  canteen("hela-bojuna", "Hela Bojuna", "v_hela", 1464, 985, "hela-bojuna-v2"),

  // University buildings and grounds.
  building("main-gate", "Main Gate", 1712, 809),
  building("applied-science", "Applied Science Building", 1266, 556),
  building("zoology", "Department of Zoology", 1495, 554),
  building("chemistry", "Department of Chemistry", 1546, 528),
  building("science-auditorium", "Science Auditorium", 1370, 578),
  building("botany", "Department of Botany", 1403, 641),
  building("ehala-wala", "Ehala Wala", 1583, 610),
  building("sumangala", "Sumangala Building", 1595, 690),
  building("wimaladharma", "Wimaladharma Building", 1168, 730),
  building("cultural-center", "Cultural Center", 1629, 843),
  building("torch", "Torch", 1630, 862),
  building("cgu", "Career Guidance Unit", 1158, 831),
  building("graduate-studies", "Faculty of Graduate Studies", 1180, 896),
  building("new-fmsc", "New FMSC Building", 1246, 889),
  building("fmsc", "Faculty of Management Studies and Commerce", 1392, 948),
  building("main-library", "Main Library", 1565, 957),
  building("administration", "Administrative Building", 1527, 1038),
  building("hadhawila", "Hadhawila", 1424, 1063),
  building("medical-centre", "Medical Centre", 884, 875),
  building("basha", "Bandaranayake Hall (BASHA)", 994, 970),
  building("upper-ground", "Upper Ground", 810, 1018),
  building("basketball-court", "Basketball Court", 964, 1054),
  building("volleyball-court", "Volleyball Court", 1012, 1052),
  building("tennis-court", "Tennis Court", 1054, 1052),
  building("swimming-pool", "Swimming Pool", 1027, 1123),
  building("campus-ground", "Sri Jayewardenepura Campus Ground", 650, 1020),

  // No photo in Drive, so name only (not clickable); their stickers are drawn by tools/make-campus-stickers.py.
  landmark("faculty-of-computing", "Faculty of Computing", 1495, 672),
  landmark("gymnasium", "Gymnasium", 1098, 1104),

  // Hostels: landmarks only (green buildings in the artwork, not clickable).
  hostel("piyarathana-hostel", "Piyarathana Hostel", 503, 1056),
  hostel("soratha-hostel", "Soratha Girls Hostel", 1197, 1056),
  hostel("darmapala-hostel", "Darmapala Girls Hostel", 1190, 1126),
];

/** The real photo of a canteen, by J-Eats vendor id (undefined when Drive has none). */
export function canteenPhoto(vendorId: string): string | undefined {
  return CAMPUS_PLACES.find((p) => p.category === "canteen" && p.vendorId === vendorId)?.photo;
}

export const CATEGORY_COLOR: Record<PlaceCategory, string> = {
  canteen: "#F59E0B",
  building: "#3B82F6",
  hostel: "#22C55E",
};

/** Where "Open This Store" goes for a canteen: the existing store page filtered to it. */
export const storeHref = (vendorId: string) => `/customer/explore?canteen=${encodeURIComponent(vendorId)}`;

/** The map place of a J-Eats canteen, by vendor id. */
export function placeForVendor(vendorId?: string | null): CampusPlace | undefined {
  if (!vendorId) return undefined;
  return CAMPUS_PLACES.find((p) => p.category === "canteen" && p.vendorId === vendorId);
}

const norm = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();

/**
 * The map place a free-text place name refers to (a rider job's pickup or drop-off, e.g.
 * "Main Library" or "Main Library, ground floor"), or undefined when none matches clearly.
 */
export function placeForName(text?: string | null): CampusPlace | undefined {
  if (!text) return undefined;
  const t = norm(text);
  if (!t) return undefined;
  const exact = CAMPUS_PLACES.find((p) => norm(p.name) === t);
  if (exact) return exact;
  // The longest place name contained in the text ("Main Library, 2nd floor" -> Main Library).
  const contained = CAMPUS_PLACES.filter((p) => t.includes(norm(p.name))).sort((a, b) => b.name.length - a.name.length)[0];
  if (contained) return contained;
  // A distinctive word of one place only ("Library steps" -> Main Library, "FMSC lobby" -> FMSC).
  const words = new Set(t.split(" "));
  const hits = CAMPUS_PLACES.filter((p) => norm(p.name).split(" ").some((w) => w.length >= 4 && !GENERIC_WORDS.has(w) && words.has(w)));
  return hits.length === 1 ? hits[0] : undefined;
}

const GENERIC_WORDS = new Set([
  "main", "canteen", "cafe", "building", "department", "faculty", "studies", "court", "hall", "hostel", "girls",
  "centre", "center", "ground", "campus", "upper", "science", "and", "the",
  // Two buildings are called FMSC (the faculty and the new building): never guess between them.
  "fmsc",
]);
