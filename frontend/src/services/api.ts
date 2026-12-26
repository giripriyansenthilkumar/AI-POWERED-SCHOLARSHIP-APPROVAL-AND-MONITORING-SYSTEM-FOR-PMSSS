import apiClient from '@/lib/axios';
import type {
  AnalyticsData,
  Application,
  ApplicationComment,
  ApplicationDocument,
  ApplicationFilters,
  ApplicationFormPayload,
  ApplicationResults,
  AuditLog,
  AuthResponse,
  DocumentTemplate,
  DocumentType,
  ExtractedField,
  LoginRequest,
  PaginatedResponse,
  RegisterRequest,
  RiskAssessment,
  ThresholdConfig,
  TimelineStage,
  User,
  UserRole,
  VerificationFlag,
} from '@/types';

export const authApi = {
  login: async (payload: LoginRequest): Promise<AuthResponse> => {
    const { data } = await apiClient.post<AuthResponse>('/auth/login', payload);
    return data;
  },

  register: async (payload: RegisterRequest): Promise<AuthResponse> => {
    const { data } = await apiClient.post<AuthResponse>('/auth/register', payload);
    return data;
  },

  logout: async (): Promise<void> => {
    await apiClient.post('/auth/logout');
  },

  refreshToken: async (refreshToken: string): Promise<AuthResponse> => {
    const { data } = await apiClient.post<AuthResponse>('/auth/refresh', {
      refresh_token: refreshToken,
    });
    return data;
  },

  getMe: async (): Promise<User> => {
    const { data } = await apiClient.get<User>('/auth/me');
    return data;
  },
};

export const applicationsApi = {
  list: async (filters?: ApplicationFilters): Promise<PaginatedResponse<Application>> => {
    const { data } = await apiClient.get<PaginatedResponse<Application> | Application[]>(
      '/applications',
      { params: filters }
    );
    if (Array.isArray(data)) {
      return {
        items: data,
        total: data.length,
        page: 1,
        page_size: data.length || 20,
        total_pages: 1,
      };
    }
    return data;
  },

  getById: async (id: string): Promise<Application> => {
    const { data } = await apiClient.get<Application>(`/applications/${id}`);
    return data;
  },

  create: async (payload: ApplicationFormPayload): Promise<Application> => {
    const { data } = await apiClient.post<Application>('/applications', payload);
    return data;
  },

  update: async (id: string, payload: Partial<ApplicationFormPayload>): Promise<Application> => {
    const { data } = await apiClient.put<Application>(`/applications/${id}`, payload);
    return data;
  },

  submit: async (id: string, consentAccepted = true): Promise<Application> => {
    const { data } = await apiClient.post<Application>(`/applications/${id}/submit`, {
      consent_accepted: consentAccepted,
    });
    return data;
  },

  resubmit: async (
    id: string,
    payload: Partial<ApplicationFormPayload> & { comment?: string }
  ): Promise<Application> => {
    const { data } = await apiClient.post<Application>(`/applications/${id}/resubmit`, payload);
    return data;
  },

  delete: async (id: string): Promise<void> => {
    await apiClient.delete(`/applications/${id}`);
  },

  getTimeline: async (id: string): Promise<TimelineStage[]> => {
    const { data } = await apiClient.get<TimelineStage[]>(`/applications/${id}/timeline`);
    return data;
  },

  getStreamUrl: (id: string): string => {
    const base = apiClient.defaults.baseURL || '/api/v1';
    return `${base}/applications/${id}/events`;
  },
};

export const documentsApi = {
  list: async (applicationId: string): Promise<ApplicationDocument[]> => {
    const { data } = await apiClient.get<ApplicationDocument[]>(
      `/applications/${applicationId}/documents`
    );
    return data;
  },

  upload: async (
    applicationId: string,
    documentType: DocumentType,
    file: File,
    onProgress?: (percent: number) => void
  ): Promise<ApplicationDocument> => {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('document_type', documentType);

    const { data } = await apiClient.post<ApplicationDocument>(
      `/applications/${applicationId}/documents`,
      formData,
      {
        headers: { 'Content-Type': 'multipart/form-data' },
        onUploadProgress: (progressEvent) => {
          if (progressEvent.total && onProgress) {
            const pct = Math.round((progressEvent.loaded * 100) / progressEvent.total);
            onProgress(pct);
          }
        },
      }
    );
    return data;
  },

  delete: async (applicationId: string, documentId: string): Promise<void> => {
    await apiClient.delete(`/applications/${applicationId}/documents/${documentId}`);
  },

  getFileUrl: (documentId: string): string => {
    const base = apiClient.defaults.baseURL || '/api/v1';
    return `${base}/documents/${documentId}/file`;
  },
};

export const resultsApi = {
  getResults: async (applicationId: string): Promise<ApplicationResults> => {
    const { data } = await apiClient.get<ApplicationResults>(
      `/applications/${applicationId}/results`
    );
    return data;
  },

  getExtractedFields: async (applicationId: string): Promise<ExtractedField[]> => {
    const { data } = await apiClient.get<ExtractedField[]>(
      `/applications/${applicationId}/fields`
    );
    return data;
  },

  getRiskAssessment: async (applicationId: string): Promise<RiskAssessment> => {
    const { data } = await apiClient.get<RiskAssessment>(
      `/applications/${applicationId}/risk`
    );
    return data;
  },

  getFlags: async (applicationId: string): Promise<VerificationFlag[]> => {
    const { data } = await apiClient.get<VerificationFlag[]>(
      `/applications/${applicationId}/flags`
    );
    return data;
  },
};

export const officerApi = {
  getQueue: async (filters?: ApplicationFilters): Promise<PaginatedResponse<Application>> => {
    const { data } = await apiClient.get<PaginatedResponse<Application>>('/officer/queue', {
      params: filters,
    });
    return data;
  },

  getOfficers: async (): Promise<User[]> => {
    const { data } = await apiClient.get<User[]>('/officer/list');
    return data;
  },

  assign: async (applicationId: string, officerId: string | null): Promise<Application> => {
    const { data } = await apiClient.post<Application>(
      `/officer/applications/${applicationId}/assign`,
      { officer_id: officerId }
    );
    return data;
  },

  bulkAssign: async (applicationIds: string[], officerId: string): Promise<void> => {
    await apiClient.post('/officer/queue/bulk-assign', {
      application_ids: applicationIds,
      officer_id: officerId,
    });
  },

  approve: async (applicationId: string, note?: string): Promise<Application> => {
    const { data } = await apiClient.post<Application>(
      `/officer/applications/${applicationId}/approve`,
      { note }
    );
    return data;
  },

  reject: async (applicationId: string, reason: string): Promise<Application> => {
    const { data } = await apiClient.post<Application>(
      `/officer/applications/${applicationId}/reject`,
      { reason }
    );
    return data;
  },

  requestCorrection: async (
    applicationId: string,
    payload: { fields: string[]; instructions: string }
  ): Promise<Application> => {
    const { data } = await apiClient.post<Application>(
      `/officer/applications/${applicationId}/request-correction`,
      payload
    );
    return data;
  },

  overrideFlag: async (
    applicationId: string,
    flagId: string,
    reason: string
  ): Promise<VerificationFlag> => {
    const { data } = await apiClient.post<VerificationFlag>(
      `/officer/applications/${applicationId}/flags/${flagId}/override`,
      { reason }
    );
    return data;
  },

  addComment: async (
    applicationId: string,
    payload: { content: string; is_internal: boolean }
  ): Promise<ApplicationComment> => {
    const { data } = await apiClient.post<ApplicationComment>(
      `/officer/applications/${applicationId}/comments`,
      payload
    );
    return data;
  },
};

export const adminApi = {
  getOverview: async (): Promise<AnalyticsData['kpis'] & { recent_activity?: AuditLog[] }> => {
    const { data } = await apiClient.get('/admin/overview');
    return data;
  },

  getUsers: async (params?: {
    search?: string;
    role?: UserRole | '';
    is_active?: string;
    page?: number;
    page_size?: number;
  }): Promise<PaginatedResponse<User>> => {
    const { data } = await apiClient.get<PaginatedResponse<User>>('/admin/users', { params });
    return data;
  },

  updateUserRole: async (userId: string, role: UserRole): Promise<User> => {
    const { data } = await apiClient.patch<User>(`/admin/users/${userId}/role`, { role });
    return data;
  },

  toggleUserStatus: async (userId: string, isActive: boolean): Promise<User> => {
    const { data } = await apiClient.patch<User>(`/admin/users/${userId}/status`, {
      is_active: isActive,
    });
    return data;
  },

  createUser: async (payload: {
    full_name: string;
    email: string;
    phone?: string;
    password: string;
    role: UserRole;
  }): Promise<User> => {
    const { data } = await apiClient.post<User>('/admin/users', payload);
    return data;
  },

  getThresholds: async (): Promise<ThresholdConfig[]> => {
    const { data } = await apiClient.get<ThresholdConfig[]>('/admin/thresholds');
    return data;
  },

  updateThreshold: async (id: string, value: number): Promise<ThresholdConfig> => {
    const { data } = await apiClient.patch<ThresholdConfig>(`/admin/thresholds/${id}`, { value });
    return data;
  },

  getTemplates: async (): Promise<DocumentTemplate[]> => {
    const { data } = await apiClient.get<DocumentTemplate[]>('/admin/templates');
    return data;
  },

  updateTemplate: async (
    id: string,
    payload: Partial<Pick<DocumentTemplate, 'min_similarity_score' | 'is_active' | 'name' | 'issuer'>>
  ): Promise<DocumentTemplate> => {
    const { data } = await apiClient.patch<DocumentTemplate>(`/admin/templates/${id}`, payload);
    return data;
  },

  getAuditLogs: async (params?: {
    search?: string;
    user_id?: string;
    action?: string;
    entity_type?: string;
    date_from?: string;
    date_to?: string;
    page?: number;
    page_size?: number;
  }): Promise<PaginatedResponse<AuditLog>> => {
    const { data } = await apiClient.get<PaginatedResponse<AuditLog>>('/admin/audit-logs', {
      params,
    });
    return data;
  },

  getAnalytics: async (params?: {
    date_from?: string;
    date_to?: string;
    range?: string;
  }): Promise<AnalyticsData> => {
    const { data } = await apiClient.get<AnalyticsData>('/admin/analytics', { params });
    return data;
  },
};
