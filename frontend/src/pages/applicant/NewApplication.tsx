import React, { useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import toast from 'react-hot-toast';
import {
  ArrowLeft,
  ArrowRight,
  Check,
  CheckCircle2,
  FileCheck,
  GraduationCap,
  IndianRupee,
  Save,
  Send,
  Upload,
  User,
} from 'lucide-react';
import { useAuth } from '@/hooks/useAuth';
import {
  useApplication,
  useCreateApplication,
  useSubmitApplication,
  useUpdateApplication,
} from '@/hooks/useApplications';
import { useDeleteDocument, useDocuments, useUploadDocument } from '@/hooks/useDocuments';
import { Button } from '@/components/ui/Button';
import { Card, CardBody, CardFooter, CardHeader, CardTitle } from '@/components/ui/Card';
import { FileUploader } from '@/components/ui/FileUploader';
import { Input } from '@/components/ui/Input';
import { Select } from '@/components/ui/Select';
import { cn, formatCurrency, formatDocumentType } from '@/lib/utils';
import type {
  ApplicationDocument,
  DocumentType,
  EducationDetails,
  FinancialDetails,
  PersonalDetails,
} from '@/types';

const REQUIRED_DOCS: Array<{
  type: DocumentType;
  label: string;
  description: string;
}> = [
  {
    type: 'AADHAAR_FRONT',
    label: 'Aadhaar Card (Front)',
    description: 'Clear scan/photo showing photo, name, DOB, and Aadhaar number',
  },
  {
    type: 'AADHAAR_BACK',
    label: 'Aadhaar Card (Back)',
    description: 'Clear scan/photo showing full residential address and QR code',
  },
  {
    type: 'MARKSHEET',
    label: 'Academic Marksheet',
    description: 'Latest board or university marksheet / grade card',
  },
  {
    type: 'INCOME_CERTIFICATE',
    label: 'Income Certificate',
    description: 'Official family income certificate issued by Tehsildar / Revenue authority',
  },
];

export const NewApplication: React.FC = () => {
  const { t } = useTranslation();
  const { user } = useAuth();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const draftIdFromQuery = searchParams.get('draft') || undefined;

  const [applicationId, setApplicationId] = useState<string | undefined>(draftIdFromQuery);
  const [currentStep, setCurrentStep] = useState<number>(0);

  const [personal, setPersonal] = useState<PersonalDetails>({
    full_name: user?.full_name || '',
    father_name: '',
    dob: '',
    gender: '',
    phone: user?.phone || '',
    email: user?.email || '',
    address: '',
    city: '',
    state: '',
    pincode: '',
  });

  const [education, setEducation] = useState<EducationDetails>({
    board: '',
    institution: '',
    passing_year: '',
    course: '',
    marks_type: 'percentage',
    marks_value: '',
  });

  const [financial, setFinancial] = useState<FinancialDetails>({
    family_income: '',
    loan_amount: '',
    loan_purpose: 'Tuition & Academic Fees',
    co_applicant_name: '',
  });

  const [consentAccepted, setConsentAccepted] = useState(false);
  const [stepErrors, setStepErrors] = useState<Record<string, string>>({});
  const [uploadProgressMap, setUploadProgressMap] = useState<Record<string, number>>({});
  const [uploadingDocType, setUploadingDocType] = useState<DocumentType | null>(null);
  const [localFiles, setLocalFiles] = useState<Partial<Record<DocumentType, File>>>({});

  const { data: existingDraft } = useApplication(applicationId);
  const { data: uploadedDocs = [] } = useDocuments(applicationId);

  const createApplication = useCreateApplication();
  const updateApplication = useUpdateApplication();
  const submitApplication = useSubmitApplication();
  const uploadDocument = useUploadDocument();
  const deleteDocument = useDeleteDocument();

  useEffect(() => {
    if (!existingDraft) return;
    setPersonal((prev) => ({
      ...prev,
      ...existingDraft.personal_details,
    }));
    setEducation((prev) => ({
      ...prev,
      ...existingDraft.education_details,
    }));
    setFinancial((prev) => ({
      ...prev,
      ...existingDraft.financial_details,
    }));
    if (existingDraft.consent_accepted) {
      setConsentAccepted(true);
    }
  }, [existingDraft]);

  const steps = [
    { id: 'personal', label: t('application.steps.personal'), icon: User },
    { id: 'education', label: t('application.steps.education'), icon: GraduationCap },
    { id: 'financial', label: t('application.steps.financial'), icon: IndianRupee },
    { id: 'documents', label: t('application.steps.documents'), icon: Upload },
    { id: 'review', label: t('application.steps.review'), icon: FileCheck },
  ];

  const getDocForType = (docType: DocumentType): ApplicationDocument | undefined =>
    uploadedDocs.find((d) => d.document_type === docType);

  const validateStep = (stepIndex: number): boolean => {
    const errors: Record<string, string> = {};

    if (stepIndex === 0) {
      if (!personal.full_name.trim()) errors.full_name = 'Full name is required';
      if (!personal.father_name.trim()) errors.father_name = "Father's name is required";
      if (!personal.dob) errors.dob = 'Date of birth is required';
      if (!personal.gender) errors.gender = 'Please select gender';
      if (!personal.phone.trim()) errors.phone = 'Mobile number is required';
      if (!personal.email.trim()) errors.email = 'Email address is required';
      if (!personal.address.trim()) errors.address = 'Residential address is required';
    } else if (stepIndex === 1) {
      if (!education.board.trim()) errors.board = 'Board or University is required';
      if (!education.institution.trim()) errors.institution = 'Institution name is required';
      if (!education.passing_year.trim()) errors.passing_year = 'Passing year is required';
      if (!education.course.trim()) errors.course = 'Course name is required';
      if (!education.marks_value.trim()) errors.marks_value = 'Marks / CGPA is required';
    } else if (stepIndex === 2) {
      if (financial.family_income === '' || Number(financial.family_income) <= 0) {
        errors.family_income = 'Please enter annual family income';
      }
      if (financial.loan_amount === '' || Number(financial.loan_amount) <= 0) {
        errors.loan_amount = 'Please enter requested loan amount';
      }
    } else if (stepIndex === 3) {
      const missingDocs = REQUIRED_DOCS.filter(
        (req) => !getDocForType(req.type) && !localFiles[req.type]
      );
      if (missingDocs.length > 0) {
        errors.documents = `Please upload: ${missingDocs.map((d) => d.label).join(', ')}`;
      }
    } else if (stepIndex === 4) {
      if (!consentAccepted) {
        errors.consent = 'Please accept the verification consent declaration before submitting.';
      }
    }

    setStepErrors(errors);
    return Object.keys(errors).length === 0;
  };

  const ensureDraftSaved = async (): Promise<string> => {
    const payload = {
      personal_details: personal,
      education_details: education,
      financial_details: {
        ...financial,
        family_income: financial.family_income === '' ? 0 : Number(financial.family_income),
        loan_amount: financial.loan_amount === '' ? 0 : Number(financial.loan_amount),
      },
      consent_accepted: consentAccepted,
    };

    if (applicationId) {
      await updateApplication.mutateAsync({ id: applicationId, payload });
      return applicationId;
    }

    const created = await createApplication.mutateAsync(payload);
    setApplicationId(created.id);
    return created.id;
  };

  const handleSaveDraft = async () => {
    try {
      await ensureDraftSaved();
      toast.success('Application draft saved');
    } catch {
      // Handled by mutation hook
    }
  };

  const handleNext = async () => {
    if (!validateStep(currentStep)) return;
    if (currentStep === 2 && !applicationId) {
      try {
        await ensureDraftSaved();
      } catch {
        return;
      }
    }
    setCurrentStep((prev) => Math.min(steps.length - 1, prev + 1));
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const handleFileUpload = async (docType: DocumentType, file: File) => {
    setLocalFiles((prev) => ({ ...prev, [docType]: file }));
    setStepErrors((prev) => {
      const next = { ...prev };
      delete next.documents;
      return next;
    });

    try {
      const appId = await ensureDraftSaved();
      setUploadingDocType(docType);
      setUploadProgressMap((prev) => ({ ...prev, [docType]: 10 }));

      await uploadDocument.mutateAsync({
        applicationId: appId,
        documentType: docType,
        file,
        onProgress: (pct) => {
          setUploadProgressMap((prev) => ({ ...prev, [docType]: pct }));
        },
      });
    } catch {
      // Error toasted by hook
    } finally {
      setUploadingDocType(null);
    }
  };

  const handleRemoveDocument = async (docType: DocumentType) => {
    const existing = getDocForType(docType);
    setLocalFiles((prev) => {
      const copy = { ...prev };
      delete copy[docType];
      return copy;
    });

    if (existing && applicationId) {
      await deleteDocument.mutateAsync({
        applicationId,
        documentId: existing.id,
      });
    }
  };

  const handleFinalSubmit = async () => {
    if (!validateStep(4)) return;
    try {
      const appId = await ensureDraftSaved();
      await submitApplication.mutateAsync({ id: appId, consentAccepted: true });
      navigate(`/applicant/application/${appId}`, { replace: true });
    } catch {
      // Error toasted by hook
    }
  };

  const isSaving = createApplication.isPending || updateApplication.isPending;

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div>
        <h1 className="font-display text-2xl font-bold text-slate-900">
          {t('application.newTitle')}
        </h1>
        <p className="mt-1 text-sm text-slate-500">{t('application.newSubtitle')}</p>
      </div>

      {/* Stepper */}
      <nav aria-label="Application steps" className="rounded-xl border border-slate-200 bg-white p-4 shadow-card">
        <ol className="grid grid-cols-2 sm:grid-cols-5 gap-3">
          {steps.map((step, index) => {
            const Icon = step.icon;
            const isCompleted = index < currentStep;
            const isCurrent = index === currentStep;

            return (
              <li key={step.id}>
                <button
                  type="button"
                  onClick={() => {
                    if (index <= currentStep) setCurrentStep(index);
                  }}
                  className={cn(
                    'flex w-full items-center gap-2.5 rounded-lg p-2 text-left transition-colors',
                    isCurrent
                      ? 'bg-primary-50 text-primary-700'
                      : isCompleted
                        ? 'text-success-700 hover:bg-slate-50'
                        : 'text-slate-400 cursor-default'
                  )}
                >
                  <div
                    className={cn(
                      'flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-xs font-semibold border',
                      isCurrent
                        ? 'border-primary-600 bg-primary-600 text-white'
                        : isCompleted
                          ? 'border-success-500 bg-success-500 text-white'
                          : 'border-slate-300 bg-white text-slate-400'
                    )}
                  >
                    {isCompleted ? <Check className="h-3.5 w-3.5" /> : <Icon className="h-3.5 w-3.5" />}
                  </div>
                  <div className="min-w-0">
                    <p className="text-[10px] font-semibold uppercase tracking-wider opacity-75">
                      Step {index + 1}
                    </p>
                    <p className="truncate text-xs font-semibold">{step.label}</p>
                  </div>
                </button>
              </li>
            );
          })}
        </ol>
      </nav>

      {/* Step Content Card */}
      <Card>
        <CardHeader>
          <CardTitle>{steps[currentStep].label}</CardTitle>
          <span className="text-xs font-medium text-slate-500">
            Step {currentStep + 1} of {steps.length}
          </span>
        </CardHeader>

        <CardBody className="space-y-5">
          {currentStep === 0 && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <Input
                label={t('application.fields.fullName')}
                value={personal.full_name}
                onChange={(e) => setPersonal({ ...personal, full_name: e.target.value })}
                error={stepErrors.full_name}
                required
              />
              <Input
                label={t('application.fields.fatherName')}
                value={personal.father_name}
                onChange={(e) => setPersonal({ ...personal, father_name: e.target.value })}
                error={stepErrors.father_name}
                required
              />
              <Input
                type="date"
                label={t('application.fields.dob')}
                value={personal.dob}
                onChange={(e) => setPersonal({ ...personal, dob: e.target.value })}
                error={stepErrors.dob}
                required
              />
              <Select
                label={t('application.fields.gender')}
                value={personal.gender}
                onChange={(val) =>
                  setPersonal({
                    ...personal,
                    gender: val as PersonalDetails['gender'],
                  })
                }
                error={stepErrors.gender}
                required
                options={[
                  { value: 'female', label: 'Female' },
                  { value: 'male', label: 'Male' },
                  { value: 'other', label: 'Other' },
                ]}
              />
              <Input
                type="tel"
                label={t('application.fields.phone')}
                value={personal.phone}
                onChange={(e) => setPersonal({ ...personal, phone: e.target.value })}
                error={stepErrors.phone}
                required
              />
              <Input
                type="email"
                label={t('application.fields.email')}
                value={personal.email}
                onChange={(e) => setPersonal({ ...personal, email: e.target.value })}
                error={stepErrors.email}
                required
              />
              <div className="sm:col-span-2">
                <Input
                  variant="textarea"
                  label={t('application.fields.address')}
                  value={personal.address}
                  onChange={(e) => setPersonal({ ...personal, address: e.target.value })}
                  error={stepErrors.address}
                  rows={2}
                  required
                />
              </div>
              <Input
                label={t('application.fields.city')}
                value={personal.city || ''}
                onChange={(e) => setPersonal({ ...personal, city: e.target.value })}
              />
              <div className="grid grid-cols-2 gap-3">
                <Input
                  label={t('application.fields.state')}
                  value={personal.state || ''}
                  onChange={(e) => setPersonal({ ...personal, state: e.target.value })}
                />
                <Input
                  label={t('application.fields.pincode')}
                  value={personal.pincode || ''}
                  onChange={(e) => setPersonal({ ...personal, pincode: e.target.value })}
                />
              </div>
            </div>
          )}

          {currentStep === 1 && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <Input
                label={t('application.fields.board')}
                placeholder="e.g., CBSE / Anna University"
                value={education.board}
                onChange={(e) => setEducation({ ...education, board: e.target.value })}
                error={stepErrors.board}
                required
              />
              <Input
                label={t('application.fields.institution')}
                placeholder="e.g., College of Engineering, Guindy"
                value={education.institution}
                onChange={(e) => setEducation({ ...education, institution: e.target.value })}
                error={stepErrors.institution}
                required
              />
              <Input
                label={t('application.fields.course')}
                placeholder="e.g., B.E. Computer Science & Engineering"
                value={education.course}
                onChange={(e) => setEducation({ ...education, course: e.target.value })}
                error={stepErrors.course}
                required
              />
              <Input
                type="number"
                label={t('application.fields.passingYear')}
                placeholder="2026"
                value={education.passing_year}
                onChange={(e) => setEducation({ ...education, passing_year: e.target.value })}
                error={stepErrors.passing_year}
                required
              />
              <Select
                label={t('application.fields.marksType')}
                value={education.marks_type}
                onChange={(val) =>
                  setEducation({
                    ...education,
                    marks_type: val as EducationDetails['marks_type'],
                  })
                }
                options={[
                  { value: 'percentage', label: 'Percentage (%)' },
                  { value: 'cgpa', label: 'CGPA (out of 10)' },
                ]}
              />
              <Input
                label={t('application.fields.marksValue')}
                placeholder={education.marks_type === 'cgpa' ? 'e.g., 8.75' : 'e.g., 91.5%'}
                value={education.marks_value}
                onChange={(e) => setEducation({ ...education, marks_value: e.target.value })}
                error={stepErrors.marks_value}
                required
              />
            </div>
          )}

          {currentStep === 2 && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <Input
                type="number"
                label={t('application.fields.familyIncome')}
                placeholder="e.g., 450000"
                value={financial.family_income}
                onChange={(e) =>
                  setFinancial({
                    ...financial,
                    family_income: e.target.value === '' ? '' : Number(e.target.value),
                  })
                }
                helperText="Should match your official Income Certificate"
                error={stepErrors.family_income}
                required
              />
              <Input
                type="number"
                label={t('application.fields.loanAmount')}
                placeholder="e.g., 800000"
                value={financial.loan_amount}
                onChange={(e) =>
                  setFinancial({
                    ...financial,
                    loan_amount: e.target.value === '' ? '' : Number(e.target.value),
                  })
                }
                error={stepErrors.loan_amount}
                required
              />
              <Input
                label={t('application.fields.coApplicantName')}
                placeholder="Parent or guardian name"
                value={financial.co_applicant_name || ''}
                onChange={(e) =>
                  setFinancial({ ...financial, co_applicant_name: e.target.value })
                }
              />
              <Input
                label={t('application.fields.loanPurpose')}
                value={financial.loan_purpose || ''}
                onChange={(e) => setFinancial({ ...financial, loan_purpose: e.target.value })}
              />
            </div>
          )}

          {currentStep === 3 && (
            <div className="space-y-4">
              {stepErrors.documents && (
                <div className="rounded-lg border border-danger-200 bg-danger-50 px-4 py-3 text-xs font-medium text-danger-700">
                  {stepErrors.documents}
                </div>
              )}

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {REQUIRED_DOCS.map((doc) => {
                  const uploaded = getDocForType(doc.type);
                  return (
                    <FileUploader
                      key={doc.type}
                      label={doc.label}
                      description={doc.description}
                      required
                      selectedFile={localFiles[doc.type] || null}
                      existingDocument={uploaded || null}
                      uploading={uploadingDocType === doc.type}
                      uploadProgress={uploadProgressMap[doc.type] || 0}
                      uploaded={Boolean(uploaded)}
                      onFileSelect={(file) => handleFileUpload(doc.type, file)}
                      onRemove={() => void handleRemoveDocument(doc.type)}
                    />
                  );
                })}
              </div>
            </div>
          )}

          {currentStep === 4 && (
            <div className="space-y-5">
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 text-xs space-y-1.5">
                  <p className="font-semibold text-slate-900 uppercase tracking-wider text-[11px]">
                    Personal Details
                  </p>
                  <p><span className="text-slate-500">Name:</span> {personal.full_name}</p>
                  <p><span className="text-slate-500">Father:</span> {personal.father_name}</p>
                  <p><span className="text-slate-500">DOB:</span> {personal.dob}</p>
                  <p><span className="text-slate-500">Phone:</span> {personal.phone}</p>
                  <p><span className="text-slate-500">Address:</span> {personal.address}</p>
                </div>

                <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 text-xs space-y-1.5">
                  <p className="font-semibold text-slate-900 uppercase tracking-wider text-[11px]">
                    Education Details
                  </p>
                  <p><span className="text-slate-500">Board/Univ:</span> {education.board}</p>
                  <p><span className="text-slate-500">Institution:</span> {education.institution}</p>
                  <p><span className="text-slate-500">Course:</span> {education.course}</p>
                  <p><span className="text-slate-500">Passing Year:</span> {education.passing_year}</p>
                  <p>
                    <span className="text-slate-500">Score:</span> {education.marks_value} ({education.marks_type})
                  </p>
                </div>

                <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 text-xs space-y-1.5">
                  <p className="font-semibold text-slate-900 uppercase tracking-wider text-[11px]">
                    Financial Details
                  </p>
                  <p>
                    <span className="text-slate-500">Annual Income:</span>{' '}
                    {formatCurrency(financial.family_income)}
                  </p>
                  <p>
                    <span className="text-slate-500">Loan Amount:</span>{' '}
                    <span className="font-semibold text-primary-700">
                      {formatCurrency(financial.loan_amount)}
                    </span>
                  </p>
                  <p>
                    <span className="text-slate-500">Co-Applicant:</span>{' '}
                    {financial.co_applicant_name || '—'}
                  </p>
                  <p>
                    <span className="text-slate-500">Purpose:</span>{' '}
                    {financial.loan_purpose || '—'}
                  </p>
                </div>
              </div>

              <div className="rounded-xl border border-slate-200 p-4">
                <p className="mb-2.5 text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Uploaded Documents
                </p>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  {REQUIRED_DOCS.map((req) => {
                    const doc = getDocForType(req.type);
                    const file = localFiles[req.type];
                    return (
                      <div
                        key={req.type}
                        className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2 text-xs"
                      >
                        <span className="font-medium text-slate-800">
                          {formatDocumentType(req.type)}
                        </span>
                        {doc || file ? (
                          <span className="inline-flex items-center gap-1 font-medium text-success-700">
                            <CheckCircle2 className="h-3.5 w-3.5" />
                            {doc?.file_name || file?.name}
                          </span>
                        ) : (
                          <span className="text-danger-600 font-medium">Missing</span>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>

              <label className="flex items-start gap-3 rounded-xl border border-slate-200 bg-primary-50/40 p-4 cursor-pointer">
                <input
                  type="checkbox"
                  checked={consentAccepted}
                  onChange={(e) => {
                    setConsentAccepted(e.target.checked);
                    setStepErrors((prev) => {
                      const next = { ...prev };
                      delete next.consent;
                      return next;
                    });
                  }}
                  className="mt-0.5 h-4 w-4 rounded border-slate-300 text-primary-600 focus:ring-primary-500"
                />
                <span className="text-xs leading-relaxed text-slate-700">
                  {t('application.consentLabel')}
                </span>
              </label>
              {stepErrors.consent && (
                <p className="form-error-text">{stepErrors.consent}</p>
              )}
            </div>
          )}
        </CardBody>

        <CardFooter className="flex-wrap">
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              disabled={currentStep === 0}
              leftIcon={<ArrowLeft className="h-4 w-4" />}
              onClick={() => setCurrentStep((prev) => Math.max(0, prev - 1))}
            >
              {t('common.back')}
            </Button>

            <Button
              variant="secondary"
              loading={isSaving}
              leftIcon={<Save className="h-4 w-4" />}
              onClick={() => void handleSaveDraft()}
            >
              {t('application.saveDraft')}
            </Button>
          </div>

          <div>
            {currentStep < steps.length - 1 ? (
              <Button
                rightIcon={<ArrowRight className="h-4 w-4" />}
                onClick={() => void handleNext()}
                loading={isSaving}
              >
                {t('common.next')}
              </Button>
            ) : (
              <Button
                variant="success"
                loading={submitApplication.isPending || isSaving}
                leftIcon={<Send className="h-4 w-4" />}
                onClick={() => void handleFinalSubmit()}
              >
                {t('application.submitApplication')}
              </Button>
            )}
          </div>
        </CardFooter>
      </Card>
    </div>
  );
};
