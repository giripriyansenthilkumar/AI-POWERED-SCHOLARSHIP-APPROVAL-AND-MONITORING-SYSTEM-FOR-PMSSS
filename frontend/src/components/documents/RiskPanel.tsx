import React from 'react';
import {
  CheckCircle2,
  Copy,
  FileSearch,
  GitCompare,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Card, CardBody, CardHeader, CardTitle } from '@/components/ui/Card';
import { cn, formatDocumentType, formatPercentage, getRiskColor } from '@/lib/utils';
import type { RiskAssessment } from '@/types';

export interface RiskPanelProps {
  assessment?: RiskAssessment | null;
  className?: string;
}

const RiskGauge: React.FC<{ score: number }> = ({ score }) => {
  const clamped = Math.max(0, Math.min(1, score));
  const riskPalette = getRiskColor(clamped);
  const radius = 56;
  const circumference = Math.PI * radius;
  const strokeDashoffset = circumference * (1 - clamped);

  return (
    <div className="flex flex-col items-center">
      <svg viewBox="0 0 140 85" className="w-44 overflow-visible">
        <path
          d="M 14 72 A 56 56 0 0 1 126 72"
          fill="none"
          stroke="#e2e8f0"
          strokeWidth="12"
          strokeLinecap="round"
        />
        <path
          d="M 14 72 A 56 56 0 0 1 126 72"
          fill="none"
          stroke={riskPalette.stroke}
          strokeWidth="12"
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={strokeDashoffset}
          className="transition-all duration-500"
        />
        <text
          x="70"
          y="60"
          textAnchor="middle"
          className="fill-slate-900 font-display text-2xl font-bold"
        >
          {clamped.toFixed(2)}
        </text>
        <text
          x="70"
          y="76"
          textAnchor="middle"
          className="fill-slate-500 text-[10px] font-medium uppercase tracking-wider"
        >
          Risk Score (0–1)
        </text>
      </svg>
    </div>
  );
};

export const RiskPanel: React.FC<RiskPanelProps> = ({ assessment, className }) => {
  if (!assessment) {
    return (
      <Card padding="lg" className={className}>
        <p className="text-center text-sm text-slate-500">
          Risk assessment data is not yet available for this application.
        </p>
      </Card>
    );
  }

  const templatePct = Math.round(
    assessment.template_similarity.score <= 1
      ? assessment.template_similarity.score * 100
      : assessment.template_similarity.score
  );

  return (
    <div className={cn('space-y-4', className)}>
      {/* Overall Risk Score Gauge */}
      <Card>
        <CardHeader>
          <div>
            <CardTitle>Overall Risk Assessment</CardTitle>
            <p className="mt-0.5 text-xs text-slate-500">
              Aggregated score across OCR match, template authenticity, duplicates, and tamper checks
            </p>
          </div>
          <Badge variant={assessment.risk_level} size="md" />
        </CardHeader>
        <CardBody className="flex flex-col sm:flex-row items-center gap-6">
          <RiskGauge score={assessment.overall_score} />
          <div className="flex-1 space-y-2 text-sm text-slate-700">
            <div className="flex items-center gap-2 font-semibold text-slate-900">
              {assessment.overall_score >= 0.6 ? (
                <ShieldAlert className="h-4 w-4 text-danger-600" />
              ) : (
                <ShieldCheck className="h-4 w-4 text-success-600" />
              )}
              <span>Assessment Summary</span>
            </div>
            <p className="text-xs leading-relaxed text-slate-600">
              {assessment.summary_explanation}
            </p>
          </div>
        </CardBody>
      </Card>

      {/* Template Similarity Score */}
      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <FileSearch className="h-4 w-4 text-primary-600" />
            <CardTitle className="text-sm">Template Similarity</CardTitle>
          </div>
          <span className="font-mono text-sm font-bold text-slate-900">
            {templatePct}%
          </span>
        </CardHeader>
        <CardBody className="space-y-3">
          <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-100">
            <div
              className={cn(
                'h-full rounded-full transition-all',
                templatePct >= 80
                  ? 'bg-success-500'
                  : templatePct >= 60
                    ? 'bg-warning-500'
                    : 'bg-danger-500'
              )}
              style={{ width: `${Math.min(100, Math.max(0, templatePct))}%` }}
            />
          </div>
          <p className="text-xs text-slate-600">
            Matched reference template:{' '}
            <span className="font-semibold text-slate-900">
              {assessment.template_similarity.matched_template}
            </span>
          </p>
          <p className="text-xs leading-relaxed text-slate-500">
            {assessment.template_similarity.explanation}
          </p>

          {assessment.template_similarity.document_breakdown &&
            assessment.template_similarity.document_breakdown.length > 0 && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-1">
                {assessment.template_similarity.document_breakdown.map((doc) => (
                  <div
                    key={doc.document_type}
                    className="flex items-center justify-between rounded-lg border border-slate-100 bg-slate-50 px-3 py-2 text-xs"
                  >
                    <span className="font-medium text-slate-700">
                      {formatDocumentType(doc.document_type)}
                    </span>
                    <span className="font-mono font-semibold text-slate-900">
                      {formatPercentage(doc.score)}
                    </span>
                  </div>
                ))}
              </div>
            )}
        </CardBody>
      </Card>

      {/* Duplicate Matches */}
      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <Copy className="h-4 w-4 text-primary-600" />
            <CardTitle className="text-sm">Duplicate & Similarity Matches</CardTitle>
          </div>
          <Badge variant={assessment.duplicate_matches.length > 0 ? 'warning' : 'success'}>
            {assessment.duplicate_matches.length} found
          </Badge>
        </CardHeader>
        <CardBody>
          {assessment.duplicate_matches.length === 0 ? (
            <div className="flex items-center gap-2 text-xs text-success-700">
              <CheckCircle2 className="h-4 w-4 shrink-0" />
              <span>No duplicate or visually similar documents detected across prior submissions.</span>
            </div>
          ) : (
            <div className="space-y-2.5">
              {assessment.duplicate_matches.map((dup, idx) => (
                <div
                  key={`${dup.matched_document_id}-${idx}`}
                  className="rounded-lg border border-warning-200 bg-warning-50/50 p-3 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900">
                      {formatDocumentType(dup.document_type)} • App{' '}
                      {dup.matched_application_number || dup.matched_application_id}
                    </span>
                    <span className="font-mono font-semibold text-warning-800">
                      {formatPercentage(dup.similarity_score)} ({dup.match_method})
                    </span>
                  </div>
                  <p className="mt-1 text-slate-600">{dup.explanation}</p>
                </div>
              ))}
            </div>
          )}
        </CardBody>
      </Card>

      {/* Tamper Indicators */}
      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <ShieldAlert className="h-4 w-4 text-primary-600" />
            <CardTitle className="text-sm">Tamper & Forensic Indicators</CardTitle>
          </div>
          <Badge variant={assessment.tamper_indicators.length > 0 ? 'danger' : 'success'}>
            {assessment.tamper_indicators.length} signals
          </Badge>
        </CardHeader>
        <CardBody>
          {assessment.tamper_indicators.length === 0 ? (
            <div className="flex items-center gap-2 text-xs text-success-700">
              <CheckCircle2 className="h-4 w-4 shrink-0" />
              <span>No metadata anomalies, Error Level Analysis (ELA) artifacts, or font tampering detected.</span>
            </div>
          ) : (
            <div className="space-y-2.5">
              {assessment.tamper_indicators.map((ind) => (
                <div
                  key={ind.id}
                  className="rounded-lg border border-slate-200 bg-slate-50/70 p-3 text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900">{ind.indicator_type}</span>
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-slate-600">
                        Score: {ind.score.toFixed(2)}
                      </span>
                      <Badge variant={ind.severity} />
                    </div>
                  </div>
                  <p className="mt-1 leading-relaxed text-slate-600">{ind.explanation}</p>
                </div>
              ))}
            </div>
          )}
        </CardBody>
      </Card>

      {/* Cross-Document Consistency Matrix */}
      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <GitCompare className="h-4 w-4 text-primary-600" />
            <CardTitle className="text-sm">Cross-Document Consistency Matrix</CardTitle>
          </div>
        </CardHeader>
        <CardBody>
          {assessment.cross_document_checks.length === 0 ? (
            <p className="text-xs text-slate-500">
              No cross-document comparisons recorded yet.
            </p>
          ) : (
            <div className="space-y-2.5">
              {assessment.cross_document_checks.map((chk) => (
                <div
                  key={chk.id}
                  className="rounded-lg border border-slate-200 p-3 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <span className="font-semibold text-slate-900">{chk.field_name}</span>
                      <span className="ml-2 text-slate-500">
                        ({formatDocumentType(chk.source_doc)} ↔ {formatDocumentType(chk.target_doc)})
                      </span>
                    </div>
                    <Badge variant={chk.status} />
                  </div>
                  <div className="mt-2 grid grid-cols-1 sm:grid-cols-2 gap-2 rounded bg-slate-50 p-2">
                    <div>
                      <span className="text-[10px] uppercase text-slate-400">
                        {formatDocumentType(chk.source_doc)}
                      </span>
                      <p className="font-medium text-slate-800">{chk.source_value || '—'}</p>
                    </div>
                    <div>
                      <span className="text-[10px] uppercase text-slate-400">
                        {formatDocumentType(chk.target_doc)}
                      </span>
                      <p className="font-medium text-slate-800">{chk.target_value || '—'}</p>
                    </div>
                  </div>
                  <p className="mt-1.5 text-slate-600">{chk.explanation}</p>
                </div>
              ))}
            </div>
          )}
        </CardBody>
      </Card>
    </div>
  );
};
