import type { SearchCriteria } from "./types";

const priceFormat = new Intl.NumberFormat("pl-PL", {
  style: "currency",
  currency: "PLN",
  maximumFractionDigits: 0,
});

const timeFormat = new Intl.DateTimeFormat("pl-PL", { hour: "2-digit", minute: "2-digit" });

export function formatPrice(price: number | null): string {
  return price == null ? "Cena do uzgodnienia" : priceFormat.format(price);
}

function startOfDay(date: Date): number {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();
}

// "dziś, 14:20", "wczoraj, 09:05", "3 dni temu".
export function formatWhen(iso: string): string {
  const date = new Date(iso);
  const days = Math.round((startOfDay(new Date()) - startOfDay(date)) / 86_400_000);
  if (days <= 0) return `dziś, ${timeFormat.format(date)}`;
  if (days === 1) return `wczoraj, ${timeFormat.format(date)}`;
  return `${days} dni temu`;
}

const amount = new Intl.NumberFormat("pl-PL", { maximumFractionDigits: 0 });

// Criteria fields the chips read; fields still missing in a chat answer may be absent.
type ChipCriteria = Partial<Pick<SearchCriteria, "keywords" | "priceMin" | "priceMax" | "location">>;

// "do 600 zł", "od 100 zł", "100–400 zł".
function priceChip({ priceMin, priceMax }: ChipCriteria): string | null {
  if (priceMin != null && priceMax != null) {
    return `${amount.format(priceMin)}–${amount.format(priceMax)} zł`;
  }
  if (priceMax != null) return `do ${amount.format(priceMax)} zł`;
  if (priceMin != null) return `od ${amount.format(priceMin)} zł`;
  return null;
}

// "Warszawa +30 km", or the city alone without a radius.
function locationChip({ location }: ChipCriteria): string | null {
  if (!location?.city) return null;
  return location.radiusKm ? `${location.city} +${location.radiusKm} km` : location.city;
}

// Keywords, price and location as short labels for the search card and the chat summary.
export function criteriaChips(criteria: ChipCriteria): string[] {
  return [...(criteria.keywords ?? []), priceChip(criteria), locationChip(criteria)].filter(
    (chip): chip is string => Boolean(chip),
  );
}
