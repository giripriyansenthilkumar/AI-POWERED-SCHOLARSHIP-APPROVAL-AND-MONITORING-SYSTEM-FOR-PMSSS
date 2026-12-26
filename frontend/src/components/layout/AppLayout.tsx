import React, { useState } from 'react';
import { Outlet } from 'react-router-dom';
import { useAuth } from '@/hooks/useAuth';
import { Sidebar } from './Sidebar';
import { Header, type BreadcrumbItem } from './Header';
import { cn } from '@/lib/utils';

export interface AppLayoutProps {
  children?: React.ReactNode;
  breadcrumbs?: BreadcrumbItem[];
  fullWidth?: boolean;
}

export const AppLayout: React.FC<AppLayoutProps> = ({
  children,
  breadcrumbs,
  fullWidth = false,
}) => {
  const { user } = useAuth();
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);

  const role = user?.role || 'applicant';

  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-900">
      <Sidebar
        role={role}
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed((prev) => !prev)}
        mobileOpen={mobileOpen}
        onCloseMobile={() => setMobileOpen(false)}
      />

      <div className="flex min-w-0 flex-1 flex-col">
        <Header
          onOpenMobileSidebar={() => setMobileOpen(true)}
          breadcrumbs={breadcrumbs}
        />

        <main className="flex-1 overflow-x-hidden">
          <div
            className={cn(
              'mx-auto w-full px-4 py-6 sm:px-6 lg:px-8',
              !fullWidth && 'max-w-7xl'
            )}
          >
            {children ?? <Outlet />}
          </div>
        </main>
      </div>
    </div>
  );
};
