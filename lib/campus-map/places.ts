/**
 * Places on the illustrated campus map (/customer/map).
 *
 * The base map is an illustration of the campus (public/images/campus-map/campus-illustrated.webp,
 * 3700 × 2300) drawn from the geometry of the university's own campus map: every road, lawn,
 * ground and building footprint is traced from that map, then redrawn in one style. The artwork
 * has no text; names are rendered by React. Names are the ones written on the original map.
 *
 * Positions are given in px on the original campus map (2000 × 1414, so they can be checked
 * against it) and converted to fractions (0–1) of the artwork, so labels stay on their buildings
 * at any zoom, window size or orientation.
 *
 * Only map art lives here. Canteen details (name in the app, hours, open now, queue) come from the
 * existing vendors API through `vendorId`, so nothing about a canteen is duplicated.
 * Where each sticker and photo came from: docs/campus-map-assets.md.
 *
 * This is the normal campus map only. Live order tracking (components/orders/CampusRoute.tsx)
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

function canteen(id: string, name: string, vendorId: string, px: number, py: number): CampusPlace {
  return {
    id,
    name,
    category: "canteen",
    ...at(px, py),
    photo: `${PHOTOS}${id}.webp`,
    vendorId,
    interactive: true,
  };
}

function building(id: string, name: string, px: number, py: number): CampusPlace {
  return { id, name, category: "building", ...at(px, py), photo: `${PHOTOS}${id}.webp`, interactive: true };
}

function hostel(id: string, name: string, px: number, py: number): CampusPlace {
  return { id, name, category: "hostel", ...at(px, py), interactive: false };
}

export const CAMPUS_PLACES: CampusPlace[] = [
  // Canteens: the ten canteens seeded by backend/demo_canteens.py, each on its spot on the map.
  canteen("open-canteen", "Open Canteen", "v_open", 1385, 828),
  canteen("rahula-canteen", "Rahula Canteen", "v_raahula", 1176, 642),
  canteen("kale-kade-canteen", "Kale Kade Canteen", "v_aluth", 1060, 858),
  canteen("gym-canteen", "Gym Canteen", "v_gym", 1101, 1056),
  canteen("sky-cafe", "Sky Cafe", "v_sky", 1302, 597),
  canteen("wala-canteen", "Wala Canteen", "v_walla", 1508, 606),
  canteen("suziko", "Suziko", "v_suziko", 1389, 996),
  canteen("green-canteen", "Green Canteen", "v_green", 1498, 1061),
  canteen("grind-cafe", "Grind Cafe", "v_grind", 1140, 857),
  canteen("hela-bojuna", "Hela Bojuna", "v_hela", 1464, 985),

  // University buildings and grounds.
  building("main-gate", "Main Gate", 1712, 815),
  building("applied-science", "Applied Science Building", 1257, 549),
  building("zoology", "Department of Zoology", 1398, 530),
  building("chemistry", "Department of Chemistry", 1546, 534),
  building("science-auditorium", "Science Auditorium", 1370, 583),
  building("botany", "Department of Botany", 1405, 628),
  building("ehala-wala", "Ehala Wala", 1583, 616),
  building("sumangala", "Sumangala Building", 1590, 705),
  building("wimaladharma", "Wimaladharma Building", 1168, 740),
  building("cultural-center", "Cultural Center", 1580, 836),
  building("torch", "Torch", 1630, 870),
  building("cgu", "Career Guidance Unit", 1168, 830),
  building("graduate-studies", "Faculty of Graduate Studies", 1180, 902),
  building("new-fmsc", "New FMSC Building", 1258, 906),
  building("fmsc", "Faculty of Management Studies and Commerce", 1401, 921),
  building("main-library", "Main Library", 1563, 986),
  building("administration", "Administrative Building", 1512, 1036),
  building("hadhawila", "Hadhawila", 1425, 1069),
  building("medical-centre", "Medical Centre", 884, 880),
  building("basha", "Bandaranayake Hall (BASHA)", 994, 970),
  building("upper-ground", "Upper Ground", 849, 1007),
  building("basketball-court", "Basketball Court", 967, 1044),
  building("volleyball-court", "Volleyball Court", 1015, 1047),
  building("tennis-court", "Tennis Court", 1047, 1045),
  building("swimming-pool", "Swimming Pool", 1027, 1119),

  // Hostels: landmarks only (green buildings in the artwork, not clickable).
  hostel("piyarathana-hostel", "Piyarathana Hostel", 503, 1056),
  hostel("soratha-hostel", "Soratha Girls Hostel", 1197, 1056),
  hostel("darmapala-hostel", "Darmapala Girls Hostel", 1190, 1126),
];

export const CATEGORY_COLOR: Record<PlaceCategory, string> = {
  canteen: "#F59E0B",
  building: "#3B82F6",
  hostel: "#22C55E",
};

/** Where "Open This Store" goes for a canteen: the existing store page filtered to it. */
export const storeHref = (vendorId: string) => `/customer/explore?canteen=${encodeURIComponent(vendorId)}`;
