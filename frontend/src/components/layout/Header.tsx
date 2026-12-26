import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  Bell,
  ChevronDown,
  ChevronRight,
  Globe,
  LogOut,
  Menu,
  User as UserIcon,
} from 'lucide-react';
import { useAuth } from '@/hooks/useAuth';
import { SUPPORTED_LANGUAGES } from '@/i18n';
import { cn } from '@/lib/utils';

export interface BreadcrumbItem {
  label: string;
  to?: string;
}

export interface HeaderProps {
  onOpenMobileSidebar: () => void;
  breadcrumbs?: BreadcrumbItem[];
  notifications?: Array<{ id: string; title: string; time: string; unread?: boolean }>;
}

const ROUTE_LABEL_MAP: Record<string, string> = {
  applicant: 'Applicant',
  officer: 'Officer',
  admin: 'Admin',
  dashboard: 'Dashboard',
  'new-application': 'New Application',
  application: 'Application',
  'fix-fields': 'Fix Fields',
  queue: 'Review Queue',
  users: 'Users',
  thresholds: 'Thresholds',
  templates: 'Templates',
  'audit-logs': 'Audit Logs',
  analytics: 'Analytics',
};

export const Header: React.FC<HeaderProps> = ({
  onOpenMobileSidebar,
  breadcrumbs,
  notifications = [],
}) => {
  const { user, logout } = useAuth();
  const { t, i18n } = useTranslation();
  const location = useLocation();
  const navigate = useNavigate();

  const [langOpen, setLangOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);

  const headerMenusRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handleOutside = (e: MouseEvent) => {
      if (headerMenusRef.current && !headerMenusRef.current.contains(e.target as Node)) {
        setLangOpen(false);
        setNotifOpen(false);
        setUserMenuOpen(false);
      }
    };
    document.addEventListener('mousedown', handleOutside);
    return () => document.removeEventListener('mousedown', handleOutside);
  }, []);

  const computedBreadcrumbs = useMemo<BreadcrumbItem[]>(() => {
    if (breadcrumbs && breadcrumbs.length > 0) return breadcrumbs;
    const segments = location.pathname.split('/').filter(Boolean);
    return segments.map((seg, idx) => {
      const path = `/${segments.slice(0, idx + 1).join('/')}`;
      const label =
        ROUTE_LABEL_MAP[seg] ||
        (seg.length > 14 ? `${seg.slice(0, 8)}…` : seg);
      return {
        label,
        to: idx < segments.length - 1 ? path : undefined,
      };
    });
  }, [breadcrumbs, location.pathname]);

  const currentLang =
    SUPPORTED_LANGUAGES.find((l) => l.code === i18n.language) || SUPPORTED_LANGUAGES[0];

  const unreadCount = notifications.filter((n) => n.unread).length;

  const initials = (user?.full_name || user?.email || 'U')
    .split(' ')
    .map((part) => part[0])
    .join('')
    .slice(0, 2)
    .toUpperCase();

  const handleLogout = async () => {
    setUserMenuOpen(false);
    await logout();
    navigate('/login');
  };

  return (
    <header className="sticky top-0 z-30 flex h-16 items-center justify-between gap-4 border-b border-slate-200 bg-white/95 px-4 sm:px-6 backdrop-blur-sm">
      {/* Left: Mobile toggle + Breadcrumbs */}
      <div className="flex items-center gap-3 min-w-0">
        <button
          type="button"
          onClick={onOpenMobileSidebar}
          className="inline-flex rounded-lg p-2 text-slate-500 hover:bg-slate-100 hover:text-slate-700 lg:hidden"
          aria-label="Open menu"
        >
          <Menu className="h-5 w-5" />
        </button>

        <nav aria-label="Breadcrumb" className="hidden sm:flex items-center gap-1.5 text-sm min-w-0">
          {computedBreadcrumbs.map((crumb, idx) => (
            <React.Fragment key={`${crumb.label}-${idx}`}>
              {idx > 0 && <ChevronRight className="h-4 w-4 text-slate-400 shrink-0" />}
              {crumb.to && idx === 0 ? (
                <span className="font-medium text-slate-500 capitalize truncate">
                  {crumb.label}
                </span>
              ) : crumb.to ? (
                <Link
                  to={crumb.to}
                  className="font-medium text-slate-500 hover:text-slate-800 truncate"
                >
                  {crumb.label}
                </Link>
              ) : (
                <span className="font-semibold text-slate-900 truncate">{crumb.label}</span>
              )}
            </React.Fragment>
          ))}
        </nav>
      </div>

      {/* Right: Language switcher + Notifications + User menu */}
      <div ref={headerMenusRef} className="flex items-center gap-2 sm:gap-3">
        {/* Language Selector */}
        <div className="relative">
          <button
            type="button"
            onClick={() => {
              setLangOpen((prev) => !prev);
              setNotifOpen(false);
              setUserMenuOpen(false);
            }}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            aria-label={t('common.language')}
          >
            <Globe className="h-4 w-4 text-slate-500" />
            <span className="hidden md:inline">{currentLang.nativeLabel}</span>
            <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
          </button>

          {langOpen && (
            <div className="absolute right-0 mt-2 w-40 rounded-xl border border-slate-200 bg-white py-1 shadow-lg">
              {SUPPORTED_LANGUAGES.map((lang) => (
                <button
                  key={lang.code}
                  type="button"
                  onClick={() => {
                    void i18n.changeLanguage(lang.code);
                    setLangOpen(false);
                  }}
                  className={cn(
                    'flex w-full items-center justify-between px-3.5 py-2 text-left text-xs hover:bg-slate-50',
                    i18n.language === lang.code
                      ? 'font-semibold text-primary-600 bg-primary-50/50'
                      : 'text-slate-700'
                  )}
                >
                  <span>{lang.nativeLabel}</span>
                  <span className="text-[11px] uppercase text-slate-400">{lang.code}</span>
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Notifications */}
        <div className="relative">
          <button
            type="button"
            onClick={() => {
              setNotifOpen((prev) => !prev);
              setLangOpen(false);
              setUserMenuOpen(false);
            }}
            className="relative rounded-lg border border-slate-200 bg-white p-2 text-slate-600 hover:bg-slate-50 hover:text-slate-900"
            aria-label={t('common.notifications')}
          >
            <Bell className="h-4 w-4" />
            {unreadCount > 0 && (
              <span className="absolute -right-1 -top-1 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-danger-600 px-1 text-[10px] font-bold text-white">
                {unreadCount}
              </span>
            )}
          </button>

          {notifOpen && (
            <div className="absolute right-0 mt-2 w-72 rounded-xl border border-slate-200 bg-white shadow-lg">
              <div className="border-b border-slate-100 px-4 py-2.5">
                <p className="text-xs font-semibold text-slate-900">
                  {t('common.notifications')}
                </p>
              </div>
              <div className="max-h-64 overflow-y-auto divide-y divide-slate-100">
                {notifications.length === 0 ? (
                  <p className="px-4 py-6 text-center text-xs text-slate-500">
                    You are all caught up. No new notifications.
                  </p>
                ) : (
                  notifications.map((item) => (
                    <div key={item.id} className="px-4 py-3 hover:bg-slate-50">
                      <p className="text-xs font-medium text-slate-800">{item.title}</p>
                      <p className="mt-0.5 text-[11px] text-slate-400">{item.time}</p>
                    </div>
                  ))
                )}
              </div>
            </div>
          )}
        </div>

        {/* User Avatar + Dropdown */}
        <div className="relative">
          <button
            type="button"
            onClick={() => {
              setUserMenuOpen((prev) => !prev);
              setLangOpen(false);
              setNotifOpen(false);
            }}
            className="flex items-center gap-2.5 rounded-lg border border-slate-200 bg-white py-1 pl-1.5 pr-2.5 hover:bg-slate-50"
          >
            <div className="flex h-7 w-7 items-center justify-center rounded-md bg-primary-600 text-xs font-semibold text-white">
              {initials}
            </div>
            <div className="hidden md:block text-left">
              <p className="max-w-[120px] truncate text-xs font-semibold text-slate-900">
                {user?.full_name || 'User'}
              </p>
              <p className="text-[10px] capitalize text-slate-500">{user?.role}</p>
            </div>
            <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
          </button>

          {userMenuOpen && (
            <div className="absolute right-0 mt-2 w-56 rounded-xl border border-slate-200 bg-white py-1.5 shadow-lg">
              <div className="border-b border-slate-100 px-4 py-2.5">
                <p className="truncate text-sm font-semibold text-slate-900">
                  {user?.full_name}
                </p>
                <p className="truncate text-xs text-slate-500">{user?.email}</p>
                <span className="mt-1.5 inline-block rounded-full bg-primary-50 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-primary-700">
                  {user?.role}
                </span>
              </div>

              <div className="py-1">
                <div className="flex items-center gap-2.5 px-4 py-2 text-xs text-slate-600">
                  <UserIcon className="h-4 w-4 text-slate-400" />
                  <span>{t('common.profile')}</span>
                </div>
                <button
                  type="button"
                  onClick={() => void handleLogout()}
                  className="flex w-full items-center gap-2.5 px-4 py-2 text-left text-xs font-medium text-danger-600 hover:bg-danger-50"
                >
                  <LogOut className="h-4 w-4" />
                  <span>{t('common.logout')}</span>
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </header>
  );
};
