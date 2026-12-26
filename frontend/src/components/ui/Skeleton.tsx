import React from 'react';
import { cn } from '@/lib/utils';

export interface SkeletonProps extends React.HTMLAttributes<HTMLDivElement> {
  rounded?: 'sm' | 'md' | 'lg' | 'full';
}

export const Skeleton: React.FC<SkeletonProps> = ({
  rounded = 'md',
  className,
  ...props
}) => {
  const radiusClass =
    rounded === 'sm'
      ? 'rounded'
      : rounded === 'lg'
        ? 'rounded-xl'
        : rounded === 'full'
          ? 'rounded-full'
          : 'rounded-md';

  return (
    <div
      className={cn('animate-pulse bg-slate-200/80', radiusClass, className)}
      aria-hidden="true"
      {...props}
    />
  );
};

export const SkeletonText: React.FC<{ lines?: number; className?: string }> = ({
  lines = 3,
  className,
}) => (
  <div className={cn('space-y-2.5', className)}>
    {Array.from({ length: lines }).map((_, idx) => (
      <Skeleton
        key={idx}
        className={cn('h-3.5', idx === lines - 1 ? 'w-3/5' : 'w-full')}
      />
    ))}
  </div>
);

export const SkeletonCard: React.FC<{ className?: string }> = ({ className }) => (
  <div
    className={cn(
      'rounded-xl border border-slate-200 bg-white p-5 shadow-card space-y-4',
      className
    )}
  >
    <div className="flex items-center justify-between gap-4">
      <Skeleton className="h-5 w-40" />
      <Skeleton rounded="full" className="h-6 w-24" />
    </div>
    <SkeletonText lines={2} />
    <div className="flex items-center justify-between pt-2 border-t border-slate-100">
      <Skeleton className="h-4 w-28" />
      <Skeleton className="h-8 w-24" />
    </div>
  </div>
);

export const SkeletonTable: React.FC<{
  rows?: number;
  columns?: number;
  className?: string;
}> = ({ rows = 5, columns = 5, className }) => (
  <div
    className={cn(
      'overflow-hidden rounded-xl border border-slate-200 bg-white',
      className
    )}
  >
    <div className="border-b border-slate-200 bg-slate-50 px-4 py-3 flex gap-4">
      {Array.from({ length: columns }).map((_, idx) => (
        <Skeleton key={idx} className="h-4 flex-1" />
      ))}
    </div>
    <div className="divide-y divide-slate-100">
      {Array.from({ length: rows }).map((_, rowIdx) => (
        <div key={rowIdx} className="px-4 py-3.5 flex items-center gap-4">
          {Array.from({ length: columns }).map((_, colIdx) => (
            <Skeleton
              key={colIdx}
              className={cn('h-4 flex-1', colIdx === 0 && 'max-w-[140px]')}
            />
          ))}
        </div>
      ))}
    </div>
  </div>
);
