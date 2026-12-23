import { useId, useState } from "react";
import { ChevronDown } from "lucide-react";
import "./thoughts.css";

export type LogEntry = { stage: number; ms: number };

export function duration(ms: number) {
  return ms >= 1000
    ? (ms / 1000).toLocaleString("vi-VN", { maximumFractionDigits: 1 }) +
        " giây"
    : Math.max(1, Math.round(ms)) + " ms";
}

// One line shows the newest step. Opening it lists everything so far.
export function Thoughts({
  title,
  lines,
  total,
  live = false,
}: {
  title?: string;
  lines: { text: string }[];
  total?: number;
  live?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const latest = title ?? lines.at(-1)?.text;
  if (!latest) return null;
  return (
    <div className={"thoughts" + (live ? " live" : "") + (open ? " open" : "")}>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        title={open ? "Thu gọn các bước" : "Xem các bước"}
        onClick={() => setOpen(!open)}
      >
        <span className="latestLog" role={live ? "status" : undefined}>
          <span key={latest}>{latest}</span>
        </span>
        {total != null && <span className="logTime">{duration(total)}</span>}
        <ChevronDown />
      </button>
      <div className="logDrawer" id={id} inert={!open}>
        <ol>
          {lines.map((line, i) => (
            <li key={i}>
              <span>{line.text}</span>
            </li>
          ))}
        </ol>
      </div>
    </div>
  );
}
