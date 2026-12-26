import React from 'react';
import { cn } from '@/lib/utils';

export interface CardProps extends React.HTMLAttributes<HTMLDivElement> {
  hover?: boolean;
  padding?: 'none' | 'sm' | 'md' | 'lg';
}

export const Card: React.FC<CardProps> = ({
  hover = false,
  padding = 'none',
  className,
  children,
  ...props
}) => {
  const padClass =
    padding === 'sm'
      ? 'p-4'
      : padding === 'md'
        ? 'p-5'
        : padding === 'lg'
          ? 'p-6'
          : '';

  return (
    <div
      className={cn(
        'rounded-xl border border-slate-200 bg-white shadow-card',
        hover && 'transition-all duration-200 hover:shadow-card-hover hover:border-slate-300',
        padClass,
        className
      )}
      {...props}
    >
      {children}
    </div>
  );
};

export const CardHeader: React.FC<React.HTMLAttributes<HTMLDivElement>> = ({
  className,
  children,
  ...props
}) => (
  <div
    className={cn(
      'flex items-start justify-between gap-4 border-b border-slate-100 px-5 py-4',
      className
    )}
    {...props}
  >
    {children}
  </div>
);

export const CardTitle: React.FC<React.HTMLAttributes<HTMLHeadingElement>> = ({
  className,
  children,
  ...props
}) => (
  <h3 className={cn('text-base font-semibold text-slate-900', className)} {...props}>
    {children}
  </h3>
);

export const CardDescription: React.FC<React.HTMLAttributes<HTMLParagraphElement>> = ({
  className,
  children,
  ...props
}) => (
  <p className={cn('mt-0.5 text-sm text-slate-500', className)} {...props}>
    {children}
  </p>
);

export const CardBody: React.FC<React.HTMLAttributes<HTMLDivElement>> = ({
  className,
  children,
  ...props
}) => (
  <div className={cn('px-5 py-4', className)} {...props}>
    {children}
  </div>
);

export const CardFooter: React.FC<React.HTMLAttributes<HTMLDivElement>> = ({
  className,
  children,
  ...props
}) => (
  <div
    className={cn(
      'flex items-center justify-between gap-3 border-t border-slate-100 bg-slate-50/70 px-5 py-3.5 rounded-b-xl',
      className
    )}
    {...props}
  >
    {children}
  </div>
);
