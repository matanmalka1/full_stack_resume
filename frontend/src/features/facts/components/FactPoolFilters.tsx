import { cx } from "@/ui/cx";
import { FilterChip } from "@/ui/FilterChip";
import { SearchInput } from "@/ui/Input";
import type { FactFilters } from "../model/factFilters";
import { factSourceLabel } from "../model/factLabels";

interface FactPoolFiltersProps {
  filters: FactFilters;
  onChange: (filters: FactFilters) => void;
  /* The knowledge files the pool holds, each with how many facts it has. */
  sources: { count: number; source: string }[];
  total: number;
}

/* The pool's two ways in: a phone stacks the search field over a sideways-scrolling row
   of chips; a wide screen sets them side by side. The
   chips are the knowledge files the pool holds - the one axis every fact has exactly one
   of, and the one the phone's list is grouped by. */
export const FactPoolFilters = ({ filters, onChange, sources, total }: FactPoolFiltersProps) => {
  const chips = [
    { count: total, label: "הכל", value: "all" },
    ...sources.map(({ count, source }) => ({ count, label: factSourceLabel(source), value: source })),
  ];

  return (
    <div className="flex flex-col gap-3.5 lg:flex-row lg:flex-wrap lg:items-center lg:gap-3">
      <div className="min-w-0 lg:flex-1 lg:basis-70">
        <label className="sr-only" htmlFor="fact-search">
          חיפוש עובדות
        </label>
        <SearchInput
          className="shadow-surface lg:shadow-none"
          id="fact-search"
          onChange={(event) => onChange({ ...filters, query: event.target.value })}
          placeholder="חיפוש עובדה, מיומנות או תפקיד"
          value={filters.query}
        />
      </div>

      {/* A phone's row runs to the screen's edges and scrolls sideways; a wide screen has
          room to wrap it beside the field. */}
      <div
        aria-label="סינון לפי תחום"
        className={cx(
          "flex gap-2",
          "cv-scroll-quiet max-lg:-mx-4 max-lg:overflow-x-auto max-lg:px-4 max-lg:py-0.5",
          "lg:flex-wrap",
        )}
        // A set of toggles under one name; there is no native grouping element for it.
        // oxlint-disable-next-line jsx-a11y/prefer-tag-over-role
        role="group"
      >
        {chips.map((chip) => (
          <FilterChip
            count={chip.count}
            key={chip.value}
            onClick={() => onChange({ ...filters, source: chip.value })}
            pressed={filters.source === chip.value}
          >
            {chip.label}
          </FilterChip>
        ))}
      </div>
    </div>
  );
};
