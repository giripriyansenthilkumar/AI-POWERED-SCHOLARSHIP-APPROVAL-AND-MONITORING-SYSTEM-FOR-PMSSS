import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { ACCESS_TOKEN_KEY, REFRESH_TOKEN_KEY, clearAuthTokens } from '@/lib/axios';
import { authApi } from '@/services/api';
import type { LoginRequest, RegisterRequest, User, UserRole } from '@/types';

interface DecodedJwtPayload {
  sub?: string;
  user_id?: string;
  email?: string;
  full_name?: string;
  name?: string;
  role?: UserRole;
  exp?: number;
  is_active?: boolean;
}

interface AuthContextValue {
  user: User | null;
  isAuthenticated: boolean;
  loading: boolean;
  login: (credentials: LoginRequest) => Promise<User>;
  register: (payload: RegisterRequest) => Promise<User>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

function decodeJwtToken(token: string): DecodedJwtPayload | null {
  try {
    const parts = token.split('.');
    if (parts.length < 2) return null;
    const base64Url = parts[1];
    const base64 = base64Url.replace(/-/g, '+').replace(/_/g, '/');
    const padded = base64.padEnd(base64.length + ((4 - (base64.length % 4)) % 4), '=');
    const jsonPayload = decodeURIComponent(
      atob(padded)
        .split('')
        .map((c) => `%${`00${c.charCodeAt(0).toString(16)}`.slice(-2)}`)
        .join('')
    );
    return JSON.parse(jsonPayload) as DecodedJwtPayload;
  } catch {
    return null;
  }
}

function isTokenExpired(payload: DecodedJwtPayload | null): boolean {
  if (!payload?.exp) return false;
  return payload.exp * 1000 < Date.now();
}

function userFromTokenPayload(payload: DecodedJwtPayload): User {
  return {
    id: payload.user_id || payload.sub || '',
    email: payload.email || '',
    full_name: payload.full_name || payload.name || payload.email?.split('@')[0] || 'User',
    role: payload.role || 'applicant',
    is_active: payload.is_active ?? true,
    created_at: new Date().toISOString(),
  };
}

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState<boolean>(true);

  const hydrateFromStorage = useCallback(async () => {
    const token = localStorage.getItem(ACCESS_TOKEN_KEY);
    if (!token) {
      setUser(null);
      setLoading(false);
      return;
    }

    const decoded = decodeJwtToken(token);
    if (!decoded || isTokenExpired(decoded)) {
      const refreshToken = localStorage.getItem(REFRESH_TOKEN_KEY);
      if (refreshToken) {
        try {
          const refreshed = await authApi.refreshToken(refreshToken);
          localStorage.setItem(ACCESS_TOKEN_KEY, refreshed.access_token);
          if (refreshed.refresh_token) {
            localStorage.setItem(REFRESH_TOKEN_KEY, refreshed.refresh_token);
          }
          if (refreshed.user) {
            setUser(refreshed.user);
          } else {
            const newPayload = decodeJwtToken(refreshed.access_token);
            setUser(newPayload ? userFromTokenPayload(newPayload) : null);
          }
          setLoading(false);
          return;
        } catch {
          clearAuthTokens();
          setUser(null);
          setLoading(false);
          return;
        }
      }
      clearAuthTokens();
      setUser(null);
      setLoading(false);
      return;
    }

    // Set decoded user immediately for fast render, then enrich from /auth/me if available
    setUser(userFromTokenPayload(decoded));
    try {
      const me = await authApi.getMe();
      setUser(me);
    } catch {
      // Keep decoded JWT user if /auth/me is unavailable offline, unless token cleared by 401 handler
      if (!localStorage.getItem(ACCESS_TOKEN_KEY)) {
        setUser(null);
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void hydrateFromStorage();
  }, [hydrateFromStorage]);

  const login = useCallback(async (credentials: LoginRequest): Promise<User> => {
    const response = await authApi.login(credentials);
    localStorage.setItem(ACCESS_TOKEN_KEY, response.access_token);
    if (response.refresh_token) {
      localStorage.setItem(REFRESH_TOKEN_KEY, response.refresh_token);
    }

    let resolvedUser = response.user;
    if (!resolvedUser) {
      const decoded = decodeJwtToken(response.access_token);
      if (decoded) {
        resolvedUser = userFromTokenPayload(decoded);
      } else {
        resolvedUser = await authApi.getMe();
      }
    }
    setUser(resolvedUser);
    return resolvedUser;
  }, []);

  const register = useCallback(async (payload: RegisterRequest): Promise<User> => {
    const response = await authApi.register(payload);
    localStorage.setItem(ACCESS_TOKEN_KEY, response.access_token);
    if (response.refresh_token) {
      localStorage.setItem(REFRESH_TOKEN_KEY, response.refresh_token);
    }

    let resolvedUser = response.user;
    if (!resolvedUser) {
      const decoded = decodeJwtToken(response.access_token);
      if (decoded) {
        resolvedUser = userFromTokenPayload(decoded);
      } else {
        resolvedUser = await authApi.getMe();
      }
    }
    setUser(resolvedUser);
    return resolvedUser;
  }, []);

  const logout = useCallback(async () => {
    try {
      if (localStorage.getItem(ACCESS_TOKEN_KEY)) {
        await authApi.logout();
      }
    } catch {
      // Ignore logout API errors when clearing client session
    } finally {
      clearAuthTokens();
      setUser(null);
    }
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      isAuthenticated: Boolean(user),
      loading,
      login,
      register,
      logout,
      refreshUser: hydrateFromStorage,
    }),
    [user, loading, login, register, logout, hydrateFromStorage]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
};

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
}
