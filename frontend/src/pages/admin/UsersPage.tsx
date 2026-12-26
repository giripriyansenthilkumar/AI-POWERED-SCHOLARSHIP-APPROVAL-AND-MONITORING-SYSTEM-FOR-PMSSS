import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import toast from 'react-hot-toast';
import { Edit3, Power, Search, UserPlus } from 'lucide-react';
import { adminApi } from '@/services/api';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { Input } from '@/components/ui/Input';
import { Modal } from '@/components/ui/Modal';
import { Pagination } from '@/components/ui/Pagination';
import { Select } from '@/components/ui/Select';
import { Table, type TableColumn } from '@/components/ui/Table';
import { extractErrorMessage, formatDate } from '@/lib/utils';
import type { User, UserRole } from '@/types';

export const UsersPage: React.FC = () => {
  const { t } = useTranslation();
  const queryClient = useQueryClient();

  const [search, setSearch] = useState('');
  const [roleFilter, setRoleFilter] = useState<UserRole | ''>('');
  const [statusFilter, setStatusFilter] = useState('');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);

  const [editingUser, setEditingUser] = useState<User | null>(null);
  const [newRole, setNewRole] = useState<UserRole>('applicant');

  const [createOpen, setCreateOpen] = useState(false);
  const [createForm, setCreateForm] = useState({
    full_name: '',
    email: '',
    phone: '',
    password: '',
    role: 'officer' as UserRole,
  });

  const { data, isLoading } = useQuery({
    queryKey: ['admin', 'users', search, roleFilter, statusFilter, page, pageSize],
    queryFn: () =>
      adminApi.getUsers({
        search: search || undefined,
        role: roleFilter || undefined,
        is_active: statusFilter || undefined,
        page,
        page_size: pageSize,
      }),
  });

  const updateRoleMutation = useMutation({
    mutationFn: ({ userId, role }: { userId: string; role: UserRole }) =>
      adminApi.updateUserRole(userId, role),
    onSuccess: () => {
      toast.success('User role updated');
      queryClient.invalidateQueries({ queryKey: ['admin', 'users'] });
      setEditingUser(null);
    },
    onError: (err) => toast.error(extractErrorMessage(err, 'Failed to update role')),
  });

  const toggleStatusMutation = useMutation({
    mutationFn: ({ userId, isActive }: { userId: string; isActive: boolean }) =>
      adminApi.toggleUserStatus(userId, isActive),
    onSuccess: () => {
      toast.success('User status updated');
      queryClient.invalidateQueries({ queryKey: ['admin', 'users'] });
    },
    onError: (err) => toast.error(extractErrorMessage(err, 'Failed to toggle user status')),
  });

  const createUserMutation = useMutation({
    mutationFn: () => adminApi.createUser(createForm),
    onSuccess: () => {
      toast.success('User created successfully');
      queryClient.invalidateQueries({ queryKey: ['admin', 'users'] });
      setCreateOpen(false);
      setCreateForm({
        full_name: '',
        email: '',
        phone: '',
        password: '',
        role: 'officer',
      });
    },
    onError: (err) => toast.error(extractErrorMessage(err, 'Failed to create user')),
  });

  const columns: TableColumn<User>[] = [
    {
      key: 'full_name',
      header: 'Name',
      render: (u) => (
        <div>
          <p className="font-medium text-slate-900">{u.full_name}</p>
          {u.phone && <p className="text-xs text-slate-500">{u.phone}</p>}
        </div>
      ),
    },
    {
      key: 'email',
      header: 'Email',
      render: (u) => <span className="text-xs text-slate-700">{u.email}</span>,
    },
    {
      key: 'role',
      header: 'Role',
      render: (u) => (
        <Badge
          variant={u.role === 'admin' ? 'danger' : u.role === 'officer' ? 'primary' : 'neutral'}
          showIcon={false}
          className="capitalize"
        >
          {u.role}
        </Badge>
      ),
    },
    {
      key: 'is_active',
      header: 'Status',
      render: (u) => (
        <Badge variant={u.is_active ? 'success' : 'neutral'}>
          {u.is_active ? 'Active' : 'Inactive'}
        </Badge>
      ),
    },
    {
      key: 'created_at',
      header: 'Created',
      render: (u) => <span className="text-xs text-slate-500">{formatDate(u.created_at)}</span>,
    },
    {
      key: 'actions',
      header: 'Actions',
      align: 'right',
      render: (u) => (
        <div className="flex justify-end gap-2">
          <Button
            size="sm"
            variant="outline"
            leftIcon={<Edit3 className="h-3.5 w-3.5" />}
            onClick={() => {
              setEditingUser(u);
              setNewRole(u.role);
            }}
          >
            Role
          </Button>
          <Button
            size="sm"
            variant={u.is_active ? 'ghost' : 'secondary'}
            leftIcon={<Power className="h-3.5 w-3.5" />}
            loading={
              toggleStatusMutation.isPending &&
              toggleStatusMutation.variables?.userId === u.id
            }
            onClick={() =>
              toggleStatusMutation.mutate({ userId: u.id, isActive: !u.is_active })
            }
          >
            {u.is_active ? 'Deactivate' : 'Activate'}
          </Button>
        </div>
      ),
    },
  ];

  const users = data?.items ?? [];
  const total = data?.total ?? 0;

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="font-display text-2xl font-bold text-slate-900">
            {t('admin.usersTitle')}
          </h1>
          <p className="mt-1 text-sm text-slate-500">
            Provision verification officers, manage roles, and control account access
          </p>
        </div>

        <Button
          leftIcon={<UserPlus className="h-4 w-4" />}
          onClick={() => setCreateOpen(true)}
        >
          Provision User
        </Button>
      </div>

      {/* Filters */}
      <Card padding="md">
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <Input
            placeholder="Search by name or email..."
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            leftIcon={<Search className="h-4 w-4" />}
          />
          <Select
            value={roleFilter}
            onChange={(val) => {
              setRoleFilter(val as UserRole | '');
              setPage(1);
            }}
            options={[
              { value: '', label: 'All Roles' },
              { value: 'applicant', label: 'Applicant' },
              { value: 'officer', label: 'Officer' },
              { value: 'admin', label: 'Admin' },
            ]}
          />
          <Select
            value={statusFilter}
            onChange={(val) => {
              setStatusFilter(val);
              setPage(1);
            }}
            options={[
              { value: '', label: 'All Statuses' },
              { value: 'true', label: 'Active Only' },
              { value: 'false', label: 'Inactive Only' },
            ]}
          />
        </div>
      </Card>

      {/* Users Table */}
      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-card">
        <Table
          columns={columns}
          data={users}
          keyExtractor={(u) => u.id}
          loading={isLoading}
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

      {/* Edit Role Modal */}
      <Modal
        isOpen={Boolean(editingUser)}
        onClose={() => setEditingUser(null)}
        title="Edit User Role"
        description={editingUser ? `Change role for ${editingUser.full_name} (${editingUser.email})` : undefined}
        size="sm"
        footer={
          <>
            <Button variant="outline" onClick={() => setEditingUser(null)}>
              Cancel
            </Button>
            <Button
              loading={updateRoleMutation.isPending}
              onClick={() =>
                editingUser &&
                updateRoleMutation.mutate({ userId: editingUser.id, role: newRole })
              }
            >
              Save Role
            </Button>
          </>
        }
      >
        <Select
          label="Role"
          value={newRole}
          onChange={(val) => setNewRole(val as UserRole)}
          options={[
            { value: 'applicant', label: 'Applicant' },
            { value: 'officer', label: 'Verification Officer' },
            { value: 'admin', label: 'Administrator' },
          ]}
        />
      </Modal>

      {/* Create User Modal */}
      <Modal
        isOpen={createOpen}
        onClose={() => setCreateOpen(false)}
        title="Provision New User"
        description="Create an officer, administrator, or applicant account."
        footer={
          <>
            <Button variant="outline" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button
              loading={createUserMutation.isPending}
              onClick={() => createUserMutation.mutate()}
            >
              Create Account
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <Input
            label="Full Name"
            value={createForm.full_name}
            onChange={(e) => setCreateForm({ ...createForm, full_name: e.target.value })}
            required
          />
          <Input
            type="email"
            label="Email"
            value={createForm.email}
            onChange={(e) => setCreateForm({ ...createForm, email: e.target.value })}
            required
          />
          <Input
            type="tel"
            label="Phone"
            value={createForm.phone}
            onChange={(e) => setCreateForm({ ...createForm, phone: e.target.value })}
          />
          <Select
            label="Role"
            value={createForm.role}
            onChange={(val) => setCreateForm({ ...createForm, role: val as UserRole })}
            options={[
              { value: 'officer', label: 'Verification Officer' },
              { value: 'admin', label: 'Administrator' },
              { value: 'applicant', label: 'Applicant' },
            ]}
          />
          <Input
            variant="password"
            label="Temporary Password"
            value={createForm.password}
            onChange={(e) => setCreateForm({ ...createForm, password: e.target.value })}
            required
          />
        </div>
      </Modal>
    </div>
  );
};
