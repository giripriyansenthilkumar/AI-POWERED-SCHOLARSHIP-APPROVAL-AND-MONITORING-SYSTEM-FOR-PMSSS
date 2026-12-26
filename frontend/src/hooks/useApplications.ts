import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import toast from 'react-hot-toast';
import { applicationsApi, officerApi, resultsApi } from '@/services/api';
import { extractErrorMessage } from '@/lib/utils';
import type { ApplicationFilters, ApplicationFormPayload } from '@/types';

export const applicationKeys = {
  all: ['applications'] as const,
  lists: () => [...applicationKeys.all, 'list'] as const,
  list: (filters?: ApplicationFilters) => [...applicationKeys.lists(), filters] as const,
  details: () => [...applicationKeys.all, 'detail'] as const,
  detail: (id: string) => [...applicationKeys.details(), id] as const,
  results: (id: string) => [...applicationKeys.detail(id), 'results'] as const,
  timeline: (id: string) => [...applicationKeys.detail(id), 'timeline'] as const,
  queue: (filters?: ApplicationFilters) => ['officer', 'queue', filters] as const,
  officers: ['officer', 'list'] as const,
};

export function useApplications(filters?: ApplicationFilters) {
  return useQuery({
    queryKey: applicationKeys.list(filters),
    queryFn: () => applicationsApi.list(filters),
  });
}

export function useApplication(id?: string) {
  return useQuery({
    queryKey: applicationKeys.detail(id || ''),
    queryFn: () => applicationsApi.getById(id!),
    enabled: Boolean(id),
  });
}

export function useApplicationResults(id?: string) {
  return useQuery({
    queryKey: applicationKeys.results(id || ''),
    queryFn: () => resultsApi.getResults(id!),
    enabled: Boolean(id),
  });
}

export function useApplicationTimeline(id?: string) {
  return useQuery({
    queryKey: applicationKeys.timeline(id || ''),
    queryFn: () => applicationsApi.getTimeline(id!),
    enabled: Boolean(id),
  });
}

export function useCreateApplication() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (payload: ApplicationFormPayload) => applicationsApi.create(payload),
    onSuccess: (created) => {
      queryClient.invalidateQueries({ queryKey: applicationKeys.lists() });
      queryClient.setQueryData(applicationKeys.detail(created.id), created);
    },
    onError: (err) => {
      toast.error(extractErrorMessage(err, 'Failed to create application'));
    },
  });
}

export function useUpdateApplication() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ id, payload }: { id: string; payload: Partial<ApplicationFormPayload> }) =>
      applicationsApi.update(id, payload),
    onSuccess: (updated) => {
      queryClient.invalidateQueries({ queryKey: applicationKeys.lists() });
      queryClient.setQueryData(applicationKeys.detail(updated.id), updated);
    },
    onError: (err) => {
      toast.error(extractErrorMessage(err, 'Failed to update application'));
    },
  });
}

export function useSubmitApplication() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ id, consentAccepted = true }: { id: string; consentAccepted?: boolean }) =>
      applicationsApi.submit(id, consentAccepted),
    onSuccess: (submitted) => {
      toast.success('Application submitted for AI verification');
      queryClient.invalidateQueries({ queryKey: applicationKeys.lists() });
      queryClient.setQueryData(applicationKeys.detail(submitted.id), submitted);
      queryClient.invalidateQueries({ queryKey: applicationKeys.timeline(submitted.id) });
    },
    onError: (err) => {
      toast.error(extractErrorMessage(err, 'Failed to submit application'));
    },
  });
}

export function useResubmitApplication() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({
      id,
      payload,
    }: {
      id: string;
      payload: Partial<ApplicationFormPayload> & { comment?: string };
    }) => applicationsApi.resubmit(id, payload),
    onSuccess: (updated) => {
      toast.success('Corrections re-submitted for verification');
      queryClient.invalidateQueries({ queryKey: applicationKeys.lists() });
      queryClient.setQueryData(applicationKeys.detail(updated.id), updated);
      queryClient.invalidateQueries({ queryKey: applicationKeys.results(updated.id) });
    },
    onError: (err) => {
      toast.error(extractErrorMessage(err, 'Failed to re-submit application'));
    },
  });
}

export function useOfficerQueue(filters?: ApplicationFilters) {
  return useQuery({
    queryKey: applicationKeys.queue(filters),
    queryFn: () => officerApi.getQueue(filters),
  });
}

export function useOfficersList() {
  return useQuery({
    queryKey: applicationKeys.officers,
    queryFn: () => officerApi.getOfficers(),
  });
}

export function useBulkAssignApplications() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ applicationIds, officerId }: { applicationIds: string[]; officerId: string }) =>
      officerApi.bulkAssign(applicationIds, officerId),
    onSuccess: () => {
      toast.success('Applications assigned successfully');
      queryClient.invalidateQueries({ queryKey: ['officer', 'queue'] });
    },
    onError: (err) => {
      toast.error(extractErrorMessage(err, 'Failed to assign applications'));
    },
  });
}

export function useApproveApplication() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ applicationId, note }: { applicationId: string; note?: string }) =>
      officerApi.approve(applicationId, note),
    onSuccess: (updated) => {
      toast.success('Application approved');
      queryClient.setQueryData(applicationKeys.detail(updated.id), updated);
      queryClient.invalidateQueries({ queryKey: ['officer', 'queue'] });
      queryClient.invalidateQueries({ queryKey: applicationKeys.results(updated.id) });
    },
    onError: (err) => {
      toast.error(extractErrorMessage(err, 'Failed to approve application'));
    },
  });
}

export function useRejectApplication() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ applicationId, reason }: { applicationId: string; reason: string }) =>
      officerApi.reject(applicationId, reason),
    onSuccess: (updated) => {
      toast.success('Application rejected');
      queryClient.setQueryData(applicationKeys.detail(updated.id), updated);
      queryClient.invalidateQueries({ queryKey: ['officer', 'queue'] });
      queryClient.invalidateQueries({ queryKey: applicationKeys.results(updated.id) });
    },
    onError: (err) => {
      toast.error(extractErrorMessage(err, 'Failed to reject application'));
    },
  });
}

export function useRequestCorrection() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({
      applicationId,
      fields,
      instructions,
    }: {
      applicationId: string;
      fields: string[];
      instructions: string;
    }) => officerApi.requestCorrection(applicationId, { fields, instructions }),
    onSuccess: (updated) => {
      toast.success('Correction request sent to applicant');
      queryClient.setQueryData(applicationKeys.detail(updated.id), updated);
      queryClient.invalidateQueries({ queryKey: ['officer', 'queue'] });
      queryClient.invalidateQueries({ queryKey: applicationKeys.results(updated.id) });
    },
    onError: (err) => {
      toast.error(extractErrorMessage(err, 'Failed to send correction request'));
    },
  });
}

export function useOverrideFlag() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({
      applicationId,
      flagId,
      reason,
    }: {
      applicationId: string;
      flagId: string;
      reason: string;
    }) => officerApi.overrideFlag(applicationId, flagId, reason),
    onSuccess: (_, variables) => {
      toast.success('Flag overridden');
      queryClient.invalidateQueries({ queryKey: applicationKeys.results(variables.applicationId) });
      queryClient.invalidateQueries({ queryKey: applicationKeys.detail(variables.applicationId) });
    },
    onError: (err) => {
      toast.error(extractErrorMessage(err, 'Failed to override flag'));
    },
  });
}

export function useAddApplicationComment() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({
      applicationId,
      content,
      isInternal,
    }: {
      applicationId: string;
      content: string;
      isInternal: boolean;
    }) => officerApi.addComment(applicationId, { content, is_internal: isInternal }),
    onSuccess: (_, variables) => {
      toast.success('Comment added');
      queryClient.invalidateQueries({ queryKey: applicationKeys.results(variables.applicationId) });
    },
    onError: (err) => {
      toast.error(extractErrorMessage(err, 'Failed to add comment'));
    },
  });
}
