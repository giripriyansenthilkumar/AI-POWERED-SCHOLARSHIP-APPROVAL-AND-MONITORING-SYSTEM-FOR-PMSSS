import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Document, Page, pdfjs } from 'react-pdf';
import 'react-pdf/dist/Page/AnnotationLayer.css';
import 'react-pdf/dist/Page/TextLayer.css';
import {
  ChevronLeft,
  ChevronRight,
  Eye,
  EyeOff,
  FileWarning,
  Maximize2,
  RotateCcw,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import { cn } from '@/lib/utils';
import { BoundingBoxOverlay } from './BoundingBoxOverlay';
import type { ExtractedField } from '@/types';

pdfjs.GlobalWorkerOptions.workerSrc = new URL(
  'pdfjs-dist/build/pdf.worker.min.mjs',
  import.meta.url
).toString();

export interface DocumentViewerProps {
  fileUrl?: string;
  mimeType?: string;
  fileName?: string;
  fields?: ExtractedField[];
  selectedFieldId?: string | null;
  onSelectField?: (field: ExtractedField) => void;
  initialPage?: number;
  className?: string;
}

export const DocumentViewer: React.FC<DocumentViewerProps> = ({
  fileUrl,
  mimeType = '',
  fileName = 'Document',
  fields = [],
  selectedFieldId,
  onSelectField,
  initialPage = 1,
  className,
}) => {
  const viewportRef = useRef<HTMLDivElement>(null);

  const [containerWidth, setContainerWidth] = useState<number>(640);
  const [zoom, setZoom] = useState<number>(1);
  const [fitWidthMode, setFitWidthMode] = useState<boolean>(true);
  const [numPages, setNumPages] = useState<number>(1);
  const [pageNumber, setPageNumber] = useState<number>(initialPage);
  const [showBoxes, setShowBoxes] = useState<boolean>(true);

  const [renderedSize, setRenderedSize] = useState<{ width: number; height: number }>({
    width: 0,
    height: 0,
  });
  const [naturalImageSize, setNaturalImageSize] = useState<{ width: number; height: number }>({
    width: 0,
    height: 0,
  });

  const [pan, setPan] = useState<{ x: number; y: number }>({ x: 0, y: 0 });
  const [isDragging, setIsDragging] = useState<boolean>(false);
  const dragStartRef = useRef<{ x: number; y: number; panX: number; panY: number }>({
    x: 0,
    y: 0,
    panX: 0,
    panY: 0,
  });
  const [loadError, setLoadError] = useState<string | null>(null);

  const isPdf =
    mimeType.toLowerCase().includes('pdf') ||
    fileUrl?.toLowerCase().endsWith('.pdf') ||
    fileName.toLowerCase().endsWith('.pdf');

  useEffect(() => {
    setPageNumber(initialPage);
    setPan({ x: 0, y: 0 });
    setLoadError(null);
  }, [fileUrl, initialPage]);

  useEffect(() => {
    const el = viewportRef.current;
    if (!el) return;

    const observer = new ResizeObserver((entries) => {
      for (const entry of entries) {
        if (entry.contentRect.width > 0) {
          setContainerWidth(Math.max(280, entry.contentRect.width - 32));
        }
      }
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  // Recompute image rendered dimensions whenever containerWidth, zoom, or fitWidthMode changes
  useEffect(() => {
    if (isPdf || naturalImageSize.width <= 0 || naturalImageSize.height <= 0) return;

    const baseWidth = fitWidthMode
      ? containerWidth
      : Math.min(naturalImageSize.width, containerWidth);
    const targetWidth = Math.round(baseWidth * zoom);
    const aspect = naturalImageSize.height / naturalImageSize.width;
    setRenderedSize({
      width: targetWidth,
      height: Math.round(targetWidth * aspect),
    });
  }, [isPdf, naturalImageSize, containerWidth, zoom, fitWidthMode]);

  const handleZoomIn = () => {
    setFitWidthMode(false);
    setZoom((prev) => Math.min(3, Number((prev + 0.25).toFixed(2))));
  };

  const handleZoomOut = () => {
    setFitWidthMode(false);
    setZoom((prev) => Math.max(0.5, Number((prev - 0.25).toFixed(2))));
  };

  const handleFitWidth = () => {
    setFitWidthMode(true);
    setZoom(1);
    setPan({ x: 0, y: 0 });
  };

  const handleReset = () => {
    setFitWidthMode(false);
    setZoom(1);
    setPan({ x: 0, y: 0 });
  };

  const handleMouseDown = (e: React.MouseEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    setIsDragging(true);
    dragStartRef.current = {
      x: e.clientX,
      y: e.clientY,
      panX: pan.x,
      panY: pan.y,
    };
  };

  const handleMouseMove = useCallback(
    (e: React.MouseEvent<HTMLDivElement>) => {
      if (!isDragging) return;
      const dx = e.clientX - dragStartRef.current.x;
      const dy = e.clientY - dragStartRef.current.y;
      setPan({
        x: dragStartRef.current.panX + dx,
        y: dragStartRef.current.panY + dy,
      });
    },
    [isDragging]
  );

  const handleMouseUp = () => {
    setIsDragging(false);
  };

  const pdfWidth = Math.round(containerWidth * zoom);

  return (
    <div className={cn('flex h-full flex-col overflow-hidden rounded-xl border border-slate-200 bg-slate-900', className)}>
      {/* Viewer Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-700 bg-slate-800 px-3 py-2 text-slate-200">
        <div className="flex items-center gap-1.5 min-w-0">
          <span className="truncate max-w-[180px] text-xs font-medium text-slate-200">
            {fileName}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-1">
          <button
            type="button"
            onClick={handleZoomOut}
            className="rounded-md p-1.5 text-slate-300 hover:bg-slate-700 hover:text-white"
            title="Zoom out"
            aria-label="Zoom out"
          >
            <ZoomOut className="h-4 w-4" />
          </button>
          <span className="min-w-[46px] text-center font-mono text-xs text-slate-300">
            {Math.round(zoom * 100)}%
          </span>
          <button
            type="button"
            onClick={handleZoomIn}
            className="rounded-md p-1.5 text-slate-300 hover:bg-slate-700 hover:text-white"
            title="Zoom in"
            aria-label="Zoom in"
          >
            <ZoomIn className="h-4 w-4" />
          </button>
          <button
            type="button"
            onClick={handleFitWidth}
            className={cn(
              'rounded-md px-2 py-1 text-xs font-medium transition-colors',
              fitWidthMode
                ? 'bg-primary-600 text-white'
                : 'text-slate-300 hover:bg-slate-700 hover:text-white'
            )}
            title="Fit to width"
          >
            <Maximize2 className="h-3.5 w-3.5 inline mr-1" />
            Fit
          </button>
          <button
            type="button"
            onClick={handleReset}
            className="rounded-md p-1.5 text-slate-300 hover:bg-slate-700 hover:text-white"
            title="Reset zoom and pan"
            aria-label="Reset view"
          >
            <RotateCcw className="h-4 w-4" />
          </button>

          {fields.length > 0 && (
            <button
              type="button"
              onClick={() => setShowBoxes((prev) => !prev)}
              className={cn(
                'ml-1 inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium transition-colors',
                showBoxes
                  ? 'bg-emerald-600/20 text-emerald-300 border border-emerald-500/40'
                  : 'text-slate-300 hover:bg-slate-700'
              )}
              title="Toggle bounding boxes"
            >
              {showBoxes ? <Eye className="h-3.5 w-3.5" /> : <EyeOff className="h-3.5 w-3.5" />}
              <span>Boxes</span>
            </button>
          )}
        </div>

        {isPdf && (
          <div className="flex items-center gap-1 text-xs">
            <button
              type="button"
              disabled={pageNumber <= 1}
              onClick={() => setPageNumber((p) => Math.max(1, p - 1))}
              className="rounded-md p-1 text-slate-300 hover:bg-slate-700 disabled:opacity-40"
              aria-label="Previous page"
            >
              <ChevronLeft className="h-4 w-4" />
            </button>
            <span className="font-mono text-slate-300">
              {pageNumber} / {numPages}
            </span>
            <button
              type="button"
              disabled={pageNumber >= numPages}
              onClick={() => setPageNumber((p) => Math.min(numPages, p + 1))}
              className="rounded-md p-1 text-slate-300 hover:bg-slate-700 disabled:opacity-40"
              aria-label="Next page"
            >
              <ChevronRight className="h-4 w-4" />
            </button>
          </div>
        )}
      </div>

      {/* Document Viewport */}
      <div
        ref={viewportRef}
        onMouseDown={handleMouseDown}
        onMouseMove={handleMouseMove}
        onMouseUp={handleMouseUp}
        onMouseLeave={handleMouseUp}
        className={cn(
          'relative flex-1 overflow-auto p-4 select-none bg-slate-950/90',
          isDragging ? 'cursor-grabbing' : 'cursor-grab'
        )}
      >
        {!fileUrl ? (
          <div className="flex h-full min-h-[360px] flex-col items-center justify-center text-slate-400">
            <FileWarning className="h-10 w-10 mb-2 opacity-60" />
            <p className="text-sm">No document selected for preview</p>
          </div>
        ) : loadError ? (
          <div className="flex h-full min-h-[360px] flex-col items-center justify-center text-center text-slate-300 px-4">
            <FileWarning className="h-10 w-10 mb-2 text-warning-400" />
            <p className="text-sm font-medium">Unable to render document preview</p>
            <p className="mt-1 text-xs text-slate-400 max-w-sm">{loadError}</p>
          </div>
        ) : (
          <div
            className="mx-auto flex justify-center"
            style={{
              transform: `translate(${pan.x}px, ${pan.y}px)`,
              transition: isDragging ? 'none' : 'transform 120ms ease-out',
            }}
          >
            <div className="relative inline-block shadow-2xl bg-white">
              {isPdf ? (
                <Document
                  file={fileUrl}
                  onLoadSuccess={({ numPages: total }) => {
                    setNumPages(total);
                    setLoadError(null);
                  }}
                  onLoadError={(err) => setLoadError(err.message)}
                  loading={
                    <div className="flex h-96 w-80 items-center justify-center bg-slate-800 text-xs text-slate-300">
                      Loading PDF document...
                    </div>
                  }
                >
                  <Page
                    pageNumber={pageNumber}
                    width={pdfWidth}
                    renderTextLayer={false}
                    renderAnnotationLayer={false}
                    onRenderSuccess={(page) => {
                      const viewport = page.getViewport({ scale: pdfWidth / page.originalWidth });
                      setRenderedSize({
                        width: Math.round(viewport.width),
                        height: Math.round(viewport.height),
                      });
                    }}
                  />
                </Document>
              ) : (
                <img
                  src={fileUrl}
                  alt={fileName}
                  draggable={false}
                  style={{
                    width: renderedSize.width > 0 ? renderedSize.width : '100%',
                    height: renderedSize.height > 0 ? renderedSize.height : 'auto',
                  }}
                  className="block max-w-none"
                  onLoad={(e) => {
                    const img = e.currentTarget;
                    setNaturalImageSize({
                      width: img.naturalWidth,
                      height: img.naturalHeight,
                    });
                    setLoadError(null);
                  }}
                  onError={() => setLoadError('Failed to load document image.')}
                />
              )}

              {renderedSize.width > 0 && renderedSize.height > 0 && (
                <BoundingBoxOverlay
                  fields={fields}
                  width={renderedSize.width}
                  height={renderedSize.height}
                  currentPage={pageNumber}
                  selectedFieldId={selectedFieldId}
                  onSelectField={onSelectField}
                  visible={showBoxes}
                />
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
