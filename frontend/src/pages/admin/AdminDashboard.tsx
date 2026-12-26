import React from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import {
  ArrowRight,
  BarChart3,
  CheckCircle2,
  Clock,
  FileStack,
  FileText,
  Hourglass,
  ScrollText,
  SlidersHorizontal,
  Users,
} from 'lucide-react';
import { adminApi } from '@/services/api';
import { Card, CardBody, CardHeader, CardTitle } from '@/components/ui/Card';
import { SkeletonCard } from '@/components/ui/Skeleton';
import { formatDateTime } from '@/lib/utils';

export const AdminDashboard: React.FC = () => {
  const { t } = useTranslation();

  const { data, isLoading } = useQuery({
    queryKey: ['admin', 'overview'],
    queryFn: () => adminApi.getOverview(),
  });

  const quickLinks = [
    {
      to: '/admin/users',
      title: 'User Management',
      description: 'Manage applicant, officer, and admin accounts and roles',
      icon: Users,
      color: 'bg-primary-50 text-primary-600',
    },
    {
      to: '/admin/thresholds',
      title: 'Verification Thresholds',
      description: 'Tune OCR match, template similarity, and risk auto-verify thresholds',
      icon: SlidersHorizontal,
      color: 'bg-warning-50 text-warning-700',
    },
    {
      to: '/admin/templates',
      title: 'Document Templates',
      description: 'Configure reference templates for Aadhaar, marksheets, and income certificates',
      icon: FileStack,
      color: 'bg-success-50 text-success-700',
    },
    {
      to: '/admin/audit-logs',
      title: 'System Audit Logs',
      description: 'Inspect immutable user, officer, and AI pipeline activity trails',
      icon: ScrollText,
      color: 'bg-slate-100 text-slate-700',
    },
    {
      to: '/admin/analytics',
      title: 'Portal Analytics',
      description: 'Explore auto-verify trends, latency histograms, and mismatch drivers',
      icon: BarChart3,
      color: 'bg-indigo-50 text-indigo-600',
    },
  ];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-2xl font-bold text-slate-900">
          {t('admin.dashboardTitle')}
        </h1>
        <p className="mt-1 text-sm text-slate-500">{t('admin.dashboardSubtitle')}</p>
      </div>

      {/* KPI Overview Cards */}
      {isLoading ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <SkeletonCard />
          <SkeletonCard />
          <SkeletonCard />
          <SkeletonCard />
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <Card padding="md">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-slate-500">
                {t('admin.totalApplications')}
              </span>
              <div className="rounded-lg bg-primary-50 p-2 text-primary-600">
                <FileText className="h-4 w-4" />
              </div>
            </div>
            <p className="mt-3 font-display text-3xl font-bold text-slate-900">
              {data?.total_applications?.toLocaleString() ?? '0'}
            </p>
          </Card>

          <Card padding="md">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-slate-500">
                {t('admin.autoVerifyRate')}
              </span>
              <div className="rounded-lg bg-success-50 p-2 text-success-600">
                <CheckCircle2 className="h-4 w-4" />
              </div>
            </div>
            <p className="mt-3 font-display text-3xl font-bold text-success-700">
              {data ? `${Math.round(data.auto_verify_rate <= 1 ? data.auto_verify_rate * 100 : data.auto_verify_rate)}%` : '0%'}
            </p>
          </Card>

          <Card padding="md">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-slate-500">
                {t('admin.pendingReviews')}
              </span>
              <div className="rounded-lg bg-warning-50 p-2 text-warning-700">
                <Hourglass className="h-4 w-4" />
              </div>
            </div>
            <p className="mt-3 font-display text-3xl font-bold text-warning-700">
              {data?.pending_reviews?.toLocaleString() ?? '0'}
            </p>
          </Card>

          <Card padding="md">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-slate-500">
                {t('admin.avgProcessingTime')}
              </span>
              <div className="rounded-lg bg-slate-100 p-2 text-slate-700">
                <Clock className="h-4 w-4" />
              </div>
            </div>
            <p className="mt-3 font-display text-3xl font-bold text-slate-900">
              {data ? `${data.avg_processing_time_sec.toFixed(1)}s` : '0.0s'}
            </p>
          </Card>
        </div>
      )}

      {/* Quick Navigation */}
      <div>
        <h2 className="mb-3 text-sm font-semibold uppercase tracking-wider text-slate-500">
          Administration Modules
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {quickLinks.map((item) => {
            const Icon = item.icon;
            return (
              <Link key={item.to} to={item.to}>
                <Card hover padding="md" className="h-full flex flex-col justify-between">
                  <div className="flex items-start gap-3.5">
                    <div className={`rounded-xl p-2.5 shrink-0 ${item.color}`}>
                      <Icon className="h-5 w-5" />
                    </div>
                    <div>
                      <h3 className="text-sm font-semibold text-slate-900">{item.title}</h3>
                      <p className="mt-1 text-xs leading-relaxed text-slate-500">
                        {item.description}
                      </p>
                    </div>
                  </div>
                  <div className="mt-4 flex items-center justify-end text-xs font-semibold text-primary-600">
                    <span>Open</span>
                    <ArrowRight className="ml-1 h-3.5 w-3.5" />
                  </div>
                </Card>
              </Link>
            );
          })}
        </div>
      </div>

      {/* Recent Activity */}
      {data?.recent_activity && data.recent_activity.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle>Recent Admin & System Activity</CardTitle>
            <Link to="/admin/audit-logs" className="text-xs font-semibold text-primary-600 hover:text-primary-700">
              View all logs
            </Link>
          </CardHeader>
          <CardBody className="divide-y divide-slate-100 p-0">
            {data.recent_activity.slice(0, 6).map((log) => (
              <div key={log.id} className="flex items-center justify-between gap-4 px-5 py-3 text-xs">
                <div>
                  <span className="font-semibold text-slate-900">{log.user_name}</span>{' '}
                  <span className="text-slate-600">{log.summary}</span>
                </div>
                <span className="text-slate-400 shrink-0">
                  {formatDateTime(log.timestamp)}
                </span>
              </div>
            ))}
          </CardBody>
        </Card>
      )}
    </div>
  );
};
