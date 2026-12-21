import { useMutation, useQueryClient, type UseMutationResult } from "@tanstack/react-query";

import type {
  AttachFactRequest,
  CaptureClaimFactRequest,
  CreateFactRequest,
  EditFactRequest,
  FactAttachment,
  FactMutation,
} from "@/api/contracts";
import { attachFact, captureClaimFact, createFact, deleteFact, editFact, invalidateFactViews } from "@/api/facts";

/* Every write below moves the permanent knowledge store (`invalidateFactViews`). */
const useFactCacheRefresh = () => {
  const queryClient = useQueryClient();

  return (factId?: string) => invalidateFactViews(queryClient, factId);
};

export const useCreateFact = (
  onCreated?: (factId: string) => void,
): UseMutationResult<FactMutation, Error, CreateFactRequest> => {
  const refresh = useFactCacheRefresh();

  return useMutation({
    mutationFn: createFact,
    onSuccess: (result) => {
      refresh(result.fact.fact_id);
      onCreated?.(result.fact.fact_id);
    },
  });
};

export const useCaptureClaimFact = (): UseMutationResult<FactMutation, Error, CaptureClaimFactRequest> => {
  const refresh = useFactCacheRefresh();

  return useMutation({
    mutationFn: captureClaimFact,
    onSuccess: (result) => refresh(result.fact.fact_id),
  });
};

export const useEditFact = (
  factId: string,
  onSaved: () => void,
): UseMutationResult<FactMutation, Error, EditFactRequest> => {
  const refresh = useFactCacheRefresh();

  return useMutation({
    mutationFn: (body: EditFactRequest) => editFact(factId, body),
    onSuccess: () => {
      refresh(factId);
      onSaved();
    },
  });
};

/* One-way: nothing settles it back, so the UI asks before it runs. */
export const useDeleteFact = (factId: string, onSettled?: () => void): UseMutationResult<FactMutation, Error, void> => {
  const refresh = useFactCacheRefresh();

  return useMutation({
    mutationFn: () => deleteFact(factId, { confirm: true, reason: "explicit Web deletion" }),
    onSuccess: () => {
      refresh(factId);
      onSettled?.();
    },
  });
};

export const useAttachFact = (factId: string): UseMutationResult<FactAttachment, Error, AttachFactRequest> => {
  const refresh = useFactCacheRefresh();

  return useMutation({
    mutationFn: (body: AttachFactRequest) => attachFact(factId, body),
    onSuccess: () => refresh(factId),
  });
};
