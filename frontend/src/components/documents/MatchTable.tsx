import React, { useMemo } from 'react';
import { Crosshair } from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Table, type TableColumn } from '@/components/ui/Table';
import { cn, formatPercentage } from '@/lib/utils';
import type { ExtractedField, MatchStatus } from '@/types';

export interface MatchTableProps {
  fields: ExtractedField[];
  selectedFieldId?: string | null;
  onSelectField?: (field: ExtractedField) => void;
  loading?: boolean;
  className?: string;
}

const STATUS_PRIORITY: Record<MatchStatus, number> = {
  MISMATCH: 0,
  REVIEW: 1,
  MATCH: 2,
};

export const MatchTable: React.FC<MatchTableProps> = ({
  fields,
  selectedFieldId,
  onSelectField,
  loading = false,
  className,
}) => {
  const sortedFields = useMemo(() => {
    return [...fields].sort((a, b) => {
      const priorityDiff =
        (STATUS_PRIORITY[a.status] ?? 9) - (STATUS_PRIORITY[b.status] ?? 9);
      if (priorityDiff !== 0) return priorityDiff;
      return a.match_score - b.match_score;
    });
  }, [fields]);

  const columns: TableColumn<ExtractedField>[] = [
    {
      key: 'field',
      header: 'Field',
      render: (item) => (
        <div className="flex items-center gap-2">
          <div>
            <p className="font-medium text-slate-900">
              {item.field_label || item.field_name}
            </p>
            {item.bbox && (
              <span className="inline-flex items-center gap-1 text-[11px] text-primary-600">
                <Crosshair className="h-3 w-3" />
                Click to locate
              </span>
            )}
          </div>
        </div>
      ),
    },
    {
      key: 'declared_value',
      header: 'Declared Value',
      render: (item) => (
        <span className="text-slate-700 font-medium break-words">
          {item.declared_value || <span className="text-slate-400 italic">Empty</span>}
        </span>
      ),
    },
    {
      key: 'extracted_value',
      header: 'Extracted Value',
      render: (item) => (
        <div>
          <span
            className={cn(
              'font-medium break-words',
              item.status === 'MISMATCH'
                ? 'text-danger-700'
                : item.status === 'REVIEW'
                  ? 'text-warning-800'
                  : 'text-slate-900'
            )}
          >
            {item.extracted_value || <span className="text-slate-400 italic">Not detected</span>}
          </span>
          {item.explanation && (
            <p className="mt-0.5 text-[11px] text-slate-500">{item.explanation}</p>
          )}
        </div>
      ),
    },
    {
      key: 'match_score',
      header: 'Match %',
      align: 'right',
      render: (item) => (
        <div className="text-right font-mono text-xs">
          <span className="font-semibold text-slate-900">
            {formatPercentage(item.match_score)}
          </span>
          <p className="text-[10px] text-slate-400">
            OCR {formatPercentage(item.confidence)}
          </p>
        </div>
      ),
    },
    {
      key: 'status',
      header: 'Status',
      align: 'right',
      render: (item) => <Badge variant={item.status} />,
    },
  ];

  return (
    <Table
      columns={columns}
      data={sortedFields}
      keyExtractor={(item) => item.id}
      onRowClick={onSelectField}
      selectedRowKey={selectedFieldId}
      loading={loading}
      emptyTitle="No extracted fields available"
      emptyDescription="OCR extraction results will appear once document processing finishes."
      className={className}
    />
  );
};
