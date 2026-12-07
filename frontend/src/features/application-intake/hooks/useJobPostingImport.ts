import { useEffect, useRef, useState } from "react";

import { importJobPosting, jobPostingImportReason, type JobPostingImportReason } from "@/api/applications";
import type { ImportedJobPosting } from "@/api/contracts";

export type JobPostingImportState =
  | { status: "idle" }
  | { status: "loading"; url: string }
  | ({ status: "done"; source: ImportedJobPosting["source"] } & ImportOutcome)
  | { status: "failed"; reason: JobPostingImportReason | null };

export type ImportedField = "company" | "target_role" | "job_text";

/* What a reading did to the form: the fields it filled, the ones that kept a different
   text the user had entered, and the ones still empty because the page did not name them. */
export interface ImportOutcome {
  filled: ImportedField[];
  kept: ImportedField[];
  missing: ImportedField[];
}

interface UseJobPostingImportOptions {
  /* Puts what was read into the form and says what it did. */
  apply: (posting: ImportedJobPosting) => ImportOutcome;
}

/* One link read at a time: a second read replaces the first, whose answer is dropped, so
   a slow page cannot fill the form after the user has moved on to another. */
export const useJobPostingImport = ({ apply }: UseJobPostingImportOptions) => {
  const [state, setState] = useState<JobPostingImportState>({ status: "idle" });
  const controller = useRef<AbortController | null>(null);

  useEffect(() => () => controller.current?.abort(), []);

  /* Not memoised: `apply` reads the form as it is when the answer arrives, and is
     rebuilt with the page on every render. */
  const start = async (url: string) => {
    controller.current?.abort();
    const current = new AbortController();
    controller.current = current;
    setState({ status: "loading", url });
    try {
      const posting = await importJobPosting(url, current.signal);
      if (!current.signal.aborted) setState({ status: "done", source: posting.source, ...apply(posting) });
    } catch (error) {
      if (!current.signal.aborted) setState({ status: "failed", reason: jobPostingImportReason(error) });
    }
  };

  /* Drops a read in flight and its answer, and forgets the last outcome. */
  const cancel = () => {
    controller.current?.abort();
    controller.current = null;
    setState({ status: "idle" });
  };

  return { state, start: (url: string) => void start(url), cancel };
};
