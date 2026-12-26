import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { adminApi } from '@/services/api';
import { Card, CardBody, CardHeader, CardTitle } from '@/components/ui/Card';
import { Select } from '@/components/ui/Select';
import { SkeletonCard } from '@/components/ui/Skeleton';

const STATUS_CHART_COLORS = [
  '#10b981', // AUTO_VERIFIED / APPROVED
  '#2563eb', // PROCESSING / SUBMITTED
  '#f59e0b', // NEEDS_REVIEW / CORRECTION
  '#ef4444', // REJECTED
  '#64748b', // DRAFT / OTHER
];

export const AnalyticsPage: React.FC = () => {
  const { t } = useTranslation();

  const [range, setRange] = useState('30d');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');

  const { data, isLoading } = useQuery({
    queryKey: ['admin', 'analytics', range, dateFrom, dateTo],
    queryFn: () =>
      adminApi.getAnalytics({
        range: range !== 'custom' ? range : undefined,
        date_from: range === 'custom' && dateFrom ? dateFrom : undefined,
        date_to: range === 'custom' && dateTo ? dateTo : undefined,
      }),
  });

  return (
    <div className="space-y-6">
      {/* Header + Date Range Controls */}
      <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
        <div>
          <h1 className="font-display text-2xl font-bold text-slate-900">
            {t('admin.analyticsTitle')}
          </h1>
          <p className="mt-1 text-sm text-slate-500">
            Pipeline accuracy, processing latency, mismatch drivers, and flag severity breakdowns
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div className="w-44">
            <Select
              value={range}
              onChange={(val) => setRange(val)}
              options={[
                { value: '7d', label: 'Last 7 Days' },
                { value: '30d', label: 'Last 30 Days' },
                { value: '90d', label: 'Last 90 Days' },
                { value: 'custom', label: 'Custom Date Range' },
              ]}
            />
          </div>

          {range === 'custom' && (
            <div className="flex items-center gap-2">
              <input
                type="date"
                aria-label="Start date"
                value={dateFrom}
                onChange={(e) => setDateFrom(e.target.value)}
                className="form-input w-auto text-xs"
              />
              <span className="text-xs text-slate-400">to</span>
              <input
                type="date"
                aria-label="End date"
                value={dateTo}
                onChange={(e) => setDateTo(e.target.value)}
                className="form-input w-auto text-xs"
              />
            </div>
          )}
        </div>
      </div>

      {isLoading ? (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <SkeletonCard />
          <SkeletonCard />
          <SkeletonCard />
          <SkeletonCard />
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          {/* 1. Auto-Verify Rate Trend (Line Chart) */}
          <Card className="lg:col-span-2">
            <CardHeader>
              <div>
                <CardTitle>Auto-Verify Rate Trend</CardTitle>
                <p className="text-xs text-slate-500">
                  Percentage of applications auto-verified without human intervention over time
                </p>
              </div>
            </CardHeader>
            <CardBody className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={data?.auto_verify_trend || []}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="date" tick={{ fontSize: 12, fill: '#64748b' }} />
                  <YAxis
                    domain={[0, 100]}
                    tickFormatter={(v) => `${v}%`}
                    tick={{ fontSize: 12, fill: '#64748b' }}
                  />
                  <Tooltip
                    formatter={(value: number) => [`${value}%`, 'Auto-Verify Rate']}
                  />
                  <Legend />
                  <Line
                    type="monotone"
                    dataKey="auto_verify_rate"
                    name="Auto-Verify Rate (%)"
                    stroke="#2563eb"
                    strokeWidth={2.5}
                    dot={{ r: 3 }}
                    activeDot={{ r: 6 }}
                  />
                </LineChart>
              </ResponsiveContainer>
            </CardBody>
          </Card>

          {/* 2. Processing Time Distribution (Bar Chart) */}
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Processing Time Distribution</CardTitle>
                <p className="text-xs text-slate-500">
                  End-to-end OCR + CV + verification latency buckets
                </p>
              </div>
            </CardHeader>
            <CardBody className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={data?.processing_time_distribution || []}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="bucket" tick={{ fontSize: 12, fill: '#64748b' }} />
                  <YAxis tick={{ fontSize: 12, fill: '#64748b' }} />
                  <Tooltip />
                  <Bar
                    dataKey="count"
                    name="Applications"
                    fill="#3b82f6"
                    radius={[6, 6, 0, 0]}
                  />
                </BarChart>
              </ResponsiveContainer>
            </CardBody>
          </Card>

          {/* 3. Applications by Status (Pie / Donut Chart) */}
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Applications by Status</CardTitle>
                <p className="text-xs text-slate-500">
                  Distribution across verification and review outcomes
                </p>
              </div>
            </CardHeader>
            <CardBody className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={data?.status_breakdown || []}
                    dataKey="count"
                    nameKey="status"
                    cx="50%"
                    cy="50%"
                    innerRadius={55}
                    outerRadius={90}
                    paddingAngle={3}
                  >
                    {(data?.status_breakdown || []).map((entry, idx) => (
                      <Cell
                        key={entry.status}
                        fill={STATUS_CHART_COLORS[idx % STATUS_CHART_COLORS.length]}
                      />
                    ))}
                  </Pie>
                  <Tooltip />
                  <Legend wrapperStyle={{ fontSize: '12px' }} />
                </PieChart>
              </ResponsiveContainer>
            </CardBody>
          </Card>

          {/* 4. Common Mismatch Reasons (Horizontal Bar Chart) */}
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Common Mismatch Reasons</CardTitle>
                <p className="text-xs text-slate-500">
                  Top discrepancies between declared form values and OCR extractions
                </p>
              </div>
            </CardHeader>
            <CardBody className="h-80">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={data?.mismatch_reasons || []}
                  layout="vertical"
                  margin={{ left: 24 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis type="number" tick={{ fontSize: 12, fill: '#64748b' }} />
                  <YAxis
                    type="category"
                    dataKey="reason"
                    width={140}
                    tick={{ fontSize: 11, fill: '#334155' }}
                  />
                  <Tooltip />
                  <Bar
                    dataKey="count"
                    name="Occurrences"
                    fill="#f59e0b"
                    radius={[0, 6, 6, 0]}
                  />
                </BarChart>
              </ResponsiveContainer>
            </CardBody>
          </Card>

          {/* 5. Flag Distribution by Severity (Stacked Bar Chart) */}
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Flag Distribution by Severity</CardTitle>
                <p className="text-xs text-slate-500">
                  Verification flags grouped by category and severity level
                </p>
              </div>
            </CardHeader>
            <CardBody className="h-80">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={data?.flag_severity_distribution || []}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="category" tick={{ fontSize: 11, fill: '#64748b' }} />
                  <YAxis tick={{ fontSize: 12, fill: '#64748b' }} />
                  <Tooltip />
                  <Legend wrapperStyle={{ fontSize: '12px' }} />
                  <Bar dataKey="low" stackId="severity" name="Low" fill="#10b981" />
                  <Bar dataKey="medium" stackId="severity" name="Medium" fill="#f59e0b" />
                  <Bar dataKey="high" stackId="severity" name="High" fill="#ef4444" />
                  <Bar
                    dataKey="critical"
                    stackId="severity"
                    name="Critical"
                    fill="#991b1b"
                    radius={[4, 4, 0, 0]}
                  />
                </BarChart>
              </ResponsiveContainer>
            </CardBody>
          </Card>
        </div>
      )}
    </div>
  );
};
