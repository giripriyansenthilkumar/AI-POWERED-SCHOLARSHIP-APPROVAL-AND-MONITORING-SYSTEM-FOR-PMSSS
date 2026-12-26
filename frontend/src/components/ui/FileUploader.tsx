import React, { useCallback, useEffect, useState } from 'react';
import { type Accept, type FileRejection, useDropzone } from 'react-dropzone';
import {
  AlertCircle,
  CheckCircle2,
  FileText,
  Image as ImageIcon,
  Loader2,
  Trash2,
  UploadCloud,
} from 'lucide-react';
import { cn, formatFileSize } from '@/lib/utils';
import type { ApplicationDocument } from '@/types';

const DEFAULT_ACCEPT: Accept = {
  'application/pdf': ['.pdf'],
  'image/jpeg': ['.jpg', '.jpeg'],
  'image/png': ['.png'],
};

const DEFAULT_MAX_BYTES = 15 * 1024 * 1024; // 15 MB

export interface FileUploaderProps {
  label?: string;
  description?: string;
  accept?: Accept;
  maxSizeBytes?: number;
  selectedFile?: File | null;
  existingDocument?: ApplicationDocument | null;
  onFileSelect: (file: File) => void | Promise<void>;
  onRemove?: () => void;
  uploading?: boolean;
  uploadProgress?: number;
  uploaded?: boolean;
  error?: string | null;
  disabled?: boolean;
  required?: boolean;
  className?: string;
}

export const FileUploader: React.FC<FileUploaderProps> = ({
  label,
  description = 'PDF, JPG, or PNG up to 15 MB',
  accept = DEFAULT_ACCEPT,
  maxSizeBytes = DEFAULT_MAX_BYTES,
  selectedFile,
  existingDocument,
  onFileSelect,
  onRemove,
  uploading = false,
  uploadProgress = 0,
  uploaded = false,
  error,
  disabled = false,
  required = false,
  className,
}) => {
  const [validationError, setValidationError] = useState<string | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);

  useEffect(() => {
    if (selectedFile && selectedFile.type.startsWith('image/')) {
      const objectUrl = URL.createObjectURL(selectedFile);
      setPreviewUrl(objectUrl);
      return () => URL.revokeObjectURL(objectUrl);
    }
    setPreviewUrl(null);
    return undefined;
  }, [selectedFile]);

  const onDrop = useCallback(
    (acceptedFiles: File[], rejections: FileRejection[]) => {
      setValidationError(null);

      if (rejections.length > 0) {
        const firstErr = rejections[0].errors[0];
        if (firstErr?.code === 'file-too-large') {
          setValidationError(`File exceeds maximum size of ${formatFileSize(maxSizeBytes)}`);
        } else if (firstErr?.code === 'file-invalid-type') {
          setValidationError('Unsupported file format. Please upload PDF, JPG, or PNG.');
        } else {
          setValidationError(firstErr?.message || 'Invalid file selected.');
        }
        return;
      }

      if (acceptedFiles.length > 0) {
        void onFileSelect(acceptedFiles[0]);
      }
    },
    [maxSizeBytes, onFileSelect]
  );

  const { getRootProps, getInputProps, isDragActive, isDragReject } = useDropzone({
    onDrop,
    accept,
    maxSize: maxSizeBytes,
    multiple: false,
    disabled: disabled || uploading,
  });

  const displayError = error || validationError;
  const activeFileName = selectedFile?.name || existingDocument?.file_name;
  const activeFileSize = selectedFile?.size ?? existingDocument?.file_size;
  const isImage =
    selectedFile?.type.startsWith('image/') ||
    existingDocument?.mime_type?.startsWith('image/');
  const hasFile = Boolean(selectedFile || existingDocument);
  const isSuccess = (uploaded || Boolean(existingDocument)) && !uploading && !displayError;

  return (
    <div className={cn('w-full', className)}>
      {label && (
        <label className="form-label">
          {label}
          {required && <span className="ml-1 text-danger-500">*</span>}
        </label>
      )}

      {!hasFile ? (
        <div
          {...getRootProps()}
          className={cn(
            'group relative flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed p-5 text-center transition-all',
            isDragActive && !isDragReject && 'border-primary-500 bg-primary-50/70',
            (isDragReject || displayError) && 'border-danger-400 bg-danger-50/40',
            !isDragActive && !displayError && 'border-slate-300 bg-slate-50/50 hover:border-primary-400 hover:bg-primary-50/30',
            (disabled || uploading) && 'cursor-not-allowed opacity-60'
          )}
        >
          <input {...getInputProps()} />
          <div className="mb-2.5 flex h-11 w-11 items-center justify-center rounded-full bg-white shadow-sm border border-slate-200 text-primary-600 group-hover:scale-105 transition-transform">
            <UploadCloud className="h-5 w-5" />
          </div>
          <p className="text-sm font-medium text-slate-800">
            {isDragActive ? 'Drop your document here' : 'Drag & drop file, or click to browse'}
          </p>
          <p className="mt-1 text-xs text-slate-500">{description}</p>
        </div>
      ) : (
        <div
          className={cn(
            'rounded-xl border bg-white p-3.5 transition-colors',
            displayError
              ? 'border-danger-300 bg-danger-50/20'
              : isSuccess
                ? 'border-success-300 bg-success-50/20'
                : 'border-slate-200'
          )}
        >
          <div className="flex items-center gap-3.5">
            {previewUrl || (existingDocument?.file_url && isImage) ? (
              <img
                src={previewUrl || existingDocument?.file_url}
                alt={activeFileName || 'Document preview'}
                className="h-14 w-14 shrink-0 rounded-lg border border-slate-200 object-cover bg-slate-100"
              />
            ) : (
              <div className="flex h-14 w-14 shrink-0 items-center justify-center rounded-lg border border-slate-200 bg-slate-50 text-slate-600">
                {isImage ? <ImageIcon className="h-6 w-6" /> : <FileText className="h-6 w-6 text-primary-600" />}
              </div>
            )}

            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2">
                <p className="truncate text-sm font-medium text-slate-900">
                  {activeFileName}
                </p>
                {uploading && <Loader2 className="h-4 w-4 animate-spin text-primary-600 shrink-0" />}
                {isSuccess && <CheckCircle2 className="h-4 w-4 text-success-600 shrink-0" />}
                {displayError && <AlertCircle className="h-4 w-4 text-danger-600 shrink-0" />}
              </div>

              <div className="mt-0.5 flex items-center gap-2 text-xs text-slate-500">
                {activeFileSize !== undefined && <span>{formatFileSize(activeFileSize)}</span>}
                {uploading && <span>• Uploading {uploadProgress}%</span>}
                {isSuccess && <span className="text-success-700 font-medium">• Ready</span>}
              </div>

              {uploading && (
                <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-slate-200">
                  <div
                    className="h-full rounded-full bg-primary-600 transition-all duration-200"
                    style={{ width: `${Math.min(100, Math.max(5, uploadProgress))}%` }}
                  />
                </div>
              )}
            </div>

            <div className="flex items-center gap-1.5 shrink-0">
              <div {...getRootProps()}>
                <input {...getInputProps()} />
                <button
                  type="button"
                  disabled={disabled || uploading}
                  className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                >
                  Replace
                </button>
              </div>
              {onRemove && (
                <button
                  type="button"
                  disabled={disabled || uploading}
                  onClick={() => {
                    setValidationError(null);
                    onRemove();
                  }}
                  className="rounded-lg p-1.5 text-slate-400 hover:bg-danger-50 hover:text-danger-600 disabled:opacity-50"
                  aria-label="Remove file"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              )}
            </div>
          </div>
        </div>
      )}

      {displayError && (
        <p className="mt-1.5 flex items-center gap-1 text-xs font-medium text-danger-600">
          <AlertCircle className="h-3.5 w-3.5 shrink-0" />
          <span>{displayError}</span>
        </p>
      )}
    </div>
  );
};
