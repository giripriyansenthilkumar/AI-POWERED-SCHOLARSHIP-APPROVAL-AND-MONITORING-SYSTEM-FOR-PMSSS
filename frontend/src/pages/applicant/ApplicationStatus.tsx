import React from 'react';
import { Link, useParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import {
  AlertTriangle,
  ArrowLeft,
  FileText,
  Radio,
  RefreshCw,
  Wrench,
} from 'lucide-react';
import {
  applicationKeys,
  useApplication,
  useApplicationResults,
  useApplicationTimeline,
} from '@/hooks/useApplications';
import { useDocuments } from '@/hooks/useDocuments';
import { useSSE } from '@/hooks/useSSE';
import { applicationsApi } from '@/services/api';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card, CardBody, CardHeader, CardTitle } from '@/components/ui/Card';
import { SkeletonCard } from '@/components/ui/Skeleton';
import { StatusTimeline } from '@/components/ui/StatusTimeline';
import { formatCurrency, formatDateTime, formatDocumentType, formatFileSize } from '@/lib/utils';
import type { TimelineStage } from '@/types';

export const ApplicationStatus: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const { t } = useTranslation();
  const queryClient = useQueryClient();

  const { data: application, isLoading, refetch } = useApplication(id);
  const { data: results } = useApplicationResults(id);
  const { data: timelineData } = useApplicationTimeline(id);
  const { data: documents = [] } = useDocuments(id);

  const isLiveProcessing =
    application?.status === 'SUBMITTED' || application?.status === 'PROCESSING';

  const { status: sseStatus } = useSSE(
    id ? applicationsApi.getStreamUrl(id) : null,
    {
      enabled: Boolean(id && isLiveProcessing),
      onEvent: () => {
        if (!id) return;
        queryClient.invalidateQueries({ queryKey: applicationKeys.detail(id) });
        queryClient.invalidateQueries({ queryKey: applicationKeys.timeline(id) });
        queryClient.invalidateQueries({ queryKey: applicationKeys.results(id) });
      },
    }
  );

  if (isLoading) {
    return (
      <div className="space-y-4">
        <SkeletonCard />
        <SkeletonCard />
      </div>
    );
  }

  if (!application) {
    return (
      <Card padding="lg">
        <p className="text-sm text-slate-600">Application not found.</p>
        <Link to="/applicant/dashboard" className="mt-3 inline-block">
          <Button variant="outline" size="sm">
            Back to My Applications
          </Button>
        </Link>
      </Card>
    );
  }

  const timelineStages: TimelineStage[] =
    timelineData && timelineData.length > 0
      ? timelineData
      : results?.timeline && results.timeline.length > 0
        ? results.timeline
        : [
            {
              id: 'submitted',
              title: 'Application Submitted',
              status: application.submitted_at ? 'completed' : 'pending',
              timestamp: application.submitted_at,
            },
            {
              id: 'ocr',
              title: 'OCR & Document Classification',
              status:
                application.status === 'PROCESSING'
                  ? 'current'
                  : application.status === 'DRAFT'
                    ? 'pending'
                    : 'completed',
            },
            {
              id: 'verification',
              title: 'Field Cross-Check & Risk Scoring',
              status:
                application.status === 'AUTO_VERIFIED' || application.status === 'APPROVED'
                  ? 'completed'
                  : application.status === 'NEEDS_REVIEW' ||
                      application.status === 'CORRECTION_REQUIRED'
                    ? 'warning'
                    : application.status === 'REJECTED'
                      ? 'error'
                      : 'pending',
            },
            {
              id: 'decision',
              title: 'Final Verification Outcome',
              status:
                application.status === 'APPROVED' || application.status === 'AUTO_VERIFIED'
                  ? 'completed'
                  : application.status === 'REJECTED'
                    ? 'error'
                    : 'pending',
              timestamp: application.reviewed_at,
            },
          ];

  const visibleFlags = (results?.flags || []).filter(
    (flag) => flag.applicant_visible !== false
  );

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <Link
            to="/applicant/dashboard"
            className="mb-2 inline-flex items-center gap-1.5 text-xs font-medium text-slate-500 hover:text-slate-800"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            <span>Back to My Applications</span>
          </Link>
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="font-display text-2xl font-bold text-slate-900">
              {application.application_number || `Application ${application.id.slice(0, 8)}`}
            </h1>
            <Badge variant={application.status} size="md" />
            {isLiveProcessing && sseStatus === 'open' && (
              <span className="inline-flex items-center gap-1.5 rounded-full bg-primary-50 px-2.5 py-0.5 text-xs font-medium text-primary-700">
                <Radio className="h-3 w-3 animate-pulse" />
                Live updates
              </span>
            )}
          </div>
          <p className="mt-1 text-xs text-slate-500">
            Submitted on {formatDateTime(application.submitted_at || application.created_at)}
          </p>
        </div>

        <div className="flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            leftIcon={<RefreshCw className="h-4 w-4" />}
            onClick={() => void refetch()}
          >
            Refresh
          </Button>

          {application.status === 'CORRECTION_REQUIRED' && (
            <Link to={`/applicant/fix-fields/${application.id}`}>
              <Button variant="warning" size="sm" leftIcon={<Wrench className="h-4 w-4" />}>
                {t('dashboard.fixFields')}
              </Button>
            </Link>
          )}
        </div>
      </div>

      {/* Correction Instructions Banner */}
      {application.status === 'CORRECTION_REQUIRED' && (
        <div className="rounded-xl border border-warning-300 bg-warning-50 p-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div className="flex items-start gap-3">
              <AlertTriangle className="h-5 w-5 text-warning-700 shrink-0 mt-0.5" />
              <div>
                <h2 className="text-sm font-semibold text-warning-900">
                  {t('application.correctionBannerTitle')}
                </h2>
                <p className="mt-1 text-xs leading-relaxed text-warning-800">
                  {application.correction_instructions ||
                    'Please review the flagged fields and re-upload clearer supporting documents.'}
                </p>
              </div>
            </div>
            <Link to={`/applicant/fix-fields/${application.id}`} className="shrink-0">
              <Button variant="warning" size="sm" leftIcon={<Wrench className="h-4 w-4" />}>
                Fix & Re-submit
              </Button>
            </Link>
          </div>
        </div>
      )}

      {application.status === 'REJECTED' && application.rejection_reason && (
        <div className="rounded-xl border border-danger-200 bg-danger-50 p-4 text-sm text-danger-800">
          <p className="font-semibold">Application Rejected</p>
          <p className="mt-1 text-xs">{application.rejection_reason}</p>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Timeline */}
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>{t('application.timelineTitle')}</CardTitle>
          </CardHeader>
          <CardBody>
            <StatusTimeline stages={timelineStages} />
          </CardBody>
        </Card>

        {/* Summary Card */}
        <Card>
          <CardHeader>
            <CardTitle>Application Summary</CardTitle>
          </CardHeader>
          <CardBody className="space-y-3 text-xs">
            <div className="flex justify-between">
              <span className="text-slate-500">Applicant</span>
              <span className="font-medium text-slate-900">
                {application.personal_details.full_name}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-500">Course</span>
              <span className="font-medium text-slate-900 text-right">
                {application.education_details.course}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-500">Institution</span>
              <span className="font-medium text-slate-900 text-right">
                {application.education_details.institution}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-500">Family Income</span>
              <span className="font-medium text-slate-900">
                {formatCurrency(application.financial_details.family_income)}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-500">Requested Loan</span>
              <span className="font-semibold text-primary-700">
                {formatCurrency(application.financial_details.loan_amount)}
              </span>
            </div>
          </CardBody>
        </Card>
      </div>

      {/* Documents & Actionable Flags */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card>
          <CardHeader>
            <CardTitle>Submitted Documents</CardTitle>
          </CardHeader>
          <CardBody className="divide-y divide-slate-100 p-0">
            {(documents.length > 0 ? documents : application.documents || []).length === 0 ? (
              <p className="px-5 py-6 text-center text-xs text-slate-500">
                No documents attached yet.
              </p>
            ) : (
              (documents.length > 0 ? documents : application.documents || []).map((doc) => (
                <div key={doc.id} className="flex items-center justify-between gap-3 px-5 py-3.5">
                  <div className="flex items-center gap-3 min-w-0">
                    <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-600">
                      <FileText className="h-4 w-4" />
                    </div>
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-slate-900">
                        {formatDocumentType(doc.document_type)}
                      </p>
                      <p className="truncate text-xs text-slate-500">
                        {doc.file_name} • {formatFileSize(doc.file_size)}
                      </p>
                    </div>
                  </div>
                  <Badge variant={doc.status === 'VERIFIED' ? 'MATCH' : doc.status === 'FLAGGED' ? 'REVIEW' : doc.status === 'REJECTED' || doc.status === 'FAILED' ? 'MISMATCH' : 'PROCESSING'}>
                    {doc.status}
                  </Badge>
                </div>
              ))
            )}
          </CardBody>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Verification Notices</CardTitle>
          </CardHeader>
          <CardBody className="space-y-3">
            {visibleFlags.length === 0 ? (
              <p className="py-4 text-center text-xs text-slate-500">
                No issues requiring your attention.
              </p>
            ) : (
              visibleFlags.map((flag) => (
                <div
                  key={flag.id}
                  className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900">{flag.title}</span>
                    <Badge variant={flag.severity} />
                  </div>
                  <p className="mt-1 text-slate-600">{flag.description}</p>
                </div>
              ))
            )}
          </CardBody>
        </Card>
      </div>
    </div>
  );
};
