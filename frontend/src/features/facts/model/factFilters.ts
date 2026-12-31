import type { Fact } from "@/api/contracts";
import type { FactPoolEntry } from "./factPool";

/* The pool narrows two ways: the search field, and one knowledge file from the chip row. */
export interface FactFilters {
  query: string;
  source: string;
}

export const emptyFactFilters: FactFilters = {
  query: "",
  source: "all",
};

/* Everything a fact is found by, as one lowercased string: its meaning, every rendering,
   knowledge source and tags. */
const factSearchText = (fact: Fact): string =>
  [fact.meaning, ...Object.values(fact.renderings), fact.source, ...fact.tags].join(" ").toLocaleLowerCase();

export const filterFactEntries = (entries: FactPoolEntry[], filters: FactFilters): FactPoolEntry[] => {
  const query = filters.query.trim().toLocaleLowerCase();
  return entries.filter(
    ({ fact }) =>
      (query === "" || factSearchText(fact).includes(query)) &&
      (filters.source === "all" || fact.source === filters.source),
  );
};
