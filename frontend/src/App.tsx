import React from 'react';
import { Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { Loader2 } from 'lucide-react';
import { useAuth } from '@/hooks/useAuth';
import { AppLayout } from '@/components/layout/AppLayout';
import { LoginPage } from '@/pages/auth/LoginPage';
import { RegisterPage } from '@/pages/auth/RegisterPage';
import { Dashboard as ApplicantDashboard } from '@/pages/applicant/Dashboard';
import { NewApplication } from '@/pages/applicant/NewApplication';
import { ApplicationStatus as ApplicantApplicationStatus } from '@/pages/applicant/ApplicationStatus';
import { FixFields } from '@/pages/applicant/FixFields';
import { ReviewQueue } from '@/pages/officer/ReviewQueue';
import { ApplicationReview } from '@/pages/officer/ApplicationReview';
import { AdminDashboard } from '@/pages/admin/AdminDashboard';
import { UsersPage } from '@/pages/admin/UsersPage';
import { ThresholdsPage } from '@/pages/admin/ThresholdsPage';
import { TemplatesPage } from '@/pages/admin/TemplatesPage';
import { AuditLogsPage } from '@/pages/admin/AuditLogsPage';
import { AnalyticsPage } from '@/pages/admin/AnalyticsPage';
import type { UserRole } from '@/types';

function getRoleDefaultRoute(role: UserRole): string {
  switch (role) {
    case 'admin':
      return '/admin/dashboard';
    case 'officer':
      return '/officer/queue';
    case 'applicant':
    default:
      return '/applicant/dashboard';
  }
}

const FullscreenLoader: React.FC = () => (
  <div className="flex min-h-screen items-center justify-center bg-slate-50">
    <div className="flex flex-col items-center gap-3">
      <Loader2 className="h-8 w-8 animate-spin text-primary-600" />
      <p className="text-sm font-medium text-slate-600">Loading workspace...</p>
    </div>
  </div>
);

interface ProtectedRouteProps {
  allowedRoles: UserRole[];
  children: React.ReactNode;
}

export const ProtectedRoute: React.FC<ProtectedRouteProps> = ({
  allowedRoles,
  children,
}) => {
  const { user, isAuthenticated, loading } = useAuth();
  const location = useLocation();

  if (loading) {
    return <FullscreenLoader />;
  }

  if (!isAuthenticated || !user) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  if (!allowedRoles.includes(user.role)) {
    return <Navigate to={getRoleDefaultRoute(user.role)} replace />;
  }

  return <>{children}</>;
};

const RoleRedirect: React.FC = () => {
  const { user, isAuthenticated, loading } = useAuth();

  if (loading) {
    return <FullscreenLoader />;
  }

  if (!isAuthenticated || !user) {
    return <Navigate to="/login" replace />;
  }

  return <Navigate to={getRoleDefaultRoute(user.role)} replace />;
};

export const App: React.FC = () => {
  return (
    <Routes>
      <Route path="/" element={<RoleRedirect />} />
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />

      {/* Applicant Routes */}
      <Route
        path="/applicant"
        element={
          <ProtectedRoute allowedRoles={['applicant']}>
            <AppLayout />
          </ProtectedRoute>
        }
      >
        <Route index element={<Navigate to="dashboard" replace />} />
        <Route path="dashboard" element={<ApplicantDashboard />} />
        <Route path="new-application" element={<NewApplication />} />
        <Route path="application/:id" element={<ApplicantApplicationStatus />} />
        <Route path="fix-fields/:id" element={<FixFields />} />
      </Route>

      {/* Officer Routes */}
      <Route
        path="/officer"
        element={
          <ProtectedRoute allowedRoles={['officer', 'admin']}>
            <AppLayout fullWidth />
          </ProtectedRoute>
        }
      >
        <Route index element={<Navigate to="queue" replace />} />
        <Route path="queue" element={<ReviewQueue />} />
        <Route path="application/:id" element={<ApplicationReview />} />
      </Route>

      {/* Admin Routes */}
      <Route
        path="/admin"
        element={
          <ProtectedRoute allowedRoles={['admin']}>
            <AppLayout />
          </ProtectedRoute>
        }
      >
        <Route index element={<Navigate to="dashboard" replace />} />
        <Route path="dashboard" element={<AdminDashboard />} />
        <Route path="users" element={<UsersPage />} />
        <Route path="thresholds" element={<ThresholdsPage />} />
        <Route path="templates" element={<TemplatesPage />} />
        <Route path="audit-logs" element={<AuditLogsPage />} />
        <Route path="analytics" element={<AnalyticsPage />} />
      </Route>

      {/* Fallback */}
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
};

export default App;
