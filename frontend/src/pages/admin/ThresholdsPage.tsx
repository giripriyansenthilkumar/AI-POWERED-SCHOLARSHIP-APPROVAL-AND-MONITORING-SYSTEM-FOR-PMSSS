import React, { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import toast from 'react-hot-toast';
import { RotateCcw, Save } from 'lucide-react';
import { adminApi } from '@/services/api';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Table, type TableColumn } from '@/components/ui/Table';
import { extractErrorMessage, formatDateTime } from '@/lib/utils';
import type { ThresholdConfig } from '@/types';

export const ThresholdsPage: React.FC = () => {
  const { t } = useTranslation();
  const queryClient = useQueryClient();

  const { data: thresholds = [], isLoading } = useQuery({
    queryKey: ['admin', 'thresholds'],
    queryFn: () => adminApi.getThresholds(),
  });

  const [draftValues, setDraftValues] = useState<Record<string, number>>({});

  useEffect(() => {
    const initial: Record<string, number> = {};
    thresholds.forEach((th) => {
      initial[th.id] = th.value;
    });
    setDraftValues(initial);
  }, [thresholds]);

  const updateMutation = useMutation({
    mutationFn: ({ id, value }: { id: string; value: number }) =>
      adminApi.updateThreshold(id, value),
    onSuccess: (updated) => {
      toast.success(`Saved "${updated.name}"`);
      queryClient.invalidateQueries({ queryKey: ['admin', 'thresholds'] });
    },
    onError: (err) => toast.error(extractErrorMessage(err, 'Failed to save threshold')),
  });

  const columns: TableColumn<ThresholdConfig>[] = [
    {
      key: 'name',
      header: 'Threshold Name',
      render: (row) => (
        <div>
          <p className="font-medium text-slate-900">{row.name}</p>
          <div className="mt-1 flex items-center gap-2">
            <span className="font-mono text-[11px] text-slate-500">{row.key}</span>
            <Badge variant="neutral" showIcon={false}>
              {row.category}
            </Badge>
          </div>
        </div>
      ),
    },
    {
      key: 'value',
      header: 'Current Value',
      render: (row) => {
        const currentVal = draftValues[row.id] ?? row.value;
        const isOutOfBounds = currentVal < row.min_value || currentVal > row.max_value;

        return (
          <div className="flex items-center gap-2">
            <input
              type="number"
              min={row.min_value}
              max={row.max_value}
              step={row.step ?? 0.01}
              value={Number.isNaN(currentVal) ? '' : currentVal}
              onChange={(e) =>
                setDraftValues((prev) => ({
                  ...prev,
                  [row.id]: parseFloat(e.target.value),
                }))
              }
              className={`form-input w-28 py-1.5 px-2.5 text-sm font-mono ${
                isOutOfBounds ? 'form-input-error' : ''
              }`}
              aria-label={`Value for ${row.name}`}
            />
            {row.unit && <span className="text-xs text-slate-500">{row.unit}</span>}
            <span className="text-[11px] text-slate-400">
              [{row.min_value} – {row.max_value}]
            </span>
          </div>
        );
      },
    },
    {
      key: 'description',
      header: 'Description',
      render: (row) => (
        <p className="max-w-md text-xs leading-relaxed text-slate-600">{row.description}</p>
      ),
    },
    {
      key: 'updated_at',
      header: 'Last Updated',
      render: (row) => (
        <div className="text-xs text-slate-500">
          <p>{formatDateTime(row.updated_at)}</p>
          {row.updated_by && <p className="text-[11px] text-slate-400">by {row.updated_by}</p>}
        </div>
      ),
    },
    {
      key: 'actions',
      header: 'Actions',
      align: 'right',
      render: (row) => {
        const draft = draftValues[row.id] ?? row.value;
        const isDirty = draft !== row.value && !Number.isNaN(draft);
        const isInvalid =
          Number.isNaN(draft) || draft < row.min_value || draft > row.max_value;

        return (
          <div className="flex justify-end gap-1.5">
            {isDirty && (
              <Button
                size="sm"
                variant="ghost"
                title="Reset"
                onClick={() =>
                  setDraftValues((prev) => ({ ...prev, [row.id]: row.value }))
                }
              >
                <RotateCcw className="h-3.5 w-3.5" />
              </Button>
            )}
            <Button
              size="sm"
              variant={isDirty ? 'primary' : 'outline'}
              disabled={!isDirty || isInvalid}
              loading={
                updateMutation.isPending && updateMutation.variables?.id === row.id
              }
              leftIcon={<Save className="h-3.5 w-3.5" />}
              onClick={() => updateMutation.mutate({ id: row.id, value: draft })}
            >
              Save
            </Button>
          </div>
        );
      },
    },
  ];

  return (
    <div className="space-y-5">
      <div>
        <h1 className="font-display text-2xl font-bold text-slate-900">
          {t('admin.thresholdsTitle')}
        </h1>
        <p className="mt-1 text-sm text-slate-500">
          Adjust automated verification cutoffs for field matching, template similarity, and risk routing
        </p>
      </div>

      <Table
        columns={columns}
        data={thresholds}
        keyExtractor={(row) => row.id}
        loading={isLoading}
        emptyTitle="No threshold settings configured"
        emptyDescription="Verification threshold configurations will appear here once initialized."
      />
    </div>
  );
};
