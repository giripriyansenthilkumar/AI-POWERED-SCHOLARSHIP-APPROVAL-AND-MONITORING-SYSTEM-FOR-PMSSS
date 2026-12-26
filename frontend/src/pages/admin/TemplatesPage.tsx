import React from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import toast from 'react-hot-toast';
import { CheckCircle2, FileStack, Power } from 'lucide-react';
import { adminApi } from '@/services/api';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card, CardBody, CardFooter, CardHeader, CardTitle } from '@/components/ui/Card';
import { EmptyState } from '@/components/ui/EmptyState';
import { SkeletonCard } from '@/components/ui/Skeleton';
import { extractErrorMessage, formatDateTime, formatDocumentType, formatPercentage } from '@/lib/utils';

export const TemplatesPage: React.FC = () => {
  const { t } = useTranslation();
  const queryClient = useQueryClient();

  const { data: templates = [], isLoading } = useQuery({
    queryKey: ['admin', 'templates'],
    queryFn: () => adminApi.getTemplates(),
  });

  const toggleMutation = useMutation({
    mutationFn: ({ id, isActive }: { id: string; isActive: boolean }) =>
      adminApi.updateTemplate(id, { is_active: isActive }),
    onSuccess: () => {
      toast.success('Template status updated');
      queryClient.invalidateQueries({ queryKey: ['admin', 'templates'] });
    },
    onError: (err) => toast.error(extractErrorMessage(err, 'Failed to update template')),
  });

  return (
    <div className="space-y-5">
      <div>
        <h1 className="font-display text-2xl font-bold text-slate-900">
          {t('admin.templatesTitle')}
        </h1>
        <p className="mt-1 text-sm text-slate-500">
          Manage reference document layouts and embedding similarity baselines
        </p>
      </div>

      {isLoading ? (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          <SkeletonCard />
          <SkeletonCard />
          <SkeletonCard />
        </div>
      ) : templates.length === 0 ? (
        <EmptyState
          icon={<FileStack className="h-6 w-6 text-primary-600" />}
          title="No document templates registered"
          description="Reference templates for Aadhaar, marksheets, and income certificates will appear here."
        />
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {templates.map((tpl) => (
            <Card key={tpl.id} hover className="flex flex-col justify-between">
              <CardHeader>
                <div className="min-w-0">
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-primary-600">
                    {formatDocumentType(tpl.document_type)}
                  </span>
                  <CardTitle className="mt-0.5 truncate">{tpl.name}</CardTitle>
                  <p className="text-xs text-slate-500">
                    Issuer: {tpl.issuer} • v{tpl.version}
                  </p>
                </div>
                <Badge variant={tpl.is_active ? 'success' : 'neutral'}>
                  {tpl.is_active ? 'Active' : 'Inactive'}
                </Badge>
              </CardHeader>

              <CardBody className="space-y-3 text-xs">
                <div className="flex items-center justify-between">
                  <span className="text-slate-500">Min Similarity Threshold</span>
                  <span className="font-mono font-semibold text-slate-900">
                    {formatPercentage(tpl.min_similarity_score)}
                  </span>
                </div>

                <div>
                  <span className="text-slate-500">Expected OCR Fields</span>
                  <div className="mt-1.5 flex flex-wrap gap-1.5">
                    {tpl.expected_fields.map((field) => (
                      <span
                        key={field}
                        className="inline-flex items-center gap-1 rounded bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-700"
                      >
                        <CheckCircle2 className="h-3 w-3 text-success-600" />
                        {field}
                      </span>
                    ))}
                  </div>
                </div>

                <p className="text-[11px] text-slate-400">
                  Updated {formatDateTime(tpl.updated_at)}
                </p>
              </CardBody>

              <CardFooter>
                <Button
                  fullWidth
                  size="sm"
                  variant={tpl.is_active ? 'outline' : 'primary'}
                  leftIcon={<Power className="h-3.5 w-3.5" />}
                  loading={
                    toggleMutation.isPending && toggleMutation.variables?.id === tpl.id
                  }
                  onClick={() =>
                    toggleMutation.mutate({ id: tpl.id, isActive: !tpl.is_active })
                  }
                >
                  {tpl.is_active ? 'Disable Template' : 'Enable Template'}
                </Button>
              </CardFooter>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
};
