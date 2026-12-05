import type { Search, SearchCriteria } from "../types";
import { apiClient } from "./client";

// Wire format of GET /searches (docs/feature/SeachCriteria.Feature.md, section 8, SearchDto).
// Counts use the API's "saved"; the UI keeps "accepted". `imageUrl` is the short-lived
// presigned URL of the search's reference image (docs/feature/AiSearch.Feature.md, section 5);
// searches created before AI Search have none.
interface SearchDto {
  id: string;
  title: string;
  criteria: Partial<SearchCriteria> & { keywords: string[] };
  status: "active";
  imageUrl?: string | null;
  counts: { new: number; saved: number; rejected: number };
  createdAt: string;
  updatedAt: string;
}

function toSearch(dto: SearchDto): Search {
  const { criteria, counts } = dto;
  return {
    id: dto.id,
    title: dto.title,
    criteria: {
      keywords: criteria.keywords,
      excludeKeywords: criteria.excludeKeywords ?? [],
      priceMin: criteria.priceMin ?? null,
      priceMax: criteria.priceMax ?? null,
      location: criteria.location ?? null,
      description: criteria.description ?? "",
    },
    status: dto.status,
    imageUrl: dto.imageUrl ?? null,
    counts: { new: counts.new, accepted: counts.saved, rejected: counts.rejected },
    createdAt: dto.createdAt,
  };
}

export async function fetchSearches(signal?: AbortSignal): Promise<Search[]> {
  const { data } = await apiClient.get<SearchDto[]>("/searches", { signal });
  return data.map(toSearch);
}

export interface NewSearch {
  title: string;
  criteria: Partial<SearchCriteria> & { keywords: string[] };
}

// POST /searches is multipart: the `search` part holds title and criteria as JSON, the
// `image` part the reference image (docs/feature/AiSearch.Feature.md, section 4).
export async function createSearch(search: NewSearch, image: File): Promise<Search> {
  const form = new FormData();
  form.append("search", new Blob([JSON.stringify(search)], { type: "application/json" }));
  form.append("image", image, image.name);
  const { data } = await apiClient.post<SearchDto>("/searches", form, { timeout: 60_000 });
  return toSearch(data);
}
