import React from 'react';
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Clock,
  FileEdit,
  ShieldAlert,
  Sparkles,
  XCircle,
} from 'lucide-react';
import { cn } from '@/lib/utils';
import type { ApplicationStatus, FlagSeverity, MatchStatus, RiskLevel } from '@/types';

export type BadgeVariant =
  | MatchStatus
  | RiskLevel
  | FlagSeverity
  | ApplicationStatus
  | 'primary'
  | 'success'
  | 'warning'
  | 'danger'
  | 'neutral';

export interface BadgeProps {
  variant?: BadgeVariant;
  children?: React.ReactNode;
  size?: 'sm' | 'md';
  showIcon?: boolean;
  className?: string;
}

interface VariantStyle {
  classes: string;
  icon: React.ComponentType<{ className?: string }>;
  defaultLabel: string;
}

const VARIANT_MAP: Record<string, VariantStyle> = {
  MATCH: {
    classes: 'bg-success-50 text-success-700 border-success-200',
    icon: CheckCircle2,
    defaultLabel: 'Match',
  },
  REVIEW: {
    classes: 'bg-warning-50 text-warning-800 border-warning-200',
    icon: AlertTriangle,
    defaultLabel: 'Review',
  },
  MISMATCH: {
    classes: 'bg-danger-50 text-danger-700 border-danger-200',
    icon: XCircle,
    defaultLabel: 'Mismatch',
  },
  LOW: {
    classes: 'bg-success-50 text-success-700 border-success-200',
    icon: CheckCircle2,
    defaultLabel: 'Low Risk',
  },
  MEDIUM: {
    classes: 'bg-warning-50 text-warning-800 border-warning-200',
    icon: AlertTriangle,
    defaultLabel: 'Medium Risk',
  },
  HIGH: {
    classes: 'bg-danger-50 text-danger-700 border-danger-200',
    icon: AlertCircle,
    defaultLabel: 'High Risk',
  },
  CRITICAL: {
    classes: 'bg-danger-100 text-danger-800 border-danger-300',
    icon: ShieldAlert,
    defaultLabel: 'Critical Risk',
  },
  DRAFT: {
    classes: 'bg-slate-100 text-slate-700 border-slate-200',
    icon: FileEdit,
    defaultLabel: 'Draft',
  },
  SUBMITTED: {
    classes: 'bg-primary-50 text-primary-700 border-primary-200',
    icon: Clock,
    defaultLabel: 'Submitted',
  },
  PROCESSING: {
    classes: 'bg-primary-50 text-primary-700 border-primary-200',
    icon: Sparkles,
    defaultLabel: 'Processing',
  },
  AUTO_VERIFIED: {
    classes: 'bg-success-50 text-success-700 border-success-200',
    icon: CheckCircle2,
    defaultLabel: 'Auto Verified',
  },
  NEEDS_REVIEW: {
    classes: 'bg-warning-50 text-warning-800 border-warning-200',
    icon: AlertTriangle,
    defaultLabel: 'Needs Review',
  },
  CORRECTION_REQUIRED: {
    classes: 'bg-warning-50 text-warning-800 border-warning-200',
    icon: AlertCircle,
    defaultLabel: 'Correction Required',
  },
  APPROVED: {
    classes: 'bg-success-50 text-success-700 border-success-200',
    icon: CheckCircle2,
    defaultLabel: 'Approved',
  },
  REJECTED: {
    classes: 'bg-danger-50 text-danger-700 border-danger-200',
    icon: XCircle,
    defaultLabel: 'Rejected',
  },
  primary: {
    classes: 'bg-primary-50 text-primary-700 border-primary-200',
    icon: Sparkles,
    defaultLabel: 'Info',
  },
  success: {
    classes: 'bg-success-50 text-success-700 border-success-200',
    icon: CheckCircle2,
    defaultLabel: 'Success',
  },
  warning: {
    classes: 'bg-warning-50 text-warning-800 border-warning-200',
    icon: AlertTriangle,
    defaultLabel: 'Warning',
  },
  danger: {
    classes: 'bg-danger-50 text-danger-700 border-danger-200',
    icon: XCircle,
    defaultLabel: 'Danger',
  },
  neutral: {
    classes: 'bg-slate-100 text-slate-700 border-slate-200',
    icon: Clock,
    defaultLabel: 'Neutral',
  },
};

export const Badge: React.FC<BadgeProps> = ({
  variant = 'neutral',
  children,
  size = 'sm',
  showIcon = true,
  className,
}) => {
  const config = VARIANT_MAP[variant] || VARIANT_MAP.neutral;
  const Icon = config.icon;

  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded-full border font-medium whitespace-nowrap',
        size === 'sm' ? 'px-2.5 py-0.5 text-xs' : 'px-3 py-1 text-sm',
        config.classes,
        className
      )}
    >
      {showIcon && <Icon className={cn(size === 'sm' ? 'h-3.5 w-3.5' : 'h-4 w-4', 'shrink-0')} />}
      <span>{children ?? config.defaultLabel}</span>
    </span>
  );
};
