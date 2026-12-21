import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";

import { documentPdfFileQueryOptions, renderDocument } from "@/api/documents";
import { operationQueryKey, operationQueryOptions } from "@/api/operations";
import { problemDetailsFrom } from "@/ui/errorMessages";

/* The Ready document's PDF, held by the screen before the reader asks for it.

   The rendered files live on the server's own disk, and on the hosting plan a restart,
   a deploy or the idle spin-down keeps none of them while the document stays Ready in
   the database. The download then answers `ARTIFACT_PAYLOAD_MISSING`. This screen asks
   for an ordinary render of the same document once - the worker makes the same files
   from the same approved content, one browser at a time - and reads the file again when
   it succeeds. The API never renders for a download: a second browser beside the
   worker's own exceeded the instance's memory.

   Holding the file also serves a phone, which hands it to the share sheet: a link to a
   download is a dead end in an app opened from the Home Screen. */
export const useReadyPdf = (applicationId: string, documentHash: string | null) => {
  const queryClient = useQueryClient();
  const file = useQuery({
    ...documentPdfFileQueryOptions(applicationId, documentHash ?? ""),
    enabled: documentHash !== null,
  });
  const lost = problemDetailsFrom(file.error)?.code === "ARTIFACT_PAYLOAD_MISSING";

  const restore = useMutation({
    mutationFn: (hash: string) =>
      /* A key of its own: the original render's key would replay that finished run. */
      renderDocument(applicationId, hash, `restore-pdf:${hash}:${crypto.randomUUID()}`),
    onSuccess: ({ operation }) => queryClient.setQueryData(operationQueryKey(operation.id), operation),
  });
  const operationId = restore.data?.operation.id ?? null;
  const operation = useQuery({ ...operationQueryOptions(operationId ?? ""), enabled: operationId !== null }).data;
  const restored = operation?.is_terminal === true && operation.status === "succeeded";
  const restoreFailed = restore.isError || (operation?.is_terminal === true && operation.status !== "succeeded");

  /* Once per hash: a render that fails is reported, never repeated in a loop. */
  const attempted = useRef<string | null>(null);
  const { mutate } = restore;
  useEffect(() => {
    if (!lost || documentHash === null || attempted.current === documentHash) return;
    attempted.current = documentHash;
    mutate(documentHash);
  }, [lost, documentHash, mutate]);

  const { refetch } = file;
  useEffect(() => {
    if (restored) void refetch();
  }, [restored, refetch]);

  const failed = restoreFailed || (file.isError && !lost && !file.isFetching);
  return {
    file: file.data,
    preparing: documentHash !== null && file.data === undefined && !failed,
    error: failed ? (restore.error ?? (lost ? null : file.error) ?? new Error("render failed")) : null,
  };
};
