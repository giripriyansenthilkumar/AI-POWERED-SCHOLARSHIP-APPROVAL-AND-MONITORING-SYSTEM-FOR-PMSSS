import React from 'react';
import { NavLink } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  BarChart3,
  ChevronLeft,
  ChevronRight,
  ClipboardList,
  FileCheck2,
  FilePlus2,
  FileStack,
  LayoutDashboard,
  ScrollText,
  ShieldCheck,
  SlidersHorizontal,
  Users,
  X,
} from 'lucide-react';
import { cn } from '@/lib/utils';
import type { UserRole } from '@/types';

interface NavItem {
  to: string;
  labelKey: string;
  fallbackLabel: string;
  icon: React.ComponentType<{ className?: string }>;
}

const ROLE_NAV_ITEMS: Record<UserRole, NavItem[]> = {
  applicant: [
    {
      to: '/applicant/dashboard',
      labelKey: 'nav.myApplications',
      fallbackLabel: 'My Applications',
      icon: FileCheck2,
    },
    {
      to: '/applicant/new-application',
      labelKey: 'nav.newApplication',
      fallbackLabel: 'New Application',
      icon: FilePlus2,
    },
  ],
  officer: [
    {
      to: '/officer/queue',
      labelKey: 'nav.reviewQueue',
      fallbackLabel: 'Review Queue',
      icon: ClipboardList,
    },
  ],
  admin: [
    {
      to: '/admin/dashboard',
      labelKey: 'nav.adminDashboard',
      fallbackLabel: 'Overview',
      icon: LayoutDashboard,
    },
    {
      to: '/admin/users',
      labelKey: 'nav.users',
      fallbackLabel: 'Users',
      icon: Users,
    },
    {
      to: '/admin/thresholds',
      labelKey: 'nav.thresholds',
      fallbackLabel: 'Thresholds',
      icon: SlidersHorizontal,
    },
    {
      to: '/admin/templates',
      labelKey: 'nav.templates',
      fallbackLabel: 'Templates',
      icon: FileStack,
    },
    {
      to: '/admin/audit-logs',
      labelKey: 'nav.auditLogs',
      fallbackLabel: 'Audit Logs',
      icon: ScrollText,
    },
    {
      to: '/admin/analytics',
      labelKey: 'nav.analytics',
      fallbackLabel: 'Analytics',
      icon: BarChart3,
    },
  ],
};

export interface SidebarProps {
  role: UserRole;
  collapsed: boolean;
  onToggleCollapse: () => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

export const Sidebar: React.FC<SidebarProps> = ({
  role,
  collapsed,
  onToggleCollapse,
  mobileOpen,
  onCloseMobile,
}) => {
  const { t } = useTranslation();
  const navItems = ROLE_NAV_ITEMS[role] || ROLE_NAV_ITEMS.applicant;

  const sidebarContent = (isMobile = false) => {
    const showLabels = isMobile || !collapsed;

    return (
      <div className="flex h-full flex-col bg-slate-900 text-slate-200">
        {/* Brand */}
        <div className="flex h-16 items-center justify-between border-b border-slate-800 px-4">
          <div className="flex items-center gap-3 overflow-hidden">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-primary-600 text-white shadow-sm">
              <ShieldCheck className="h-5 w-5" />
            </div>
            {showLabels && (
              <div className="min-w-0">
                <p className="truncate font-display text-sm font-bold text-white">
                  {t('common.appName')}
                </p>
                <p className="truncate text-[11px] text-slate-400">
                  {t('common.appTagline')}
                </p>
              </div>
            )}
          </div>

          {isMobile ? (
            <button
              type="button"
              onClick={onCloseMobile}
              className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
              aria-label="Close sidebar"
            >
              <X className="h-5 w-5" />
            </button>
          ) : (
            <button
              type="button"
              onClick={onToggleCollapse}
              className="hidden lg:inline-flex rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
              aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            >
              {collapsed ? (
                <ChevronRight className="h-4 w-4" />
              ) : (
                <ChevronLeft className="h-4 w-4" />
              )}
            </button>
          )}
        </div>

        {/* Navigation Links */}
        <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-4" aria-label="Main navigation">
          {showLabels && (
            <p className="mb-2 px-3 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              {role} workspace
            </p>
          )}

          {navItems.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                onClick={isMobile ? onCloseMobile : undefined}
                title={!showLabels ? t(item.labelKey, item.fallbackLabel) : undefined}
                className={({ isActive }) =>
                  cn(
                    'flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors',
                    isActive
                      ? 'bg-primary-600 text-white shadow-sm'
                      : 'text-slate-300 hover:bg-slate-800/80 hover:text-white',
                    !showLabels && 'justify-center px-2'
                  )
                }
              >
                <Icon className="h-5 w-5 shrink-0" />
                {showLabels && (
                  <span className="truncate">{t(item.labelKey, item.fallbackLabel)}</span>
                )}
              </NavLink>
            );
          })}
        </nav>

        {/* Footer note */}
        {showLabels && (
          <div className="border-t border-slate-800 p-4">
            <div className="rounded-lg bg-slate-800/70 px-3 py-2.5 text-xs text-slate-400">
              <p className="font-medium text-slate-200">Human-in-the-loop AI</p>
              <p className="mt-0.5 text-[11px] leading-relaxed">
                Automated OCR & risk checks assist officers — final rejections are always human-reviewed.
              </p>
            </div>
          </div>
        )}
      </div>
    );
  };

  return (
    <>
      {/* Desktop Sidebar */}
      <aside
        className={cn(
          'hidden lg:block shrink-0 border-r border-slate-800 transition-all duration-200',
          collapsed ? 'w-[74px]' : 'w-64'
        )}
      >
        {sidebarContent(false)}
      </aside>

      {/* Mobile Overlay Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-slate-900/60 backdrop-blur-sm"
            onClick={onCloseMobile}
          />
          <aside className="relative z-10 w-64 max-w-[80vw] h-full shadow-2xl">
            {sidebarContent(true)}
          </aside>
        </div>
      )}
    </>
  );
};
