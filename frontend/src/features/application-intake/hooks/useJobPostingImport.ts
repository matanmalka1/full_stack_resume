import { useEffect, useRef, useState } from "react";

import { importJobPosting, jobPostingImportReason, type JobPostingImportReason } from "@/api/applications";
import type { ImportedJobPosting } from "@/api/contracts";

export type JobPostingImportState =
  | { status: "idle" }
  | { status: "loading"; url: string }
  | { status: "done"; filled: ImportedField[]; kept: ImportedField[]; source: ImportedJobPosting["source"] }
  | { status: "failed"; reason: JobPostingImportReason | null };

export type ImportedField = "company" | "target_role" | "job_text";

interface UseJobPostingImportOptions {
  /* Puts what was read into the form and says which fields took it and which already
     held the user's own text. */
  apply: (posting: ImportedJobPosting) => { filled: ImportedField[]; kept: ImportedField[] };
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

  return { state, start: (url: string) => void start(url) };
};
