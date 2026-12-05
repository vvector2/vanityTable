// Decision status shown in the UI. "filtered" listings never reach the UI.
export type ListingStatus = "new" | "accepted" | "rejected";

// Listing from docs/domain.md plus the stored status and dates.
export interface Listing {
  olx_id: string;
  title: string;
  price: number | null;
  location: string;
  url: string;
  photo_urls: string[];
  status: ListingStatus;
  is_active: boolean;
  first_seen_at: string;
}

// Saved search (docs/feature/SeachCriteria.Feature.md, section 4).
export interface SearchCriteria {
  keywords: string[];
  excludeKeywords: string[];
  priceMin: number | null;
  priceMax: number | null;
  location: { city: string; radiusKm: number | null } | null;
  description: string;
}

export interface Search {
  id: string;
  title: string;
  criteria: SearchCriteria;
  status: "active";
  imageUrl: string | null;
  counts: Record<ListingStatus, number>;
  createdAt: string;
}
