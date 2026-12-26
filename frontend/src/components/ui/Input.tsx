import React, { useId, useState } from 'react';
import { Eye, EyeOff } from 'lucide-react';
import { cn } from '@/lib/utils';

export type InputVariant = 'text' | 'email' | 'password' | 'number' | 'textarea' | 'date' | 'tel';

export interface InputProps
  extends Omit<React.InputHTMLAttributes<HTMLInputElement | HTMLTextAreaElement>, 'type'> {
  label?: string;
  error?: string;
  helperText?: string;
  leftIcon?: React.ReactNode;
  rightIcon?: React.ReactNode;
  variant?: InputVariant;
  type?: InputVariant;
  rows?: number;
  containerClassName?: string;
}

export const Input = React.forwardRef<HTMLInputElement | HTMLTextAreaElement, InputProps>(
  (
    {
      label,
      error,
      helperText,
      leftIcon,
      rightIcon,
      variant,
      type,
      rows = 3,
      className,
      containerClassName,
      id,
      required,
      ...props
    },
    ref
  ) => {
    const generatedId = useId();
    const inputId = id || generatedId;
    const resolvedVariant: InputVariant = variant || type || 'text';
    const [showPassword, setShowPassword] = useState(false);

    const isTextarea = resolvedVariant === 'textarea';
    const isPassword = resolvedVariant === 'password';
    const inputType = isPassword ? (showPassword ? 'text' : 'password') : resolvedVariant;

    const baseInputClass = cn(
      'form-input',
      leftIcon && 'pl-10',
      (rightIcon || isPassword) && 'pr-10',
      error && 'form-input-error',
      className
    );

    return (
      <div className={cn('w-full', containerClassName)}>
        {label && (
          <label htmlFor={inputId} className="form-label">
            {label}
            {required && <span className="ml-1 text-danger-500">*</span>}
          </label>
        )}

        <div className="relative">
          {leftIcon && (
            <span
              className={cn(
                'pointer-events-none absolute left-3 text-slate-400',
                isTextarea ? 'top-3' : 'top-1/2 -translate-y-1/2'
              )}
            >
              {leftIcon}
            </span>
          )}

          {isTextarea ? (
            <textarea
              ref={ref as React.Ref<HTMLTextAreaElement>}
              id={inputId}
              rows={rows}
              required={required}
              aria-invalid={Boolean(error)}
              className={cn(baseInputClass, 'resize-y min-h-[84px]')}
              {...(props as React.TextareaHTMLAttributes<HTMLTextAreaElement>)}
            />
          ) : (
            <input
              ref={ref as React.Ref<HTMLInputElement>}
              id={inputId}
              type={inputType}
              required={required}
              aria-invalid={Boolean(error)}
              className={baseInputClass}
              {...(props as React.InputHTMLAttributes<HTMLInputElement>)}
            />
          )}

          {isPassword && (
            <button
              type="button"
              onClick={() => setShowPassword((prev) => !prev)}
              className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600 focus:outline-none"
              aria-label={showPassword ? 'Hide password' : 'Show password'}
              tabIndex={-1}
            >
              {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
            </button>
          )}

          {!isPassword && rightIcon && (
            <span
              className={cn(
                'pointer-events-none absolute right-3 text-slate-400',
                isTextarea ? 'top-3' : 'top-1/2 -translate-y-1/2'
              )}
            >
              {rightIcon}
            </span>
          )}
        </div>

        {error && <p className="form-error-text">{error}</p>}
        {!error && helperText && <p className="form-helper-text">{helperText}</p>}
      </div>
    );
  }
);

Input.displayName = 'Input';
