import { CAMPUS_LOCATIONS } from "../mock-data/campus";
import type { CampusLocation } from "../types";
import { delay } from "../utils";
import { apiFetch, isLive } from "./client";

/**
 * Campus map pins (cafeterias and pickup points), in map order.
 * Live: GET /api/locations (the campus_locations table). Mock: the demo copy.
 * Uses the "menu" live feature, so it goes live together with menu and vendors.
 */
export async function listLocations(kind?: CampusLocation["kind"]): Promise<CampusLocation[]> {
  if (!isLive("menu")) {
    await delay(60);
    return CAMPUS_LOCATIONS.filter((p) => !kind || p.kind === kind);
  }
  return apiFetch(`/locations${kind ? `?kind=${kind}` : ""}`);
}

/** Locations change rarely: refresh every 5 minutes instead of the usual 15 s. */
export const LOCATIONS_POLL_MS = 300_000;
