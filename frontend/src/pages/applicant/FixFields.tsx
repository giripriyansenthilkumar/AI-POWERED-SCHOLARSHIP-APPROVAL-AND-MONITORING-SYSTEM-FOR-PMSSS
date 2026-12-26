import React, { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { AlertTriangle, ArrowLeft, Send } from 'lucide-react';
import {
  useApplication,
  useApplicationResults,
  useResubmitApplication,
} from '@/hooks/useApplications';
import { useDocuments, useUploadDocument } from '@/hooks/useDocuments';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card, CardBody, CardHeader, CardTitle } from '@/components/ui/Card';
import { FileUploader } from '@/components/ui/FileUploader';
import { Input } from '@/components/ui/Input';
import { SkeletonCard } from '@/components/ui/Skeleton';
import { formatDocumentType } from '@/lib/utils';
import type { DocumentType, EducationDetails, FinancialDetails, PersonalDetails } from '@/types';

export const FixFields: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const { t } = useTranslation();
  const navigate = useNavigate();

  const { data: application, isLoading } = useApplication(id);
  const { data: results } = useApplicationResults(id);
  const { data: documents = [] } = useDocuments(id);

  const resubmit = useResubmitApplication();
  const uploadDoc = useUploadDocument();

  const [personal, setPersonal] = useState<Partial<PersonalDetails>>({});
  const [education, setEducation] = useState<Partial<EducationDetails>>({});
  const [financial, setFinancial] = useState<Partial<FinancialDetails>>({});
  const [comment, setComment] = useState('');
  const [uploadingType, setUploadingType] = useState<DocumentType | null>(null);
  const [uploadProgress, setUploadProgress] = useState<Record<string, number>>({});

  useEffect(() => {
    if (!application) return;
    setPersonal(application.personal_details);
    setEducation(application.education_details);
    setFinancial(application.financial_details);
  }, [application]);

  if (isLoading || !application) {
    return (
      <div className="space-y-4">
        <SkeletonCard />
        <SkeletonCard />
      </div>
    );
  }

  const flaggedFields = (results?.extracted_fields || []).filter(
    (f) => f.status === 'MISMATCH' || f.status === 'REVIEW'
  );
  const flaggedDocs = documents.filter((d) => d.status === 'FLAGGED' || d.status === 'REJECTED');
  const docsToOffer: DocumentType[] =
    flaggedDocs.length > 0
      ? Array.from(new Set(flaggedDocs.map((d) => d.document_type)))
      : ['AADHAAR_FRONT', 'MARKSHEET', 'INCOME_CERTIFICATE'];

  const handleReupload = async (docType: DocumentType, file: File) => {
    if (!id) return;
    setUploadingType(docType);
    try {
      await uploadDoc.mutateAsync({
        applicationId: id,
        documentType: docType,
        file,
        onProgress: (pct) => setUploadProgress((prev) => ({ ...prev, [docType]: pct })),
      });
    } finally {
      setUploadingType(null);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!id) return;
    await resubmit.mutateAsync({
      id,
      payload: {
        personal_details: personal as PersonalDetails,
        education_details: education as EducationDetails,
        financial_details: financial as FinancialDetails,
        comment: comment.trim() || undefined,
      },
    });
    navigate(`/applicant/application/${id}`);
  };

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div>
        <Link
          to={`/applicant/application/${id}`}
          className="mb-2 inline-flex items-center gap-1.5 text-xs font-medium text-slate-500 hover:text-slate-800"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          <span>Back to Application Status</span>
        </Link>
        <h1 className="font-display text-2xl font-bold text-slate-900">
          {t('application.fixTitle')}
        </h1>
        <p className="mt-1 text-sm text-slate-500">{t('application.fixSubtitle')}</p>
      </div>

      {application.correction_instructions && (
        <div className="flex items-start gap-3 rounded-xl border border-warning-300 bg-warning-50 p-4 text-xs text-warning-900">
          <AlertTriangle className="h-5 w-5 text-warning-700 shrink-0" />
          <div>
            <p className="font-semibold">Officer Instructions</p>
            <p className="mt-1 leading-relaxed">{application.correction_instructions}</p>
          </div>
        </div>
      )}

      <form onSubmit={(e) => void handleSubmit(e)} className="space-y-6">
        {/* Flagged Fields Comparison */}
        {flaggedFields.length > 0 && (
          <Card>
            <CardHeader>
              <CardTitle>Flagged Field Discrepancies</CardTitle>
            </CardHeader>
            <CardBody className="space-y-3">
              {flaggedFields.map((field) => (
                <div
                  key={field.id}
                  className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5 text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900">
                      {field.field_label || field.field_name}
                    </span>
                    <Badge variant={field.status} />
                  </div>
                  <div className="mt-2 grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <span className="text-[10px] uppercase text-slate-400">Your Declared Value</span>
                      <p className="font-medium text-slate-800">{field.declared_value || '—'}</p>
                    </div>
                    <div>
                      <span className="text-[10px] uppercase text-slate-400">Document Extracted Value</span>
                      <p className="font-medium text-danger-700">{field.extracted_value || '—'}</p>
                    </div>
                  </div>
                </div>
              ))}
            </CardBody>
          </Card>
        )}

        {/* Editable Form Details */}
        <Card>
          <CardHeader>
            <CardTitle>Update Declared Form Fields</CardTitle>
          </CardHeader>
          <CardBody className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Input
              label="Full Name"
              value={personal.full_name || ''}
              onChange={(e) => setPersonal({ ...personal, full_name: e.target.value })}
            />
            <Input
              label="Father's Name"
              value={personal.father_name || ''}
              onChange={(e) => setPersonal({ ...personal, father_name: e.target.value })}
            />
            <Input
              type="date"
              label="Date of Birth"
              value={personal.dob || ''}
              onChange={(e) => setPersonal({ ...personal, dob: e.target.value })}
            />
            <Input
              label="Residential Address"
              value={personal.address || ''}
              onChange={(e) => setPersonal({ ...personal, address: e.target.value })}
            />
            <Input
              label="Institution"
              value={education.institution || ''}
              onChange={(e) => setEducation({ ...education, institution: e.target.value })}
            />
            <Input
              label="Marks / CGPA"
              value={education.marks_value || ''}
              onChange={(e) => setEducation({ ...education, marks_value: e.target.value })}
            />
            <Input
              type="number"
              label="Annual Family Income (₹)"
              value={financial.family_income ?? ''}
              onChange={(e) =>
                setFinancial({
                  ...financial,
                  family_income: e.target.value === '' ? '' : Number(e.target.value),
                })
              }
            />
            <Input
              type="number"
              label="Loan Amount (₹)"
              value={financial.loan_amount ?? ''}
              onChange={(e) =>
                setFinancial({
                  ...financial,
                  loan_amount: e.target.value === '' ? '' : Number(e.target.value),
                })
              }
            />
          </CardBody>
        </Card>

        {/* Re-upload Documents */}
        <Card>
          <CardHeader>
            <CardTitle>Re-upload Supporting Documents</CardTitle>
          </CardHeader>
          <CardBody className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {docsToOffer.map((docType) => {
              const existing = documents.find((d) => d.document_type === docType) || null;
              return (
                <FileUploader
                  key={docType}
                  label={formatDocumentType(docType)}
                  existingDocument={existing}
                  uploading={uploadingType === docType}
                  uploadProgress={uploadProgress[docType] || 0}
                  onFileSelect={(file) => handleReupload(docType, file)}
                />
              );
            })}
          </CardBody>
        </Card>

        {/* Comment & Resubmit */}
        <Card>
          <CardBody className="space-y-4">
            <Input
              variant="textarea"
              label={t('application.applicantComment')}
              placeholder="Explain the corrections you made (e.g., uploaded a higher-resolution scan of the income certificate)..."
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              rows={3}
            />
            <div className="flex justify-end gap-3">
              <Button variant="outline" onClick={() => navigate(`/applicant/application/${id}`)}>
                Cancel
              </Button>
              <Button
                type="submit"
                loading={resubmit.isPending}
                leftIcon={<Send className="h-4 w-4" />}
              >
                {t('application.resubmit')}
              </Button>
            </div>
          </CardBody>
        </Card>
      </form>
    </div>
  );
};
