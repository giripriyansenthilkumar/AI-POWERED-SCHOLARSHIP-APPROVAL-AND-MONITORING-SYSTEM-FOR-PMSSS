import React, { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  FileText,
  History,
  MessageSquare,
  Send,
  ShieldAlert,
  Wrench,
  XCircle,
} from 'lucide-react';
import {
  useAddApplicationComment,
  useApplication,
  useApplicationResults,
  useApproveApplication,
  useOverrideFlag,
  useRejectApplication,
  useRequestCorrection,
} from '@/hooks/useApplications';
import { useDocuments } from '@/hooks/useDocuments';
import { documentsApi } from '@/services/api';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card, CardBody } from '@/components/ui/Card';
import { Input } from '@/components/ui/Input';
import { Modal } from '@/components/ui/Modal';
import { Select } from '@/components/ui/Select';
import { SkeletonCard } from '@/components/ui/Skeleton';
import { DocumentViewer } from '@/components/documents/DocumentViewer';
import { FlagsList } from '@/components/documents/FlagsList';
import { MatchTable } from '@/components/documents/MatchTable';
import { RiskPanel } from '@/components/documents/RiskPanel';
import { cn, formatCurrency, formatDateTime, formatDocumentType } from '@/lib/utils';
import type { ExtractedField } from '@/types';

type RightTab = 'matches' | 'risk' | 'flags' | 'comments' | 'history';

export const ApplicationReview: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const { t } = useTranslation();
  const navigate = useNavigate();

  const { data: application, isLoading: appLoading } = useApplication(id);
  const { data: results, isLoading: resultsLoading } = useApplicationResults(id);
  const { data: docsQuery = [] } = useDocuments(id);

  const approveMutation = useApproveApplication();
  const rejectMutation = useRejectApplication();
  const correctionMutation = useRequestCorrection();
  const overrideFlagMutation = useOverrideFlag();
  const addCommentMutation = useAddApplicationComment();

  const documents = useMemo(
    () => (docsQuery.length > 0 ? docsQuery : application?.documents || []),
    [docsQuery, application?.documents]
  );

  const [activeDocId, setActiveDocId] = useState<string>('');
  const [activeTab, setActiveTab] = useState<RightTab>('matches');
  const [selectedFieldId, setSelectedFieldId] = useState<string | null>(null);
  const [activePage, setActivePage] = useState<number>(1);

  // Action Modals
  const [approveModalOpen, setApproveModalOpen] = useState(false);
  const [approveNote, setApproveNote] = useState('');

  const [rejectModalOpen, setRejectModalOpen] = useState(false);
  const [rejectReason, setRejectReason] = useState('');
  const [rejectConfirmChecked, setRejectConfirmChecked] = useState(false);
  const [rejectError, setRejectError] = useState<string | null>(null);

  const [correctionModalOpen, setCorrectionModalOpen] = useState(false);
  const [correctionFields, setCorrectionFields] = useState<string[]>([]);
  const [correctionInstructions, setCorrectionInstructions] = useState('');
  const [correctionError, setCorrectionError] = useState<string | null>(null);

  // Comments
  const [commentText, setCommentText] = useState('');
  const [isInternalComment, setIsInternalComment] = useState(true);

  useEffect(() => {
    if (documents.length > 0 && !activeDocId) {
      setActiveDocId(documents[0].id);
    }
  }, [documents, activeDocId]);

  const activeDoc = useMemo(
    () => documents.find((d) => d.id === activeDocId) || documents[0],
    [documents, activeDocId]
  );

  const allFields = results?.extracted_fields || [];

  const activeDocFields = useMemo(() => {
    if (!activeDoc) return allFields;
    const filtered = allFields.filter((f) => f.document_id === activeDoc.id);
    return filtered.length > 0 ? filtered : allFields;
  }, [allFields, activeDoc]);

  const handleSelectField = (field: ExtractedField) => {
    setSelectedFieldId(field.id);
    if (field.document_id && field.document_id !== activeDocId) {
      setActiveDocId(field.document_id);
    }
    if (field.bbox?.page || field.page) {
      setActivePage(field.bbox?.page || field.page || 1);
    }
  };

  const correctionFieldOptions = useMemo(() => {
    const base = [
      { value: 'full_name', label: 'Applicant Full Name' },
      { value: 'father_name', label: "Father's Name" },
      { value: 'dob', label: 'Date of Birth' },
      { value: 'address', label: 'Residential Address' },
      { value: 'family_income', label: 'Annual Family Income' },
      { value: 'marks_value', label: 'Marks / CGPA' },
      { value: 'AADHAAR_FRONT', label: 'Re-upload Aadhaar (Front)' },
      { value: 'AADHAAR_BACK', label: 'Re-upload Aadhaar (Back)' },
      { value: 'MARKSHEET', label: 'Re-upload Marksheet' },
      { value: 'INCOME_CERTIFICATE', label: 'Re-upload Income Certificate' },
    ];
    return base;
  }, []);

  const handleApprove = async () => {
    if (!id) return;
    await approveMutation.mutateAsync({ applicationId: id, note: approveNote.trim() || undefined });
    setApproveModalOpen(false);
    navigate('/officer/queue');
  };

  const handleReject = async () => {
    if (!id) return;
    if (rejectReason.trim().length < 15) {
      setRejectError('Please provide a detailed rejection reason (minimum 15 characters).');
      return;
    }
    if (!rejectConfirmChecked) {
      setRejectError('Please confirm that you have manually reviewed the evidence.');
      return;
    }
    setRejectError(null);
    await rejectMutation.mutateAsync({ applicationId: id, reason: rejectReason.trim() });
    setRejectModalOpen(false);
    navigate('/officer/queue');
  };

  const handleRequestCorrection = async () => {
    if (!id) return;
    if (correctionFields.length === 0) {
      setCorrectionError('Select at least one field or document requiring correction.');
      return;
    }
    if (correctionInstructions.trim().length < 10) {
      setCorrectionError('Provide clear instructions for the applicant.');
      return;
    }
    setCorrectionError(null);
    await correctionMutation.mutateAsync({
      applicationId: id,
      fields: correctionFields,
      instructions: correctionInstructions.trim(),
    });
    setCorrectionModalOpen(false);
    navigate('/officer/queue');
  };

  const handleAddComment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!id || !commentText.trim()) return;
    await addCommentMutation.mutateAsync({
      applicationId: id,
      content: commentText.trim(),
      isInternal: isInternalComment,
    });
    setCommentText('');
  };

  if (appLoading) {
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
      </Card>
    );
  }

  const flags = results?.flags || [];
  const unresolvedFlagsCount = flags.filter((f) => !f.is_overridden).length;
  const comments = results?.comments || [];
  const auditHistory = results?.audit_history || [];

  const tabs: Array<{
    key: RightTab;
    label: string;
    badge?: number;
    icon: React.ComponentType<{ className?: string }>;
  }> = [
    { key: 'matches', label: t('officer.tabs.matches'), badge: allFields.length, icon: FileText },
    { key: 'risk', label: t('officer.tabs.risk'), icon: ShieldAlert },
    { key: 'flags', label: t('officer.tabs.flags'), badge: unresolvedFlagsCount, icon: AlertTriangle },
    { key: 'comments', label: t('officer.tabs.comments'), badge: comments.length, icon: MessageSquare },
    { key: 'history', label: t('officer.tabs.history'), icon: History },
  ];

  return (
    <div className="flex flex-col gap-4 pb-24">
      {/* Top Application Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-200 bg-white px-5 py-4 shadow-card">
        <div>
          <Link
            to="/officer/queue"
            className="mb-1 inline-flex items-center gap-1.5 text-xs font-medium text-slate-500 hover:text-slate-800"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            <span>Back to Review Queue</span>
          </Link>
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="font-display text-xl font-bold text-slate-900">
              {application.application_number || application.id.slice(0, 8)}
            </h1>
            <Badge variant={application.status} size="md" />
            {application.risk_level && <Badge variant={application.risk_level} size="md" />}
          </div>
          <p className="mt-1 text-xs text-slate-500">
            Applicant: <span className="font-semibold text-slate-800">{application.personal_details.full_name}</span> •
            Course: {application.education_details.course} •
            Loan: <span className="font-semibold text-slate-800">{formatCurrency(application.financial_details.loan_amount)}</span>
          </p>
        </div>

        <div className="flex items-center gap-3 text-xs text-slate-500">
          {application.submitted_at && (
            <span>Submitted: {formatDateTime(application.submitted_at)}</span>
          )}
        </div>
      </div>

      {/* Split Pane */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
        {/* Left Pane: Document Tabs + Viewer + Konva Overlay */}
        <div className="xl:col-span-6 flex flex-col rounded-xl border border-slate-200 bg-white shadow-card overflow-hidden">
          <div className="flex items-center gap-1 overflow-x-auto border-b border-slate-200 bg-slate-50 px-3 py-2">
            {documents.length === 0 ? (
              <span className="px-2 py-1 text-xs text-slate-500">No documents uploaded</span>
            ) : (
              documents.map((doc) => (
                <button
                  key={doc.id}
                  type="button"
                  onClick={() => {
                    setActiveDocId(doc.id);
                    setActivePage(1);
                  }}
                  className={cn(
                    'inline-flex items-center gap-2 whitespace-nowrap rounded-lg px-3 py-1.5 text-xs font-medium transition-colors',
                    activeDoc?.id === doc.id
                      ? 'bg-white text-primary-700 shadow-sm border border-slate-200'
                      : 'text-slate-600 hover:bg-slate-200/60 hover:text-slate-900'
                  )}
                >
                  <span>{formatDocumentType(doc.document_type)}</span>
                  <span
                    className={cn(
                      'h-2 w-2 rounded-full',
                      doc.status === 'VERIFIED'
                        ? 'bg-success-500'
                        : doc.status === 'FLAGGED'
                          ? 'bg-warning-500'
                          : doc.status === 'REJECTED'
                            ? 'bg-danger-500'
                            : 'bg-slate-400'
                    )}
                  />
                </button>
              ))
            )}
          </div>

          <div className="h-[640px]">
            <DocumentViewer
              fileUrl={activeDoc ? activeDoc.file_url || documentsApi.getFileUrl(activeDoc.id) : undefined}
              mimeType={activeDoc?.mime_type}
              fileName={activeDoc?.file_name}
              fields={activeDocFields}
              selectedFieldId={selectedFieldId}
              onSelectField={handleSelectField}
              initialPage={activePage}
            />
          </div>
        </div>

        {/* Right Pane: Tabbed Verification Evidence */}
        <div className="xl:col-span-6 space-y-4">
          <div className="flex items-center gap-1 overflow-x-auto rounded-xl border border-slate-200 bg-white p-1.5 shadow-card">
            {tabs.map((tab) => {
              const Icon = tab.icon;
              const isActive = activeTab === tab.key;
              return (
                <button
                  key={tab.key}
                  type="button"
                  onClick={() => setActiveTab(tab.key)}
                  className={cn(
                    'inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg px-3 py-2 text-xs font-semibold transition-colors',
                    isActive
                      ? 'bg-primary-600 text-white shadow-sm'
                      : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
                  )}
                >
                  <Icon className="h-3.5 w-3.5" />
                  <span>{tab.label}</span>
                  {tab.badge !== undefined && tab.badge > 0 && (
                    <span
                      className={cn(
                        'rounded-full px-1.5 py-0.5 text-[10px]',
                        isActive
                          ? 'bg-white/20 text-white'
                          : 'bg-slate-200 text-slate-700'
                      )}
                    >
                      {tab.badge}
                    </span>
                  )}
                </button>
              );
            })}
          </div>

          <div className="min-h-[580px]">
            {activeTab === 'matches' && (
              <MatchTable
                fields={allFields}
                selectedFieldId={selectedFieldId}
                onSelectField={handleSelectField}
                loading={resultsLoading}
              />
            )}

            {activeTab === 'risk' && (
              <RiskPanel assessment={results?.risk_assessment} />
            )}

            {activeTab === 'flags' && (
              <FlagsList
                flags={flags}
                canOverride
                overridingFlagId={
                  overrideFlagMutation.isPending
                    ? overrideFlagMutation.variables?.flagId
                    : null
                }
                onOverrideFlag={async (flagId, reason) => {
                  if (!id) return;
                  await overrideFlagMutation.mutateAsync({
                    applicationId: id,
                    flagId,
                    reason,
                  });
                }}
              />
            )}

            {activeTab === 'comments' && (
              <Card>
                <CardBody className="space-y-4">
                  <form onSubmit={(e) => void handleAddComment(e)} className="space-y-3">
                    <Input
                      variant="textarea"
                      label="Add Review Note"
                      placeholder="Write an internal verification note or applicant note..."
                      value={commentText}
                      onChange={(e) => setCommentText(e.target.value)}
                      rows={3}
                    />
                    <div className="flex items-center justify-between">
                      <label className="inline-flex items-center gap-2 text-xs text-slate-600 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={isInternalComment}
                          onChange={(e) => setIsInternalComment(e.target.checked)}
                          className="h-4 w-4 rounded border-slate-300 text-primary-600"
                        />
                        <span>Internal officer note (hidden from applicant)</span>
                      </label>
                      <Button
                        type="submit"
                        size="sm"
                        loading={addCommentMutation.isPending}
                        disabled={!commentText.trim()}
                        leftIcon={<Send className="h-3.5 w-3.5" />}
                      >
                        Post Comment
                      </Button>
                    </div>
                  </form>

                  <div className="divide-y divide-slate-100 border-t border-slate-100 pt-2">
                    {comments.length === 0 ? (
                      <p className="py-6 text-center text-xs text-slate-500">
                        No review comments yet.
                      </p>
                    ) : (
                      comments.map((comment) => (
                        <div key={comment.id} className="py-3 space-y-1">
                          <div className="flex items-center justify-between gap-2">
                            <div className="flex items-center gap-2">
                              <span className="text-xs font-semibold text-slate-900">
                                {comment.author_name}
                              </span>
                              <Badge variant={comment.is_internal ? 'neutral' : 'primary'}>
                                {comment.is_internal ? 'Internal' : 'Applicant Visible'}
                              </Badge>
                            </div>
                            <span className="text-[11px] text-slate-400">
                              {formatDateTime(comment.created_at)}
                            </span>
                          </div>
                          <p className="text-xs leading-relaxed text-slate-700">
                            {comment.content}
                          </p>
                        </div>
                      ))
                    )}
                  </div>
                </CardBody>
              </Card>
            )}

            {activeTab === 'history' && (
              <Card>
                <CardBody className="divide-y divide-slate-100">
                  {auditHistory.length === 0 ? (
                    <p className="py-6 text-center text-xs text-slate-500">
                      No audit events recorded for this application yet.
                    </p>
                  ) : (
                    auditHistory.map((log) => (
                      <div key={log.id} className="py-3 text-xs">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-slate-900">{log.action}</span>
                          <span className="text-[11px] text-slate-400">
                            {formatDateTime(log.timestamp)}
                          </span>
                        </div>
                        <p className="mt-0.5 text-slate-600">{log.summary}</p>
                        <p className="mt-0.5 text-[11px] text-slate-400">
                          Actor: {log.user_name} ({log.user_role})
                        </p>
                      </div>
                    ))
                  )}
                </CardBody>
              </Card>
            )}
          </div>
        </div>
      </div>

      {/* Sticky Bottom Decision Bar */}
      <div className="fixed bottom-0 left-0 right-0 z-20 border-t border-slate-200 bg-white/95 px-4 py-3 shadow-lg backdrop-blur-sm lg:left-64">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3">
          <div className="text-xs text-slate-600">
            <span className="font-semibold text-slate-900">Officer Decision:</span>{' '}
            {unresolvedFlagsCount > 0
              ? `${unresolvedFlagsCount} active flag(s) remaining`
              : 'All flags resolved or overridden'}
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <Button
              variant="warning"
              leftIcon={<Wrench className="h-4 w-4" />}
              onClick={() => setCorrectionModalOpen(true)}
            >
              {t('officer.requestCorrection')}
            </Button>

            <Button
              variant="danger"
              leftIcon={<XCircle className="h-4 w-4" />}
              onClick={() => setRejectModalOpen(true)}
            >
              {t('officer.reject')}
            </Button>

            <Button
              variant="success"
              leftIcon={<CheckCircle2 className="h-4 w-4" />}
              onClick={() => setApproveModalOpen(true)}
            >
              {t('officer.approve')}
            </Button>
          </div>
        </div>
      </div>

      {/* Approve Confirmation Modal */}
      <Modal
        isOpen={approveModalOpen}
        onClose={() => setApproveModalOpen(false)}
        title="Confirm Application Approval"
        description={`You are approving application ${application.application_number || application.id}.`}
        footer={
          <>
            <Button variant="outline" onClick={() => setApproveModalOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="success"
              loading={approveMutation.isPending}
              onClick={() => void handleApprove()}
            >
              Confirm Approval
            </Button>
          </>
        }
      >
        <div className="space-y-3">
          {unresolvedFlagsCount > 0 && (
            <div className="rounded-lg border border-warning-200 bg-warning-50 p-3 text-xs text-warning-800">
              Note: There are still {unresolvedFlagsCount} non-overridden flag(s). Ensure you have reviewed them before final approval.
            </div>
          )}
          <Input
            variant="textarea"
            label="Approval Note (Optional)"
            placeholder="Add any closing verification remarks..."
            value={approveNote}
            onChange={(e) => setApproveNote(e.target.value)}
            rows={3}
          />
        </div>
      </Modal>

      {/* Reject Modal */}
      <Modal
        isOpen={rejectModalOpen}
        onClose={() => setRejectModalOpen(false)}
        title="Reject Application"
        description="Human review is mandatory for every rejection decision. Provide a clear, auditable reason."
        footer={
          <>
            <Button variant="outline" onClick={() => setRejectModalOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="danger"
              loading={rejectMutation.isPending}
              onClick={() => void handleReject()}
            >
              Confirm Rejection
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <Input
            variant="textarea"
            label={t('officer.rejectReason')}
            required
            rows={4}
            placeholder="Specify exact discrepancies, fraud indicators, or invalid document reasons..."
            value={rejectReason}
            onChange={(e) => {
              setRejectReason(e.target.value);
              setRejectError(null);
            }}
            error={rejectError || undefined}
          />

          <label className="flex items-start gap-2.5 text-xs text-slate-700 cursor-pointer">
            <input
              type="checkbox"
              checked={rejectConfirmChecked}
              onChange={(e) => setRejectConfirmChecked(e.target.checked)}
              className="mt-0.5 h-4 w-4 rounded border-slate-300 text-danger-600"
            />
            <span>
              I confirm that I have inspected all uploaded documents and forensic evidence before rejecting this application.
            </span>
          </label>
        </div>
      </Modal>

      {/* Request Correction Modal */}
      <Modal
        isOpen={correctionModalOpen}
        onClose={() => setCorrectionModalOpen(false)}
        title={t('officer.requestCorrection')}
        description="Select the fields or documents the applicant must fix and re-submit."
        footer={
          <>
            <Button variant="outline" onClick={() => setCorrectionModalOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="warning"
              loading={correctionMutation.isPending}
              onClick={() => void handleRequestCorrection()}
            >
              Send Correction Request
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <Select
            multiple
            searchable
            label={t('officer.correctionFields')}
            value={correctionFields}
            onChange={setCorrectionFields}
            options={correctionFieldOptions}
            placeholder="Choose fields or documents..."
            required
          />

          <Input
            variant="textarea"
            label={t('officer.correctionInstructions')}
            required
            rows={4}
            placeholder="Explain clearly what needs to be corrected or re-uploaded..."
            value={correctionInstructions}
            onChange={(e) => {
              setCorrectionInstructions(e.target.value);
              setCorrectionError(null);
            }}
            error={correctionError || undefined}
          />
        </div>
      </Modal>
    </div>
  );
};
