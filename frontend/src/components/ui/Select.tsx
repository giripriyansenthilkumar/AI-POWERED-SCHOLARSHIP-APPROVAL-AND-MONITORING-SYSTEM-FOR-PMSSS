import React, { useEffect, useId, useMemo, useRef, useState } from 'react';
import { Check, ChevronDown, Search, X } from 'lucide-react';
import { cn } from '@/lib/utils';

export interface SelectOption {
  value: string;
  label: string;
  description?: string;
  disabled?: boolean;
}

interface BaseSelectProps {
  label?: string;
  options: SelectOption[];
  searchable?: boolean;
  placeholder?: string;
  error?: string;
  helperText?: string;
  clearable?: boolean;
  disabled?: boolean;
  required?: boolean;
  className?: string;
}

interface SingleSelectProps extends BaseSelectProps {
  multiple?: false;
  value: string;
  onChange: (value: string) => void;
}

interface MultiSelectProps extends BaseSelectProps {
  multiple: true;
  value: string[];
  onChange: (value: string[]) => void;
}

export type SelectProps = SingleSelectProps | MultiSelectProps;

export const Select: React.FC<SelectProps> = (props) => {
  const {
    label,
    options,
    searchable = false,
    placeholder = 'Select option...',
    error,
    helperText,
    clearable = false,
    disabled = false,
    required = false,
    className,
  } = props;

  const id = useId();
  const containerRef = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [searchTerm, setSearchTerm] = useState('');

  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    const handleEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false);
    };

    document.addEventListener('mousedown', handleClickOutside);
    window.addEventListener('keydown', handleEscape);
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
      window.removeEventListener('keydown', handleEscape);
    };
  }, []);

  const filteredOptions = useMemo(() => {
    const q = searchTerm.trim().toLowerCase();
    if (!q) return options;
    return options.filter(
      (opt) =>
        opt.label.toLowerCase().includes(q) ||
        opt.value.toLowerCase().includes(q) ||
        opt.description?.toLowerCase().includes(q)
    );
  }, [options, searchTerm]);

  const selectedValues = props.multiple ? props.value : props.value ? [props.value] : [];
  const selectedOptions = options.filter((opt) => selectedValues.includes(opt.value));

  const handleSelectOption = (opt: SelectOption) => {
    if (opt.disabled) return;
    if (props.multiple) {
      const exists = props.value.includes(opt.value);
      const next = exists
        ? props.value.filter((v) => v !== opt.value)
        : [...props.value, opt.value];
      props.onChange(next);
    } else {
      props.onChange(opt.value);
      setOpen(false);
      setSearchTerm('');
    }
  };

  const handleClear = (e: React.MouseEvent) => {
    e.stopPropagation();
    if (props.multiple) {
      props.onChange([]);
    } else {
      props.onChange('');
    }
  };

  return (
    <div ref={containerRef} className={cn('relative w-full', className)}>
      {label && (
        <label htmlFor={id} className="form-label">
          {label}
          {required && <span className="ml-1 text-danger-500">*</span>}
        </label>
      )}

      <div
        id={id}
        role="combobox"
        aria-expanded={open}
        aria-haspopup="listbox"
        tabIndex={disabled ? -1 : 0}
        onClick={() => {
          if (!disabled) setOpen((prev) => !prev);
        }}
        onKeyDown={(e) => {
          if (!disabled && (e.key === 'Enter' || e.key === ' ')) {
            e.preventDefault();
            setOpen((prev) => !prev);
          }
        }}
        className={cn(
          'flex min-h-[42px] w-full cursor-pointer items-center justify-between gap-2 rounded-lg border bg-white px-3 py-1.5 text-sm shadow-sm transition-colors',
          open
            ? 'border-primary-500 ring-2 ring-primary-500/20'
            : 'border-slate-300 hover:border-slate-400',
          error && 'border-danger-400',
          disabled && 'cursor-not-allowed bg-slate-100 opacity-60'
        )}
      >
        <div className="flex flex-1 flex-wrap items-center gap-1.5 min-w-0">
          {selectedOptions.length === 0 ? (
            <span className="text-slate-400 truncate">{placeholder}</span>
          ) : props.multiple ? (
            selectedOptions.map((opt) => (
              <span
                key={opt.value}
                className="inline-flex items-center gap-1 rounded-md bg-primary-50 px-2 py-0.5 text-xs font-medium text-primary-700 border border-primary-200"
              >
                <span>{opt.label}</span>
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    props.onChange(props.value.filter((v) => v !== opt.value));
                  }}
                  className="hover:text-primary-900"
                  aria-label={`Remove ${opt.label}`}
                >
                  <X className="h-3 w-3" />
                </button>
              </span>
            ))
          ) : (
            <span className="truncate text-slate-900">{selectedOptions[0]?.label}</span>
          )}
        </div>

        <div className="flex items-center gap-1 shrink-0">
          {clearable && selectedValues.length > 0 && !disabled && (
            <button
              type="button"
              onClick={handleClear}
              className="rounded p-0.5 text-slate-400 hover:bg-slate-100 hover:text-slate-600"
              aria-label="Clear selection"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
          <ChevronDown
            className={cn(
              'h-4 w-4 text-slate-400 transition-transform duration-150',
              open && 'rotate-180'
            )}
          />
        </div>
      </div>

      {open && (
        <div className="absolute z-40 mt-1.5 w-full overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xl">
          {searchable && (
            <div className="border-b border-slate-100 p-2">
              <div className="relative">
                <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
                <input
                  type="text"
                  value={searchTerm}
                  onChange={(e) => setSearchTerm(e.target.value)}
                  placeholder="Search..."
                  autoFocus
                  className="w-full rounded-md border border-slate-200 bg-slate-50 py-1.5 pl-8 pr-3 text-xs text-slate-900 placeholder:text-slate-400 focus:border-primary-500 focus:bg-white focus:outline-none"
                />
              </div>
            </div>
          )}

          <ul role="listbox" className="max-h-60 overflow-y-auto py-1">
            {filteredOptions.length === 0 ? (
              <li className="px-3.5 py-3 text-center text-xs text-slate-500">
                No matching options
              </li>
            ) : (
              filteredOptions.map((opt) => {
                const isSelected = selectedValues.includes(opt.value);
                return (
                  <li
                    key={opt.value}
                    role="option"
                    aria-selected={isSelected}
                    onClick={() => handleSelectOption(opt)}
                    className={cn(
                      'flex cursor-pointer items-center justify-between gap-2 px-3.5 py-2 text-sm transition-colors',
                      isSelected
                        ? 'bg-primary-50 text-primary-700 font-medium'
                        : 'text-slate-700 hover:bg-slate-50',
                      opt.disabled && 'cursor-not-allowed opacity-50'
                    )}
                  >
                    <div className="min-w-0">
                      <p className="truncate">{opt.label}</p>
                      {opt.description && (
                        <p className="truncate text-xs text-slate-400">{opt.description}</p>
                      )}
                    </div>
                    {isSelected && <Check className="h-4 w-4 text-primary-600 shrink-0" />}
                  </li>
                );
              })
            )}
          </ul>
        </div>
      )}

      {error && <p className="form-error-text">{error}</p>}
      {!error && helperText && <p className="form-helper-text">{helperText}</p>}
    </div>
  );
};
