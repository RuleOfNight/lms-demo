import { memo, useState } from "react";
import { Table2, ChevronDown, ChevronLeft, ChevronRight } from "lucide-react";
import "./chatTable.css";

export type TableData = {
  title: string;
  columns: { name: string; numeric: boolean }[];
  rows: { text: string; percent?: number | null; low?: boolean }[][];
  note?: string;
};

const pageSize = 10;

export const ChatTable = memo(function ChatTable({
  data,
}: {
  data: TableData;
}) {
  const [page, setPage] = useState(0);
  const start = page * pageSize;
  const total = data.rows.length;
  const end = Math.min(total, start + pageSize);
  const numbered = total > 1;
  return (
    <details
      className={
        "chatTable" +
        (data.columns.length > 2 ? " wide" : "") +
        (data.columns.length > 4 ? " dense" : "")
      }
      open
    >
      <summary>
        <Table2 />
        <span>{data.title}</span>
        {numbered && <span className="rowCount">{total} dòng</span>}
        <ChevronDown />
      </summary>
      <div
        className="tableScroll"
        tabIndex={0}
        role="region"
        aria-label={data.title}
      >
        <table aria-label={data.title}>
          <thead>
            <tr>
              {numbered && (
                <th scope="col" className="ordinal">
                  STT
                </th>
              )}
              {data.columns.map((column, i) => (
                <th
                  scope="col"
                  key={i}
                  className={column.numeric ? "numeric" : ""}
                >
                  {column.name}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.rows.slice(start, end).map((row, i) => (
              <tr key={start + i}>
                {numbered && <td className="ordinal">{start + i + 1}</td>}
                {row.map((cell, j) => (
                  <td
                    key={j}
                    className={data.columns[j].numeric ? "numeric" : ""}
                  >
                    {cell.percent != null || cell.low ? (
                      <span className={"scoreValue" + (cell.low ? " low" : "")}>
                        {cell.percent != null && (
                          <span className="meter" aria-hidden="true">
                            <span style={{ width: cell.percent + "%" }} />
                          </span>
                        )}
                        <span>{cell.text}</span>
                      </span>
                    ) : (
                      cell.text
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {total > pageSize && (
        <div className="tablePages">
          <span aria-live="polite">
            Dòng {start + 1}–{end} / {total}
          </span>
          <button
            aria-label="Trang trước"
            disabled={!page}
            onClick={() => setPage(page - 1)}
          >
            <ChevronLeft />
          </button>
          <span>
            {page + 1} / {Math.ceil(total / pageSize)}
          </span>
          <button
            aria-label="Trang sau"
            disabled={end === total}
            onClick={() => setPage(page + 1)}
          >
            <ChevronRight />
          </button>
        </div>
      )}
      {data.note && <p className="tableNote">{data.note}</p>}
    </details>
  );
});
