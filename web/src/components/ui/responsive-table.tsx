"use client";

import * as React from "react";
import { cn } from "@/lib/utils";

export interface ResponsiveTableColumn<T> {
  key: string;
  header: string;
  align?: "left" | "right";
  isRowHeader?: boolean;
  renderCell: (row: T) => React.ReactNode;
}

export function ResponsiveTable<T>({
  caption,
  captionId,
  columns,
  rows,
  getRowKey,
  className,
}: {
  caption: string;
  captionId: string;
  columns: ResponsiveTableColumn<T>[];
  rows: T[];
  getRowKey: (row: T, index: number) => string | number;
  className?: string;
}) {
  return (
    <div
      tabIndex={0}
      role="region"
      aria-labelledby={captionId}
      className={cn("responsive-table-region", className)}
    >
      <table className="responsive-table">
        <caption id={captionId} className="sr-only">
          {caption}
        </caption>
        <thead>
          <tr>
            {columns.map((col) => (
              <th
                key={col.key}
                scope="col"
                className={col.align === "right" ? "text-right" : "text-left"}
              >
                {col.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, rowIndex) => (
            <tr key={getRowKey(row, rowIndex)}>
              {columns.map((col, colIndex) => {
                const isHeaderCell = col.isRowHeader ?? colIndex === 0;
                if (isHeaderCell) {
                  return (
                    <th key={col.key} scope="row">
                      {col.renderCell(row)}
                    </th>
                  );
                }
                return (
                  <td
                    key={col.key}
                    data-label={col.header}
                    className={col.align === "right" ? "text-right" : "text-left"}
                  >
                    {col.renderCell(row)}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
