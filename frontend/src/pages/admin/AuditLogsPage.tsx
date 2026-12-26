import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { FileCode2, RotateCcw, Search } from 'lucide-react';
import { adminApi } from '@/services/api';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { Input } from '@/components/ui/Input';
import { Modal } from '@/components/ui/Modal';
import { Pagination } from '@/components/ui/Pagination';
import { Select } from '@/components/ui/Select';
import { Table, type TableColumn } from '@/components/ui/Table';
import { formatDateTime, truncate } from '@/lib/utils';
import type { AuditLog } from '@/types';

export const AuditLogsPage: React.FC = () => {
  const { t } = useTranslation();

  const [search, setSearch] = useState('');
  const [userFilter, setUserFilter] = useState('');
  const [actionFilter, setActionFilter] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);

  const [selectedLog, setSelectedLog] = useState<AuditLog | null>(null);

  const { data, isLoading } = useQuery({
    queryKey: [
      'admin',
      'audit-logs',
      search,
      userFilter,
      actionFilter,
      dateFrom,
      dateTo,
      page,
      pageSize,
    ],
    queryFn: () =>
      adminApi.getAuditLogs({
        search: search || undefined,
        user_id: userFilter || undefined,
        action: actionFilter || undefined,
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
        page,
        page_size: pageSize,
      }),
  });

  const logs = data?.items ?? [];
  const total = data?.total ?? 0;

  const resetFilters = () => {
    setSearch('');
    setUserFilter('');
    setActionFilter('');
    setDateFrom('');
    setDateTo('');
    setPage(1);
  };

  const columns: TableColumn<AuditLog>[] = [
    {
      key: 'timestamp',
      header: 'Timestamp',
      render: (log) => (
        <span className="font-mono text-xs text-slate-600 whitespace-nowrap">
          {formatDateTime(log.timestamp)}
        </span>
      ),
    },
    {
      key: 'user',
      header: 'User',
      render: (log) => (
        <div>
          <p className="text-xs font-semibold text-slate-900">{log.user_name}</p>
          <p className="text-[11px] capitalize text-slate-500">{log.user_role}</p>
        </div>
      ),
    },
    {
      key: 'action',
      header: 'Action',
      render: (log) => (
        <Badge variant="primary" showIcon={false}>
          {log.action}
        </Badge>
      ),
    },
    {
      key: 'entity',
      header: 'Entity',
      render: (log) => (
        <span className="font-mono text-xs text-slate-700">
          {log.entity_type} #{truncate(log.entity_id, 12)}
        </span>
      ),
    },
    {
      key: 'details',
      header: 'Details',
      render: (log) => (
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs text-slate-600">{truncate(log.summary, 64)}</span>
          <FileCode2 className="h-4 w-4 shrink-0 text-slate-400" />
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="font-display text-2xl font-bold text-slate-900">
            {t('admin.auditLogsTitle')}
          </h1>
          <p className="mt-1 text-sm text-slate-500">
            Click any audit event row to inspect the full JSON payload
          </p>
        </div>
        <Button
          variant="outline"
          size="sm"
          leftIcon={<RotateCcw className="h-3.5 w-3.5" />}
          onClick={resetFilters}
        >
          Reset Filters
        </Button>
      </div>

      {/* Filters */}
      <Card padding="md">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
          <Input
            placeholder="Search summary or entity ID..."
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            leftIcon={<Search className="h-4 w-4" />}
          />
          <Input
            placeholder="Filter by user ID or email..."
            value={userFilter}
            onChange={(e) => {
              setUserFilter(e.target.value);
              setPage(1);
            }}
          />
          <Select
            value={actionFilter}
            onChange={(val) => {
              setActionFilter(val);
              setPage(1);
            }}
            options={[
              { value: '', label: 'All Actions' },
              { value: 'APPLICATION_SUBMITTED', label: 'Application Submitted' },
              { value: 'APPLICATION_APPROVED', label: 'Application Approved' },
              { value: 'APPLICATION_REJECTED', label: 'Application Rejected' },
              { value: 'CORRECTION_REQUESTED', label: 'Correction Requested' },
              { value: 'FLAG_OVERRIDDEN', label: 'Flag Overridden' },
              { value: 'THRESHOLD_UPDATED', label: 'Threshold Updated' },
              { value: 'USER_ROLE_UPDATED', label: 'User Role Updated' },
            ]}
          />
          <input
            type="date"
            aria-label="Date from"
            value={dateFrom}
            onChange={(e) => {
              setDateFrom(e.target.value);
              setPage(1);
            }}
            className="form-input text-xs"
          />
          <input
            type="date"
            aria-label="Date to"
            value={dateTo}
            onChange={(e) => {
              setDateTo(e.target.value);
              setPage(1);
            }}
            className="form-input text-xs"
          />
        </div>
      </Card>

      {/* Audit Table */}
      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-card">
        <Table
          columns={columns}
          data={logs}
          keyExtractor={(log) => log.id}
          loading={isLoading}
          onRowClick={(log) => setSelectedLog(log)}
          emptyTitle="No audit logs found"
          emptyDescription="Adjust your filters or date range to inspect historical records."
          className="border-0 shadow-none rounded-none"
        />

        {total > 0 && (
          <Pagination
            page={page}
            pageSize={pageSize}
            total={total}
            onPageChange={setPage}
            onPageSizeChange={(size) => {
              setPageSize(size);
              setPage(1);
            }}
          />
        )}
      </div>

      {/* JSON Detail Modal */}
      <Modal
        isOpen={Boolean(selectedLog)}
        onClose={() => setSelectedLog(null)}
        title="Audit Event Details"
        description={selectedLog ? `${selectedLog.action} • ${formatDateTime(selectedLog.timestamp)}` : undefined}
        size="lg"
        footer={
          <Button variant="outline" onClick={() => setSelectedLog(null)}>
            Close
          </Button>
        }
      >
        {selectedLog && (
          <div className="space-y-4">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 rounded-xl bg-slate-50 p-3 text-xs">
              <div>
                <span className="text-slate-400 block">Actor</span>
                <span className="font-semibold text-slate-900">{selectedLog.user_name}</span>
              </div>
              <div>
                <span className="text-slate-400 block">Role</span>
                <span className="font-semibold capitalize text-slate-900">{selectedLog.user_role}</span>
              </div>
              <div>
                <span className="text-slate-400 block">Entity</span>
                <span className="font-mono text-slate-900">{selectedLog.entity_type}</span>
              </div>
              <div>
                <span className="text-slate-400 block">IP Address</span>
                <span className="font-mono text-slate-900">{selectedLog.ip_address || '—'}</span>
              </div>
            </div>

            <div>
              <p className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-slate-500">
                JSON Payload
              </p>
              <pre className="max-h-80 overflow-auto rounded-xl bg-slate-900 p-4 font-mono text-xs text-slate-100">
                {JSON.stringify(selectedLog.details ?? {}, null, 2)}
              </pre>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
};
