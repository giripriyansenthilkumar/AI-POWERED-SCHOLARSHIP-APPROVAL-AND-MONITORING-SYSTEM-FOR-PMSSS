import React, { useMemo, useState } from 'react';
import { Layer, Rect, Stage } from 'react-konva';
import { cn, formatPercentage } from '@/lib/utils';
import type { ExtractedField, MatchStatus } from '@/types';

export interface BoundingBoxOverlayProps {
  fields: ExtractedField[];
  width: number;
  height: number;
  currentPage?: number;
  selectedFieldId?: string | null;
  onSelectField?: (field: ExtractedField) => void;
  visible?: boolean;
}

const STATUS_COLORS: Record<
  MatchStatus,
  { stroke: string; fill: string; selectedFill: string; badgeClass: string }
> = {
  MATCH: {
    stroke: '#10b981',
    fill: 'rgba(16, 185, 129, 0.14)',
    selectedFill: 'rgba(16, 185, 129, 0.28)',
    badgeClass: 'bg-success-600 text-white',
  },
  REVIEW: {
    stroke: '#f59e0b',
    fill: 'rgba(245, 158, 11, 0.16)',
    selectedFill: 'rgba(245, 158, 11, 0.30)',
    badgeClass: 'bg-warning-500 text-white',
  },
  MISMATCH: {
    stroke: '#ef4444',
    fill: 'rgba(239, 68, 68, 0.18)',
    selectedFill: 'rgba(239, 68, 68, 0.32)',
    badgeClass: 'bg-danger-600 text-white',
  },
};

export const BoundingBoxOverlay: React.FC<BoundingBoxOverlayProps> = ({
  fields,
  width,
  height,
  currentPage = 1,
  selectedFieldId,
  onSelectField,
  visible = true,
}) => {
  const [hoveredField, setHoveredField] = useState<{
    field: ExtractedField;
    x: number;
    y: number;
  } | null>(null);

  const pageBoxes = useMemo(() => {
    if (!visible || width <= 0 || height <= 0) return [];

    return fields
      .filter((field) => {
        if (!field.bbox) return false;
        const fieldPage = field.bbox.page ?? field.page ?? 1;
        return fieldPage === currentPage;
      })
      .map((field) => {
        const bbox = field.bbox!;
        const isNormalized =
          bbox.normalized ??
          (bbox.x <= 1 && bbox.y <= 1 && bbox.width <= 1 && bbox.height <= 1);

        let rx: number;
        let ry: number;
        let rw: number;
        let rh: number;

        if (isNormalized) {
          rx = bbox.x * width;
          ry = bbox.y * height;
          rw = bbox.width * width;
          rh = bbox.height * height;
        } else {
          const refW = bbox.image_width || width;
          const refH = bbox.image_height || height;
          const scaleX = width / refW;
          const scaleY = height / refH;
          rx = bbox.x * scaleX;
          ry = bbox.y * scaleY;
          rw = bbox.width * scaleX;
          rh = bbox.height * scaleY;
        }

        return {
          field,
          x: rx,
          y: ry,
          width: Math.max(4, rw),
          height: Math.max(4, rh),
        };
      });
  }, [fields, currentPage, visible, width, height]);

  if (!visible || width <= 0 || height <= 0) return null;

  return (
    <div
      className="pointer-events-auto absolute inset-0 z-10"
      style={{ width, height }}
    >
      <Stage width={width} height={height}>
        <Layer>
          {pageBoxes.map(({ field, x, y, width: bw, height: bh }) => {
            const palette = STATUS_COLORS[field.status] || STATUS_COLORS.REVIEW;
            const isSelected = selectedFieldId === field.id;
            const isHovered = hoveredField?.field.id === field.id;

            return (
              <Rect
                key={field.id}
                x={x}
                y={y}
                width={bw}
                height={bh}
                stroke={palette.stroke}
                strokeWidth={isSelected ? 3 : isHovered ? 2.5 : 1.75}
                fill={isSelected || isHovered ? palette.selectedFill : palette.fill}
                cornerRadius={4}
                shadowColor={isSelected ? palette.stroke : undefined}
                shadowBlur={isSelected ? 10 : 0}
                onMouseEnter={(e) => {
                  const stage = e.target.getStage();
                  if (stage) {
                    stage.container().style.cursor = 'pointer';
                  }
                  setHoveredField({
                    field,
                    x: Math.min(width - 220, Math.max(8, x)),
                    y: y > 90 ? y - 82 : y + bh + 8,
                  });
                }}
                onMouseLeave={(e) => {
                  const stage = e.target.getStage();
                  if (stage) {
                    stage.container().style.cursor = 'grab';
                  }
                  setHoveredField((prev) => (prev?.field.id === field.id ? null : prev));
                }}
                onClick={(e) => {
                  e.cancelBubble = true;
                  onSelectField?.(field);
                }}
                onTap={(e) => {
                  e.cancelBubble = true;
                  onSelectField?.(field);
                }}
              />
            );
          })}
        </Layer>
      </Stage>

      {hoveredField && (
        <div
          className="pointer-events-none absolute z-20 w-56 rounded-lg border border-slate-200 bg-slate-900/95 p-2.5 text-xs text-white shadow-xl backdrop-blur-sm"
          style={{
            left: hoveredField.x,
            top: Math.max(8, Math.min(height - 92, hoveredField.y)),
          }}
        >
          <div className="flex items-center justify-between gap-2">
            <span className="font-semibold truncate">
              {hoveredField.field.field_label || hoveredField.field.field_name}
            </span>
            <span
              className={cn(
                'rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase',
                STATUS_COLORS[hoveredField.field.status]?.badgeClass || 'bg-slate-600'
              )}
            >
              {hoveredField.field.status}
            </span>
          </div>
          <p className="mt-1 truncate text-slate-200">
            Extracted: <span className="font-medium text-white">{hoveredField.field.extracted_value || '—'}</span>
          </p>
          <div className="mt-1 flex items-center justify-between text-[11px] text-slate-400">
            <span>OCR Conf: {formatPercentage(hoveredField.field.confidence)}</span>
            <span>Match: {formatPercentage(hoveredField.field.match_score)}</span>
          </div>
        </div>
      )}
    </div>
  );
};
