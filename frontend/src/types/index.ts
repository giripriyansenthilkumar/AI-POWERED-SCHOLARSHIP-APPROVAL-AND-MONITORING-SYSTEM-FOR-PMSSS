export type UserRole = 'applicant' | 'officer' | 'admin';

export type ApplicationStatus =
  | 'DRAFT'
  | 'SUBMITTED'
  | 'PROCESSING'
  | 'AUTO_VERIFIED'
  | 'NEEDS_REVIEW'
  | 'CORRECTION_REQUIRED'
  | 'APPROVED'
  | 'REJECTED';

export type RiskLevel = 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL';

export type MatchStatus = 'MATCH' | 'REVIEW' | 'MISMATCH';

export type FlagSeverity = 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL';

export type DocumentType =
  | 'AADHAAR_FRONT'
  | 'AADHAAR_BACK'
  | 'MARKSHEET'
  | 'INCOME_CERTIFICATE'
  | 'OTHER';

export interface User {
  id: string;
  full_name: string;
  email: string;
  phone?: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
  updated_at?: string;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface RegisterRequest {
  full_name: string;
  email: string;
  phone: string;
  password: string;
  role: 'applicant';
}

export interface AuthResponse {
  access_token: string;
  refresh_token?: string;
  token_type: string;
  user?: User;
}

export interface PersonalDetails {
  full_name: string;
  father_name: string;
  dob: string;
  gender: 'male' | 'female' | 'other' | '';
  phone: string;
  email: string;
  address: string;
  city?: string;
  state?: string;
  pincode?: string;
}

export interface EducationDetails {
  board: string;
  institution: string;
  passing_year: string;
  course: string;
  marks_type: 'percentage' | 'cgpa';
  marks_value: string;
}

export interface FinancialDetails {
  family_income: number | '';
  loan_amount: number | '';
  loan_purpose?: string;
  co_applicant_name?: string;
}

export interface ApplicationFormPayload {
  personal_details: PersonalDetails;
  education_details: EducationDetails;
  financial_details: FinancialDetails;
  consent_accepted?: boolean;
}

export interface ApplicationDocument {
  id: string;
  application_id: string;
  document_type: DocumentType;
  file_name: string;
  mime_type: string;
  file_size: number;
  file_url: string;
  status: 'PENDING' | 'PROCESSING' | 'VERIFIED' | 'FLAGGED' | 'REJECTED' | 'FAILED';
  detected_type?: string | null;
  classification_confidence?: number | null;
  ocr_confidence?: number | null;
  page_count?: number;
  uploaded_at: string;
}

export interface Application {
  id: string;
  application_number: string;
  applicant_id: string;
  applicant_name?: string;
  applicant_email?: string;
  status: ApplicationStatus;
  risk_score: number | null;
  risk_level: RiskLevel | null;
  flag_count: number;
  assigned_officer_id?: string | null;
  assigned_officer_name?: string | null;
  personal_details: PersonalDetails;
  education_details: EducationDetails;
  financial_details: FinancialDetails;
  consent_accepted?: boolean;
  correction_instructions?: string | null;
  correction_fields?: string[];
  rejection_reason?: string | null;
  current_stage?: string | null;
  processing_time_ms?: number | null;
  submitted_at?: string | null;
  reviewed_at?: string | null;
  created_at: string;
  updated_at: string;
  documents?: ApplicationDocument[];
}

export interface BoundingBox {
  x: number;
  y: number;
  width: number;
  height: number;
  normalized?: boolean;
  image_width?: number;
  image_height?: number;
  page?: number;
}

export interface ExtractedField {
  id: string;
  document_id: string;
  document_type?: DocumentType;
  field_name: string;
  field_label: string;
  declared_value: string;
  extracted_value: string;
  match_score: number;
  confidence: number;
  status: MatchStatus;
  bbox?: BoundingBox | null;
  page?: number;
  explanation?: string;
}

export interface DuplicateMatch {
  matched_application_id: string;
  matched_application_number?: string;
  matched_document_id: string;
  document_type: DocumentType;
  similarity_score: number;
  match_method: string;
  explanation: string;
}

export interface TamperIndicator {
  id: string;
  indicator_type: string;
  severity: FlagSeverity;
  score: number;
  document_id?: string;
  document_type?: DocumentType;
  explanation: string;
  evidence_url?: string;
}

export interface CrossDocCheck {
  id: string;
  field_name: string;
  source_doc: string;
  target_doc: string;
  source_value: string;
  target_value: string;
  status: MatchStatus;
  similarity_score: number;
  explanation: string;
}

export interface RiskAssessment {
  overall_score: number;
  risk_level: RiskLevel;
  summary_explanation: string;
  template_similarity: {
    score: number;
    matched_template: string;
    explanation: string;
    document_breakdown?: Array<{
      document_type: DocumentType;
      score: number;
      template_name: string;
    }>;
  };
  duplicate_matches: DuplicateMatch[];
  tamper_indicators: TamperIndicator[];
  cross_document_checks: CrossDocCheck[];
}

export interface VerificationFlag {
  id: string;
  application_id: string;
  document_id?: string | null;
  document_type?: DocumentType | null;
  field_name?: string | null;
  code: string;
  title: string;
  description: string;
  severity: FlagSeverity;
  category: string;
  declared_value?: string | null;
  extracted_value?: string | null;
  evidence_urls?: string[];
  is_overridden: boolean;
  overridden_by?: string | null;
  overridden_at?: string | null;
  override_reason?: string | null;
  applicant_visible?: boolean;
  created_at: string;
}

export interface ApplicationComment {
  id: string;
  application_id: string;
  author_id: string;
  author_name: string;
  author_role: UserRole;
  content: string;
  is_internal: boolean;
  created_at: string;
}

export interface TimelineStage {
  id: string;
  stage_code?: string;
  title: string;
  description?: string;
  status: 'completed' | 'current' | 'pending' | 'warning' | 'error';
  timestamp?: string | null;
  actor?: string | null;
  duration_ms?: number | null;
}

export interface AuditLog {
  id: string;
  timestamp: string;
  user_id: string;
  user_name: string;
  user_role: UserRole | 'system';
  action: string;
  entity_type: string;
  entity_id: string;
  summary: string;
  details: Record<string, unknown>;
  ip_address?: string;
}

export interface ApplicationResults {
  application_id: string;
  extracted_fields: ExtractedField[];
  risk_assessment: RiskAssessment;
  flags: VerificationFlag[];
  comments: ApplicationComment[];
  timeline: TimelineStage[];
  audit_history: AuditLog[];
}

export interface ThresholdConfig {
  id: string;
  key: string;
  name: string;
  value: number;
  min_value: number;
  max_value: number;
  step?: number;
  unit?: string;
  category: string;
  description: string;
  updated_at: string;
  updated_by?: string;
}

export interface DocumentTemplate {
  id: string;
  name: string;
  document_type: DocumentType;
  issuer: string;
  version: string;
  min_similarity_score: number;
  is_active: boolean;
  sample_image_url?: string;
  expected_fields: string[];
  updated_at: string;
}

export interface AnalyticsData {
  kpis: {
    total_applications: number;
    auto_verify_rate: number;
    pending_reviews: number;
    avg_processing_time_sec: number;
    correction_rate?: number;
    rejection_rate?: number;
  };
  auto_verify_trend: Array<{
    date: string;
    auto_verify_rate: number;
    total_processed: number;
  }>;
  processing_time_distribution: Array<{
    bucket: string;
    count: number;
  }>;
  mismatch_reasons: Array<{
    reason: string;
    count: number;
  }>;
  status_breakdown: Array<{
    status: string;
    count: number;
  }>;
  flag_severity_distribution: Array<{
    category: string;
    low: number;
    medium: number;
    high: number;
    critical: number;
  }>;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface ApplicationFilters {
  status?: ApplicationStatus | '';
  risk_level?: RiskLevel | '';
  search?: string;
  date_from?: string;
  date_to?: string;
  assigned_to?: string;
  sort_by?: 'risk_score' | 'submitted_at' | 'flag_count' | 'created_at';
  sort_order?: 'asc' | 'desc';
  page?: number;
  page_size?: number;
}
