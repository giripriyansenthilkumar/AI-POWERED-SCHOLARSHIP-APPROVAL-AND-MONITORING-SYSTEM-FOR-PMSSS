import React, { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import toast from 'react-hot-toast';
import { AlertCircle, ArrowRight, Lock, Mail, ShieldCheck } from 'lucide-react';
import { useAuth } from '@/hooks/useAuth';
import { Button } from '@/components/ui/Button';
import { Input } from '@/components/ui/Input';
import { Card, CardBody } from '@/components/ui/Card';
import { extractErrorMessage } from '@/lib/utils';
import type { UserRole } from '@/types';

function getHomeRouteForRole(role: UserRole): string {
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

export const LoginPage: React.FC = () => {
  const { t } = useTranslation();
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const fromPath = (location.state as { from?: { pathname?: string } } | null)?.from?.pathname;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (!email.trim() || !password) {
      setError('Please enter both your email address and password.');
      return;
    }

    setSubmitting(true);
    try {
      const user = await login({ email: email.trim(), password });
      toast.success(t('auth.loginSuccess'));
      const destination =
        fromPath && fromPath !== '/login' && fromPath !== '/'
          ? fromPath
          : getHomeRouteForRole(user.role);
      navigate(destination, { replace: true });
    } catch (err) {
      const msg = extractErrorMessage(err, t('auth.invalidCredentials'));
      setError(msg);
      toast.error(msg);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-col justify-center bg-gradient-to-br from-slate-50 via-primary-50/40 to-slate-100 px-4 py-12 sm:px-6 lg:px-8">
      <div className="sm:mx-auto sm:w-full sm:max-w-md text-center">
        <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-primary-600 text-white shadow-md">
          <ShieldCheck className="h-7 w-7" />
        </div>
        <h1 className="mt-4 font-display text-2xl font-bold tracking-tight text-slate-900">
          {t('common.appName')}
        </h1>
        <p className="mt-1.5 text-sm text-slate-600">{t('auth.loginSubtitle')}</p>
      </div>

      <div className="mt-8 sm:mx-auto sm:w-full sm:max-w-md">
        <Card padding="lg" className="shadow-xl border-slate-200/90">
          <CardBody className="p-0">
            <h2 className="mb-5 text-lg font-semibold text-slate-900">
              {t('auth.loginTitle')}
            </h2>

            {error && (
              <div className="mb-4 flex items-start gap-2.5 rounded-lg border border-danger-200 bg-danger-50 p-3 text-xs text-danger-700">
                <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
                <span>{error}</span>
              </div>
            )}

            <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
              <Input
                type="email"
                label={t('auth.email')}
                placeholder="student@university.edu"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                leftIcon={<Mail className="h-4 w-4" />}
                autoComplete="email"
                required
              />

              <Input
                variant="password"
                label={t('auth.password')}
                placeholder="••••••••"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                leftIcon={<Lock className="h-4 w-4" />}
                autoComplete="current-password"
                required
              />

              <Button
                type="submit"
                fullWidth
                size="lg"
                loading={submitting}
                rightIcon={<ArrowRight className="h-4 w-4" />}
              >
                {t('auth.signIn')}
              </Button>
            </form>

            <div className="mt-6 border-t border-slate-100 pt-5 text-center text-sm text-slate-600">
              {t('auth.noAccount')}{' '}
              <Link
                to="/register"
                className="font-semibold text-primary-600 hover:text-primary-700"
              >
                {t('auth.registerLink')}
              </Link>
            </div>
          </CardBody>
        </Card>
      </div>
    </div>
  );
};
