import React, { useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock,
  FileEdit,
  FilePlus2,
  FileText,
  LayoutGrid,
  List,
  Wrench,
} from 'lucide-react';
import { useApplications } from '@/hooks/useApplications';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card, CardBody, CardFooter, CardHeader, CardTitle } from '@/components/ui/Card';
import { EmptyState } from '@/components/ui/EmptyState';
import { SkeletonCard } from '@/components/ui/Skeleton';
import { Table, type TableColumn } from '@/components/ui/Table';
import { formatCurrency, formatDate } from '@/lib/utils';
import type { Application } from '@/types';

export const Dashboard: React.FC = () => {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [viewMode, setViewMode] = useState<'cards' | 'table'>('cards');

  const { data, isLoading } = useApplications();
  const applications = useMemo(() => data?.items ?? [], [data]);

  const stats = useMemo(() => {
    const total = applications.length;
    const verified = applications.filter(
      (a) => a.status === 'AUTO_VERIFIED' || a.status === 'APPROVED'
    ).length;
    const pending = applications.filter(
      (a) =>
        a.status === 'SUBMITTED' ||
        a.status === 'PROCESSING' ||
        a.status === 'NEEDS_REVIEW'
    ).length;
    const actionRequired = applications.filter(
      (a) => a.status === 'CORRECTION_REQUIRED' || a.status === 'DRAFT'
    ).length;

    return { total, verified, pending, actionRequired };
  }, [applications]);

  const tableColumns: TableColumn<Application>[] = [
    {
      key: 'application_number',
      header: 'Application #',
      render: (app) => (
        <div>
          <p className="font-mono text-xs font-semibold text-slate-900">
            {app.application_number || app.id.slice(0, 8)}
          </p>
          <p className="text-xs text-slate-500">{app.education_details?.course || 'Education Loan'}</p>
        </div>
      ),
    },
    {
      key: 'loan_amount',
      header: 'Loan Amount',
      render: (app) => (
        <span className="font-medium text-slate-900">
          {formatCurrency(app.financial_details?.loan_amount)}
        </span>
      ),
    },
    {
      key: 'status',
      header: 'Status',
      render: (app) => <Badge variant={app.status} />,
    },
    {
      key: 'risk_level',
      header: 'Risk Level',
      render: (app) =>
        app.risk_level ? (
          <Badge variant={app.risk_level} />
        ) : (
          <span className="text-xs text-slate-400">Pending</span>
        ),
    },
    {
      key: 'submitted_at',
      header: 'Submitted',
      render: (app) => (
        <span className="text-xs text-slate-600">
          {formatDate(app.submitted_at || app.created_at)}
        </span>
      ),
    },
    {
      key: 'actions',
      header: 'Actions',
      align: 'right',
      render: (app) => (
        <div className="flex justify-end gap-2" onClick={(e) => e.stopPropagation()}>
          {app.status === 'DRAFT' ? (
            <Button
              size="sm"
              variant="outline"
              onClick={() => navigate(`/applicant/new-application?draft=${app.id}`)}
            >
              {t('dashboard.continueDraft')}
            </Button>
          ) : app.status === 'CORRECTION_REQUIRED' ? (
            <Button
              size="sm"
              variant="warning"
              onClick={() => navigate(`/applicant/fix-fields/${app.id}`)}
            >
              {t('dashboard.fixFields')}
            </Button>
          ) : (
            <Button
              size="sm"
              variant="ghost"
              onClick={() => navigate(`/applicant/application/${app.id}`)}
            >
              {t('dashboard.viewStatus')}
            </Button>
          )}
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="font-display text-2xl font-bold text-slate-900">
            {t('dashboard.title')}
          </h1>
          <p className="mt-1 text-sm text-slate-500">{t('dashboard.subtitle')}</p>
        </div>

        <div className="flex items-center gap-2.5">
          {applications.length > 0 && (
            <div className="inline-flex rounded-lg border border-slate-200 bg-white p-1">
              <button
                type="button"
                onClick={() => setViewMode('cards')}
                className={`rounded-md p-1.5 ${
                  viewMode === 'cards'
                    ? 'bg-primary-50 text-primary-600'
                    : 'text-slate-500 hover:text-slate-700'
                }`}
                aria-label="Cards view"
              >
                <LayoutGrid className="h-4 w-4" />
              </button>
              <button
                type="button"
                onClick={() => setViewMode('table')}
                className={`rounded-md p-1.5 ${
                  viewMode === 'table'
                    ? 'bg-primary-50 text-primary-600'
                    : 'text-slate-500 hover:text-slate-700'
                }`}
                aria-label="Table view"
              >
                <List className="h-4 w-4" />
              </button>
            </div>
          )}

          <Link to="/applicant/new-application">
            <Button leftIcon={<FilePlus2 className="h-4 w-4" />}>
              {t('dashboard.newApplication')}
            </Button>
          </Link>
        </div>
      </div>

      {/* Summary Stats */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <Card padding="md">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-slate-500">{t('dashboard.totalApps')}</span>
            <FileText className="h-4 w-4 text-primary-600" />
          </div>
          <p className="mt-2 font-display text-2xl font-bold text-slate-900">{stats.total}</p>
        </Card>

        <Card padding="md">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-slate-500">{t('dashboard.verifiedApps')}</span>
            <CheckCircle2 className="h-4 w-4 text-success-600" />
          </div>
          <p className="mt-2 font-display text-2xl font-bold text-success-700">{stats.verified}</p>
        </Card>

        <Card padding="md">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-slate-500">{t('dashboard.pendingReview')}</span>
            <Clock className="h-4 w-4 text-primary-600" />
          </div>
          <p className="mt-2 font-display text-2xl font-bold text-slate-900">{stats.pending}</p>
        </Card>

        <Card padding="md">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-slate-500">{t('dashboard.actionRequired')}</span>
            <AlertTriangle className="h-4 w-4 text-warning-600" />
          </div>
          <p className="mt-2 font-display text-2xl font-bold text-warning-700">
            {stats.actionRequired}
          </p>
        </Card>
      </div>

      {/* Applications List */}
      {isLoading ? (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          <SkeletonCard />
          <SkeletonCard />
          <SkeletonCard />
        </div>
      ) : applications.length === 0 ? (
        <EmptyState
          icon={<FileText className="h-6 w-6 text-primary-600" />}
          title={t('dashboard.emptyTitle')}
          description={t('dashboard.emptyDesc')}
          action={{
            label: t('dashboard.newApplication'),
            onClick: () => navigate('/applicant/new-application'),
            icon: <FilePlus2 className="h-4 w-4" />,
          }}
        />
      ) : viewMode === 'table' ? (
        <Table
          columns={tableColumns}
          data={applications}
          keyExtractor={(app) => app.id}
          onRowClick={(app) =>
            navigate(
              app.status === 'DRAFT'
                ? `/applicant/new-application?draft=${app.id}`
                : `/applicant/application/${app.id}`
            )
          }
        />
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {applications.map((app) => (
            <Card key={app.id} hover className="flex flex-col justify-between">
              <CardHeader>
                <div className="min-w-0">
                  <span className="font-mono text-xs font-semibold text-primary-600">
                    {app.application_number || `APP-${app.id.slice(0, 6).toUpperCase()}`}
                  </span>
                  <CardTitle className="mt-0.5 truncate">
                    {app.education_details?.course || 'Education Loan Application'}
                  </CardTitle>
                  <p className="truncate text-xs text-slate-500">
                    {app.education_details?.institution || 'Institution not specified'}
                  </p>
                </div>
                <Badge variant={app.status} />
              </CardHeader>

              <CardBody className="space-y-3 text-sm">
                <div className="flex items-center justify-between">
                  <span className="text-xs text-slate-500">Requested Loan</span>
                  <span className="font-semibold text-slate-900">
                    {formatCurrency(app.financial_details?.loan_amount)}
                  </span>
                </div>

                <div className="flex items-center justify-between">
                  <span className="text-xs text-slate-500">Submission Date</span>
                  <span className="text-xs font-medium text-slate-700">
                    {formatDate(app.submitted_at || app.created_at)}
                  </span>
                </div>

                <div className="flex items-center justify-between">
                  <span className="text-xs text-slate-500">Risk Assessment</span>
                  {app.risk_level ? (
                    <Badge variant={app.risk_level} />
                  ) : (
                    <span className="text-xs text-slate-400">Pending scan</span>
                  )}
                </div>

                {app.status === 'CORRECTION_REQUIRED' && app.correction_instructions && (
                  <div className="rounded-lg border border-warning-200 bg-warning-50 p-2.5 text-xs text-warning-800">
                    {app.correction_instructions}
                  </div>
                )}
              </CardBody>

              <CardFooter>
                {app.status === 'DRAFT' ? (
                  <Button
                    fullWidth
                    variant="outline"
                    size="sm"
                    leftIcon={<FileEdit className="h-3.5 w-3.5" />}
                    onClick={() => navigate(`/applicant/new-application?draft=${app.id}`)}
                  >
                    {t('dashboard.continueDraft')}
                  </Button>
                ) : app.status === 'CORRECTION_REQUIRED' ? (
                  <Button
                    fullWidth
                    variant="warning"
                    size="sm"
                    leftIcon={<Wrench className="h-3.5 w-3.5" />}
                    onClick={() => navigate(`/applicant/fix-fields/${app.id}`)}
                  >
                    {t('dashboard.fixFields')}
                  </Button>
                ) : (
                  <Button
                    fullWidth
                    variant="secondary"
                    size="sm"
                    rightIcon={<ArrowRight className="h-3.5 w-3.5" />}
                    onClick={() => navigate(`/applicant/application/${app.id}`)}
                  >
                    {t('dashboard.viewStatus')}
                  </Button>
                )}
              </CardFooter>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
};
