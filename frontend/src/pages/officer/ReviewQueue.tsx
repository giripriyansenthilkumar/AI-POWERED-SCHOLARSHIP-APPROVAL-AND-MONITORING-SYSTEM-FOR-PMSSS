import React, { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { Filter, RotateCcw, Search, UserCheck, Users } from 'lucide-react';
import { useAuth } from '@/hooks/useAuth';
import {
  useBulkAssignApplications,
  useOfficerQueue,
  useOfficersList,
} from '@/hooks/useApplications';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card, CardBody } from '@/components/ui/Card';
import { Input } from '@/components/ui/Input';
import { Pagination } from '@/components/ui/Pagination';
import { Select } from '@/components/ui/Select';
import { Table, type TableColumn } from '@/components/ui/Table';
import { formatCurrency, formatDate, getRiskLevelFromScore } from '@/lib/utils';
import type { Application, ApplicationFilters, ApplicationStatus, RiskLevel } from '@/types';

export const ReviewQueue: React.FC = () => {
  const { t } = useTranslation();
  const { user } = useAuth();
  const navigate = useNavigate();

  const [filters, setFilters] = useState<ApplicationFilters>({
    status: '',
    risk_level: '',
    search: '',
    date_from: '',
    date_to: '',
    assigned_to: '',
    sort_by: 'risk_score',
    sort_order: 'desc',
    page: 1,
    page_size: 20,
  });

  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [bulkOfficerId, setBulkOfficerId] = useState<string>('');

  const { data, isLoading } = useOfficerQueue(filters);
  const { data: officers = [] } = useOfficersList();
  const bulkAssign = useBulkAssignApplications();

  const applications = data?.items ?? [];
  const total = data?.total ?? 0;

  const officerOptions = useMemo(() => {
    const base = [
      { value: '', label: 'All Officers' },
      { value: 'unassigned', label: 'Unassigned Only' },
    ];
    if (user?.id) {
      base.push({ value: user.id, label: 'Assigned to Me' });
    }
    officers
      .filter((o) => o.id !== user?.id)
      .forEach((o) => base.push({ value: o.id, label: o.full_name }));
    return base;
  }, [officers, user?.id]);

  const handleSort = (key: string) => {
    const validSort = key as ApplicationFilters['sort_by'];
    setFilters((prev) => ({
      ...prev,
      sort_by: validSort,
      sort_order:
        prev.sort_by === validSort && prev.sort_order === 'desc' ? 'asc' : 'desc',
      page: 1,
    }));
  };

  const handleBulkAssign = async (officerId: string) => {
    if (!officerId || selectedIds.length === 0) return;
    await bulkAssign.mutateAsync({
      applicationIds: selectedIds,
      officerId,
    });
    setSelectedIds([]);
  };

  const resetFilters = () => {
    setFilters({
      status: '',
      risk_level: '',
      search: '',
      date_from: '',
      date_to: '',
      assigned_to: '',
      sort_by: 'risk_score',
      sort_order: 'desc',
      page: 1,
      page_size: 20,
    });
  };

  const columns: TableColumn<Application>[] = [
    {
      key: 'application_number',
      header: 'App #',
      render: (app) => (
        <div>
          <p className="font-mono text-xs font-semibold text-primary-700">
            {app.application_number || app.id.slice(0, 8)}
          </p>
          <p className="text-[11px] text-slate-500">
            {formatCurrency(app.financial_details?.loan_amount)}
          </p>
        </div>
      ),
    },
    {
      key: 'applicant_name',
      header: 'Applicant Name',
      render: (app) => (
        <div>
          <p className="font-medium text-slate-900">
            {app.applicant_name || app.personal_details?.full_name || '—'}
          </p>
          <p className="text-xs text-slate-500">
            {app.applicant_email || app.personal_details?.email}
          </p>
        </div>
      ),
    },
    {
      key: 'risk_score',
      header: 'Risk Score',
      sortable: true,
      sortKey: 'risk_score',
      render: (app) => {
        const level = app.risk_level || getRiskLevelFromScore(app.risk_score);
        return (
          <div className="flex items-center gap-2">
            <Badge variant={level}>
              {app.risk_score !== null && app.risk_score !== undefined
                ? `${level} (${app.risk_score.toFixed(2)})`
                : level}
            </Badge>
          </div>
        );
      },
    },
    {
      key: 'flag_count',
      header: 'Flags',
      sortable: true,
      sortKey: 'flag_count',
      align: 'center',
      render: (app) => (
        <span
          className={`inline-flex h-6 min-w-[24px] items-center justify-center rounded-full px-2 text-xs font-semibold ${
            app.flag_count > 0
              ? 'bg-danger-50 text-danger-700 border border-danger-200'
              : 'bg-slate-100 text-slate-600'
          }`}
        >
          {app.flag_count}
        </span>
      ),
    },
    {
      key: 'status',
      header: 'Status',
      render: (app) => <Badge variant={app.status} />,
    },
    {
      key: 'submitted_at',
      header: 'Submitted',
      sortable: true,
      sortKey: 'submitted_at',
      render: (app) => (
        <span className="text-xs text-slate-600">
          {formatDate(app.submitted_at || app.created_at)}
        </span>
      ),
    },
    {
      key: 'assigned_officer_name',
      header: 'Assigned Officer',
      render: (app) =>
        app.assigned_officer_name ? (
          <span className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-700">
            <UserCheck className="h-3.5 w-3.5 text-primary-600" />
            {app.assigned_officer_name}
          </span>
        ) : (
          <span className="text-xs italic text-slate-400">Unassigned</span>
        ),
    },
  ];

  return (
    <div className="space-y-5">
      <div>
        <h1 className="font-display text-2xl font-bold text-slate-900">
          {t('officer.queueTitle')}
        </h1>
        <p className="mt-1 text-sm text-slate-500">{t('officer.queueSubtitle')}</p>
      </div>

      {/* Filters Card */}
      <Card padding="md">
        <CardBody className="p-0 space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
              <Filter className="h-3.5 w-3.5" />
              <span>Queue Filters</span>
            </div>
            <Button
              variant="ghost"
              size="sm"
              leftIcon={<RotateCcw className="h-3.5 w-3.5" />}
              onClick={resetFilters}
            >
              Reset
            </Button>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3">
            <div className="lg:col-span-2">
              <Input
                placeholder="Search app # or applicant..."
                value={filters.search || ''}
                onChange={(e) =>
                  setFilters((prev) => ({ ...prev, search: e.target.value, page: 1 }))
                }
                leftIcon={<Search className="h-4 w-4" />}
              />
            </div>

            <Select
              placeholder="Status"
              value={filters.status || ''}
              onChange={(val) =>
                setFilters((prev) => ({
                  ...prev,
                  status: val as ApplicationStatus | '',
                  page: 1,
                }))
              }
              options={[
                { value: '', label: 'All Statuses' },
                { value: 'NEEDS_REVIEW', label: 'Needs Review' },
                { value: 'CORRECTION_REQUIRED', label: 'Correction Required' },
                { value: 'AUTO_VERIFIED', label: 'Auto Verified' },
                { value: 'APPROVED', label: 'Approved' },
                { value: 'REJECTED', label: 'Rejected' },
              ]}
            />

            <Select
              placeholder="Risk Level"
              value={filters.risk_level || ''}
              onChange={(val) =>
                setFilters((prev) => ({
                  ...prev,
                  risk_level: val as RiskLevel | '',
                  page: 1,
                }))
              }
              options={[
                { value: '', label: 'All Risk Levels' },
                { value: 'CRITICAL', label: 'Critical' },
                { value: 'HIGH', label: 'High' },
                { value: 'MEDIUM', label: 'Medium' },
                { value: 'LOW', label: 'Low' },
              ]}
            />

            <Select
              placeholder="Assigned"
              value={filters.assigned_to || ''}
              onChange={(val) =>
                setFilters((prev) => ({ ...prev, assigned_to: val, page: 1 }))
              }
              options={officerOptions}
            />

            <div className="grid grid-cols-2 gap-2">
              <input
                type="date"
                aria-label="From date"
                value={filters.date_from || ''}
                onChange={(e) =>
                  setFilters((prev) => ({ ...prev, date_from: e.target.value, page: 1 }))
                }
                className="form-input px-2 text-xs"
              />
              <input
                type="date"
                aria-label="To date"
                value={filters.date_to || ''}
                onChange={(e) =>
                  setFilters((prev) => ({ ...prev, date_to: e.target.value, page: 1 }))
                }
                className="form-input px-2 text-xs"
              />
            </div>
          </div>
        </CardBody>
      </Card>

      {/* Bulk Assign Action Bar */}
      {selectedIds.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-primary-200 bg-primary-50 px-4 py-3">
          <span className="text-sm font-medium text-primary-900">
            {selectedIds.length} application(s) selected
          </span>
          <div className="flex flex-wrap items-center gap-2">
            {user?.id && (
              <Button
                size="sm"
                variant="outline"
                leftIcon={<UserCheck className="h-3.5 w-3.5" />}
                loading={bulkAssign.isPending}
                onClick={() => void handleBulkAssign(user.id)}
              >
                {t('officer.assignToMe')}
              </Button>
            )}
            <div className="w-48">
              <Select
                placeholder="Assign to officer..."
                value={bulkOfficerId}
                onChange={(val) => setBulkOfficerId(val)}
                options={officers.map((o) => ({ value: o.id, label: o.full_name }))}
              />
            </div>
            <Button
              size="sm"
              disabled={!bulkOfficerId}
              loading={bulkAssign.isPending}
              leftIcon={<Users className="h-3.5 w-3.5" />}
              onClick={() => void handleBulkAssign(bulkOfficerId)}
            >
              {t('officer.bulkAssign')}
            </Button>
          </div>
        </div>
      )}

      {/* Queue Table */}
      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-card">
        <Table
          columns={columns}
          data={applications}
          keyExtractor={(app) => app.id}
          loading={isLoading}
          selectable
          selectedKeys={selectedIds}
          onSelectionChange={setSelectedIds}
          sortKey={filters.sort_by}
          sortOrder={filters.sort_order}
          onSort={handleSort}
          onRowClick={(app) => navigate(`/officer/application/${app.id}`)}
          emptyTitle="No applications in queue"
          emptyDescription="There are no applications matching your current queue filters."
          className="border-0 shadow-none rounded-none"
        />

        {total > 0 && (
          <Pagination
            page={filters.page || 1}
            pageSize={filters.page_size || 20}
            total={total}
            onPageChange={(page) => setFilters((prev) => ({ ...prev, page }))}
            onPageSizeChange={(page_size) =>
              setFilters((prev) => ({ ...prev, page_size, page: 1 }))
            }
          />
        )}
      </div>
    </div>
  );
};
