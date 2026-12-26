import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import toast from 'react-hot-toast';
import { documentsApi } from '@/services/api';
import { extractErrorMessage } from '@/lib/utils';
import { applicationKeys } from './useApplications';
import type { DocumentType } from '@/types';

export const documentKeys = {
  list: (appId: string) => ['documents', appId] as const,
};

export function useDocuments(applicationId?: string) {
  return useQuery({
    queryKey: documentKeys.list(applicationId || ''),
    queryFn: () => documentsApi.list(applicationId!),
    enabled: Boolean(applicationId),
  });
}

export function useUploadDocument() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({
      applicationId,
      documentType,
      file,
      onProgress,
    }: {
      applicationId: string;
      documentType: DocumentType;
      file: File;
      onProgress?: (percent: number) => void;
    }) => documentsApi.upload(applicationId, documentType, file, onProgress),
    onSuccess: (_, variables) => {
      toast.success('Document uploaded successfully');
      queryClient.invalidateQueries({ queryKey: documentKeys.list(variables.applicationId) });
      queryClient.invalidateQueries({ queryKey: applicationKeys.detail(variables.applicationId) });
    },
    onError: (err) => {
      toast.error(extractErrorMessage(err, 'Document upload failed'));
    },
  });
}

export function useDeleteDocument() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({
      applicationId,
      documentId,
    }: {
      applicationId: string;
      documentId: string;
    }) => documentsApi.delete(applicationId, documentId),
    onSuccess: (_, variables) => {
      toast.success('Document removed');
      queryClient.invalidateQueries({ queryKey: documentKeys.list(variables.applicationId) });
      queryClient.invalidateQueries({ queryKey: applicationKeys.detail(variables.applicationId) });
    },
    onError: (err) => {
      toast.error(extractErrorMessage(err, 'Failed to remove document'));
    },
  });
}
