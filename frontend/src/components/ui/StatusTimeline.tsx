import React from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Circle,
  Loader2,
  XCircle,
} from 'lucide-react';
import { cn, formatDateTime } from '@/lib/utils';
import type { TimelineStage } from '@/types';

export interface StatusTimelineProps {
  stages: TimelineStage[];
  compact?: boolean;
  className?: string;
}

export const StatusTimeline: React.FC<StatusTimelineProps> = ({
  stages,
  compact = false,
  className,
}) => {
  if (stages.length === 0) {
    return (
      <p className="text-sm text-slate-500 py-4 text-center">
        No pipeline stages recorded yet.
      </p>
    );
  }

  return (
    <ol className={cn('relative space-y-0', className)}>
      {stages.map((stage, index) => {
        const isLast = index === stages.length - 1;

        let iconNode: React.ReactNode;
        let dotBg = 'bg-slate-100 text-slate-400 border-slate-300';
        let lineBg = 'bg-slate-200';

        switch (stage.status) {
          case 'completed':
            iconNode = <CheckCircle2 className="h-4 w-4 text-success-600" />;
            dotBg = 'bg-success-50 border-success-300';
            lineBg = 'bg-success-300';
            break;
          case 'current':
            iconNode = <Loader2 className="h-4 w-4 animate-spin text-primary-600" />;
            dotBg = 'bg-primary-50 border-primary-400 ring-4 ring-primary-100';
            lineBg = 'bg-slate-200';
            break;
          case 'warning':
            iconNode = <AlertTriangle className="h-4 w-4 text-warning-600" />;
            dotBg = 'bg-warning-50 border-warning-300';
            lineBg = 'bg-warning-200';
            break;
          case 'error':
            iconNode = <XCircle className="h-4 w-4 text-danger-600" />;
            dotBg = 'bg-danger-50 border-danger-300';
            lineBg = 'bg-danger-200';
            break;
          case 'pending':
          default:
            iconNode = <Circle className="h-3.5 w-3.5 text-slate-400" />;
            dotBg = 'bg-white border-slate-300';
            lineBg = 'bg-slate-200';
            break;
        }

        return (
          <li key={stage.id} className={cn('relative flex gap-3.5', !isLast && (compact ? 'pb-4' : 'pb-6'))}>
            {!isLast && (
              <span
                className={cn('absolute left-4 top-8 -bottom-1 w-0.5 -translate-x-1/2', lineBg)}
                aria-hidden="true"
              />
            )}

            <div
              className={cn(
                'relative z-10 flex h-8 w-8 shrink-0 items-center justify-center rounded-full border',
                dotBg
              )}
            >
              {iconNode}
            </div>

            <div className="min-w-0 flex-1 pt-0.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  {stage.stage_code && (
                    <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-slate-600">
                      {stage.stage_code}
                    </span>
                  )}
                  <p
                    className={cn(
                      'text-sm font-medium',
                      stage.status === 'pending' ? 'text-slate-500' : 'text-slate-900'
                    )}
                  >
                    {stage.title}
                  </p>
                </div>

                {stage.timestamp && (
                  <time className="text-xs text-slate-500 tabular-nums">
                    {formatDateTime(stage.timestamp)}
                  </time>
                )}
              </div>

              {stage.description && (
                <p className="mt-1 text-xs leading-relaxed text-slate-600">
                  {stage.description}
                </p>
              )}

              {(stage.actor || stage.duration_ms !== undefined) && (
                <div className="mt-1.5 flex flex-wrap items-center gap-3 text-[11px] text-slate-500">
                  {stage.actor && <span>By: {stage.actor}</span>}
                  {stage.duration_ms !== null && stage.duration_ms !== undefined && (
                    <span className="font-mono">
                      {(stage.duration_ms / 1000).toFixed(2)}s
                    </span>
                  )}
                </div>
              )}
            </div>
          </li>
        );
      })}
    </ol>
  );
};
