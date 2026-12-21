import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { documentPageCountQueryOptions } from "@/api/documents";

/* How long the saved version must stay put before its pages are counted. Each count
   launches a browser on the server, and autosave saves every pause in typing, so the
   count waits for the edits to settle rather than following each save. */
export const PAGE_COUNT_SETTLE_MS = 2500;

/* The hash once it has stopped moving: the first one at once, every later one only after
   `PAGE_COUNT_SETTLE_MS` without another save. */
const useSettledHash = (hash: string): string => {
  const [settled, setSettled] = useState(hash);
  useEffect(() => {
    if (hash === settled) return;
    const timer = setTimeout(() => setSettled(hash), PAGE_COUNT_SETTLE_MS);
    return () => clearTimeout(timer);
  }, [hash, settled]);
  return settled;
};

/* The saved version's page count against its limit. `pending` says the count shown is an
   earlier version's, kept until this one is measured. */
export const useDraftPageCount = (applicationId: string, documentHash: string) => {
  const settled = useSettledHash(documentHash);
  const { data, isPlaceholderData } = useQuery({
    ...documentPageCountQueryOptions(applicationId, settled),
    placeholderData: keepPreviousData,
  });
  return { count: data, pending: isPlaceholderData || settled !== documentHash };
};
