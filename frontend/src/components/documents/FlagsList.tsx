import React, { useState } from 'react';
import {
  CheckCircle2,
  Flag,
  Image as ImageIcon,
  ShieldOff,
} from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Input } from '@/components/ui/Input';
import { Modal } from '@/components/ui/Modal';
import { EmptyState } from '@/components/ui/EmptyState';
import { cn, formatDateTime, formatDocumentType } from '@/lib/utils';
import type { VerificationFlag } from '@/types';

export interface FlagsListProps {
  flags: VerificationFlag[];
  canOverride?: boolean;
  onOverrideFlag?: (flagId: string, reason: string) => Promise<void> | void;
  overridingFlagId?: string | null;
  className?: string;
}

export const FlagsList: React.FC<FlagsListProps> = ({
  flags,
  canOverride = false,
  onOverrideFlag,
  overridingFlagId,
  className,
}) => {
  const [overrideTarget, setOverrideTarget] = useState<VerificationFlag | null>(null);
  const [overrideReason, setOverrideReason] = useState('');
  const [reasonError, setReasonError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [previewImageUrl, setPreviewImageUrl] = useState<string | null>(null);

  const openOverrideModal = (flag: VerificationFlag) => {
    setOverrideTarget(flag);
    setOverrideReason('');
    setReasonError(null);
  };

  const handleConfirmOverride = async () => {
    if (!overrideTarget || !onOverrideFlag) return;
    if (overrideReason.trim().length < 10) {
      setReasonError('Please enter a justification of at least 10 characters.');
      return;
    }

    setSubmitting(true);
    try {
      await onOverrideFlag(overrideTarget.id, overrideReason.trim());
      setOverrideTarget(null);
    } finally {
      setSubmitting(false);
    }
  };

  if (flags.length === 0) {
    return (
      <EmptyState
        icon={<CheckCircle2 className="h-6 w-6 text-success-600" />}
        title="No verification flags raised"
        description="All automated rules and forensic checks passed cleanly."
        className={className}
      />
    );
  }

  return (
    <div className={cn('space-y-3', className)}>
      {flags.map((flag) => (
        <div
          key={flag.id}
          className={cn(
            'rounded-xl border bg-white p-4 shadow-card transition-colors',
            flag.is_overridden
              ? 'border-slate-200 bg-slate-50/70 opacity-85'
              : flag.severity === 'CRITICAL' || flag.severity === 'HIGH'
                ? 'border-danger-200'
                : 'border-slate-200'
          )}
        >
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="space-y-1 min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant={flag.severity} />
                <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] font-medium text-slate-600">
                  {flag.code}
                </span>
                {flag.document_type && (
                  <span className="text-xs font-medium text-slate-500">
                    {formatDocumentType(flag.document_type)}
                  </span>
                )}
                {flag.is_overridden && (
                  <Badge variant="neutral">Overridden</Badge>
                )}
              </div>

              <h4 className="text-sm font-semibold text-slate-900">{flag.title}</h4>
              <p className="text-xs leading-relaxed text-slate-600">{flag.description}</p>
            </div>

            {canOverride && !flag.is_overridden && onOverrideFlag && (
              <Button
                variant="outline"
                size="sm"
                leftIcon={<ShieldOff className="h-3.5 w-3.5" />}
                loading={overridingFlagId === flag.id}
                onClick={() => openOverrideModal(flag)}
              >
                Override
              </Button>
            )}
          </div>

          {(flag.declared_value || flag.extracted_value) && (
            <div className="mt-3 grid grid-cols-1 sm:grid-cols-2 gap-2 rounded-lg bg-slate-50 p-2.5 text-xs">
              <div>
                <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                  Declared
                </span>
                <p className="mt-0.5 font-medium text-slate-800">
                  {flag.declared_value || '—'}
                </p>
              </div>
              <div>
                <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                  Extracted / Observed
                </span>
                <p className="mt-0.5 font-medium text-danger-700">
                  {flag.extracted_value || '—'}
                </p>
              </div>
            </div>
          )}

          {flag.evidence_urls && flag.evidence_urls.length > 0 && (
            <div className="mt-3">
              <p className="mb-1.5 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                <ImageIcon className="h-3.5 w-3.5" />
                <span>Visual Evidence</span>
              </p>
              <div className="flex flex-wrap gap-2">
                {flag.evidence_urls.map((url, idx) => (
                  <button
                    key={`${flag.id}-ev-${idx}`}
                    type="button"
                    onClick={() => setPreviewImageUrl(url)}
                    className="group relative overflow-hidden rounded-lg border border-slate-200 bg-slate-100"
                  >
                    <img
                      src={url}
                      alt={`Evidence ${idx + 1} for ${flag.title}`}
                      className="h-16 w-24 object-cover transition-transform group-hover:scale-105"
                    />
                  </button>
                ))}
              </div>
            </div>
          )}

          {flag.is_overridden && flag.override_reason && (
            <div className="mt-3 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs text-slate-600">
              <span className="font-semibold text-slate-800">Override reason:</span>{' '}
              {flag.override_reason}
              {(flag.overridden_by || flag.overridden_at) && (
                <span className="block mt-0.5 text-[11px] text-slate-400">
                  Overridden {flag.overridden_by ? `by ${flag.overridden_by}` : ''}{' '}
                  {flag.overridden_at ? `on ${formatDateTime(flag.overridden_at)}` : ''}
                </span>
              )}
            </div>
          )}
        </div>
      ))}

      {/* Officer Override Modal */}
      <Modal
        isOpen={Boolean(overrideTarget)}
        onClose={() => setOverrideTarget(null)}
        title={
          <span className="flex items-center gap-2">
            <Flag className="h-5 w-5 text-warning-600" />
            <span>Override Verification Flag</span>
          </span>
        }
        description={
          overrideTarget
            ? `Document a clear audit reason for overriding "${overrideTarget.title}".`
            : undefined
        }
        footer={
          <>
            <Button variant="outline" onClick={() => setOverrideTarget(null)}>
              Cancel
            </Button>
            <Button
              variant="warning"
              loading={submitting}
              onClick={() => void handleConfirmOverride()}
            >
              Confirm Override
            </Button>
          </>
        }
      >
        <div className="space-y-3">
          <div className="rounded-lg bg-slate-50 p-3 text-xs text-slate-600">
            <p className="font-semibold text-slate-800">{overrideTarget?.title}</p>
            <p className="mt-1">{overrideTarget?.description}</p>
          </div>

          <Input
            variant="textarea"
            label="Justification Comment"
            required
            rows={4}
            value={overrideReason}
            onChange={(e) => {
              setOverrideReason(e.target.value);
              if (reasonError) setReasonError(null);
            }}
            placeholder="Explain why this flag is benign or verified manually (e.g., spelling variant verified against father's PAN)..."
            error={reasonError || undefined}
          />
        </div>
      </Modal>

      {/* Evidence Image Zoom Modal */}
      <Modal
        isOpen={Boolean(previewImageUrl)}
        onClose={() => setPreviewImageUrl(null)}
        title="Forensic Evidence Preview"
        size="lg"
      >
        {previewImageUrl && (
          <img
            src={previewImageUrl}
            alt="Verification evidence"
            className="mx-auto max-h-[70vh] rounded-lg object-contain"
          />
        )}
      </Modal>
    </div>
  );
};
