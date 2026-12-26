import React from 'react';
import { ArrowDown, ArrowUp, ArrowUpDown } from 'lucide-react';
import { cn } from '@/lib/utils';
import { SkeletonTable } from './Skeleton';
import { EmptyState } from './EmptyState';

export interface TableColumn<T> {
  key: string;
  header: React.ReactNode;
  sortable?: boolean;
  sortKey?: string;
  align?: 'left' | 'center' | 'right';
  width?: string;
  className?: string;
  render: (item: T, index: number) => React.ReactNode;
}

export interface TableProps<T> {
  columns: TableColumn<T>[];
  data: T[];
  keyExtractor: (item: T, index: number) => string;
  onRowClick?: (item: T) => void;
  sortKey?: string;
  sortOrder?: 'asc' | 'desc';
  onSort?: (key: string) => void;
  loading?: boolean;
  emptyTitle?: string;
  emptyDescription?: string;
  emptyAction?: React.ReactNode;
  selectable?: boolean;
  selectedKeys?: string[];
  onSelectionChange?: (keys: string[]) => void;
  selectedRowKey?: string | null;
  rowClassName?: (item: T) => string;
  className?: string;
}

export function Table<T>({
  columns,
  data,
  keyExtractor,
  onRowClick,
  sortKey,
  sortOrder = 'asc',
  onSort,
  loading = false,
  emptyTitle = 'No records found',
  emptyDescription = 'Try adjusting your filters or search criteria.',
  emptyAction,
  selectable = false,
  selectedKeys = [],
  onSelectionChange,
  selectedRowKey,
  rowClassName,
  className,
}: TableProps<T>) {
  if (loading) {
    return <SkeletonTable rows={5} columns={columns.length + (selectable ? 1 : 0)} className={className} />;
  }

  if (data.length === 0) {
    return (
      <EmptyState
        title={emptyTitle}
        description={emptyDescription}
        action={emptyAction}
        className={className}
      />
    );
  }

  const allRowKeys = data.map((item, idx) => keyExtractor(item, idx));
  const allSelected =
    allRowKeys.length > 0 && allRowKeys.every((key) => selectedKeys.includes(key));
  const someSelected =
    !allSelected && allRowKeys.some((key) => selectedKeys.includes(key));

  const toggleAll = () => {
    if (!onSelectionChange) return;
    if (allSelected) {
      onSelectionChange(selectedKeys.filter((k) => !allRowKeys.includes(k)));
    } else {
      const merged = Array.from(new Set([...selectedKeys, ...allRowKeys]));
      onSelectionChange(merged);
    }
  };

  const toggleRow = (rowKey: string) => {
    if (!onSelectionChange) return;
    if (selectedKeys.includes(rowKey)) {
      onSelectionChange(selectedKeys.filter((k) => k !== rowKey));
    } else {
      onSelectionChange([...selectedKeys, rowKey]);
    }
  };

  return (
    <div className={cn('overflow-hidden rounded-xl border border-slate-200 bg-white shadow-card', className)}>
      <div className="overflow-x-auto">
        <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
          <thead className="bg-slate-50/90">
            <tr>
              {selectable && (
                <th className="w-11 px-4 py-3">
                  <input
                    type="checkbox"
                    checked={allSelected}
                    ref={(el) => {
                      if (el) el.indeterminate = someSelected;
                    }}
                    onChange={toggleAll}
                    aria-label="Select all rows"
                    className="h-4 w-4 rounded border-slate-300 text-primary-600 focus:ring-primary-500"
                  />
                </th>
              )}

              {columns.map((col) => {
                const resolvedSortKey = col.sortKey || col.key;
                const isSorted = col.sortable && sortKey === resolvedSortKey;
                const alignClass =
                  col.align === 'right'
                    ? 'text-right justify-end'
                    : col.align === 'center'
                      ? 'text-center justify-center'
                      : 'text-left justify-start';

                return (
                  <th
                    key={col.key}
                    style={col.width ? { width: col.width } : undefined}
                    className={cn(
                      'px-4 py-3 text-xs font-semibold uppercase tracking-wider text-slate-500 whitespace-nowrap',
                      col.align === 'right' && 'text-right',
                      col.align === 'center' && 'text-center',
                      col.className
                    )}
                  >
                    {col.sortable && onSort ? (
                      <button
                        type="button"
                        onClick={() => onSort(resolvedSortKey)}
                        className={cn(
                          'inline-flex items-center gap-1.5 font-semibold uppercase tracking-wider text-slate-600 hover:text-slate-900 focus:outline-none',
                          alignClass
                        )}
                      >
                        <span>{col.header}</span>
                        {isSorted ? (
                          sortOrder === 'asc' ? (
                            <ArrowUp className="h-3.5 w-3.5 text-primary-600" />
                          ) : (
                            <ArrowDown className="h-3.5 w-3.5 text-primary-600" />
                          )
                        ) : (
                          <ArrowUpDown className="h-3.5 w-3.5 text-slate-400" />
                        )}
                      </button>
                    ) : (
                      col.header
                    )}
                  </th>
                );
              })}
            </tr>
          </thead>

          <tbody className="divide-y divide-slate-100 bg-white">
            {data.map((item, idx) => {
              const rowKey = keyExtractor(item, idx);
              const isChecked = selectedKeys.includes(rowKey);
              const isHighlighted = selectedRowKey === rowKey;

              return (
                <tr
                  key={rowKey}
                  onClick={onRowClick ? () => onRowClick(item) : undefined}
                  className={cn(
                    'transition-colors',
                    onRowClick && 'cursor-pointer hover:bg-slate-50/90',
                    isHighlighted && 'bg-primary-50/60 hover:bg-primary-50',
                    isChecked && !isHighlighted && 'bg-primary-50/30',
                    rowClassName?.(item)
                  )}
                >
                  {selectable && (
                    <td
                      className="w-11 px-4 py-3"
                      onClick={(e) => e.stopPropagation()}
                    >
                      <input
                        type="checkbox"
                        checked={isChecked}
                        onChange={() => toggleRow(rowKey)}
                        aria-label={`Select row ${rowKey}`}
                        className="h-4 w-4 rounded border-slate-300 text-primary-600 focus:ring-primary-500"
                      />
                    </td>
                  )}

                  {columns.map((col) => (
                    <td
                      key={col.key}
                      className={cn(
                        'px-4 py-3.5 text-slate-700 align-middle',
                        col.align === 'right' && 'text-right',
                        col.align === 'center' && 'text-center',
                        col.className
                      )}
                    >
                      {col.render(item, idx)}
                    </td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
