import { useEffect, useId, useState } from "react";
import {
  ArrowDownWideNarrow,
  Ban,
  Calculator,
  ChevronDown,
  Database,
  ListChecks,
  PenLine,
  ShieldCheck,
  TextSearch,
  type LucideIcon,
} from "lucide-react";
import "./thoughts.css";

// One thing the server did, in its own words. See backend/trace.py.
export type Step = {
  icon: string;
  text: string;
  detail?: string;
  ms?: number;
  state?: "run" | "stop";
};

const icons: Record<string, LucideIcon> = {
  ask: TextSearch,
  access: ShieldCheck,
  read: Database,
  sort: ArrowDownWideNarrow,
  calc: Calculator,
  write: PenLine,
  check: ListChecks,
};

export function duration(ms: number) {
  if (ms < 1) return "<1 ms";
  return ms >= 1000
    ? (ms / 1000).toLocaleString("vi-VN", { maximumFractionDigits: 1 }) +
        " giây"
    : Math.round(ms) + " ms";
}

function Elapsed() {
  const [ms, setMs] = useState(0);
  useEffect(() => {
    const started = performance.now();
    const timer = setInterval(() => setMs(performance.now() - started), 100);
    return () => clearInterval(timer);
  }, []);
  return (
    <span className="stepTime" aria-hidden="true">
      {(ms / 1000).toLocaleString("vi-VN", {
        minimumFractionDigits: 1,
        maximumFractionDigits: 1,
      })}{" "}
      giây
    </span>
  );
}

function Steps({ steps }: { steps: Step[] }) {
  return (
    <ol className="stepList">
      {steps.map((step, i) => {
        const Icon =
          step.state === "stop" ? Ban : (icons[step.icon] ?? TextSearch);
        return (
          <li key={i} className={step.state}>
            <span className="stepIcon">
              <Icon />
            </span>
            <div>
              <span className="stepText">
                {step.state === "run"
                  ? "Đang " +
                    step.text.charAt(0).toLowerCase() +
                    step.text.slice(1)
                  : step.text}
              </span>
              {step.detail && <small>{step.detail}</small>}
            </div>
            {step.state === "run" ? (
              <Elapsed />
            ) : (
              step.ms != null && (
                <span className="stepTime">{duration(step.ms)}</span>
              )
            )}
          </li>
        );
      })}
    </ol>
  );
}

// While waiting, every step is on show. Afterwards they fold into one line.
export function LiveThoughts({ steps }: { steps: Step[] }) {
  return (
    <div className="thoughts live">
      <Steps
        steps={
          steps.length
            ? steps
            : [{ icon: "ask", text: "Gửi câu hỏi", state: "run" }]
        }
      />
    </div>
  );
}

export function Thoughts({
  title,
  steps = [],
  total,
}: {
  title?: string;
  steps?: Step[];
  total?: number;
}) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const heading = title ?? steps.at(-1)?.text;
  if (!heading) return null;
  const line = (
    <>
      <span className="thoughtsTitle">{heading}</span>
      {total != null && <span className="stepTime">{duration(total)}</span>}
    </>
  );
  // Chats saved by older versions have no steps to show.
  if (!steps.length)
    return (
      <div className="thoughts">
        <p>{line}</p>
      </div>
    );
  return (
    <div className={"thoughts" + (open ? " open" : "")}>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        title={open ? "Thu gọn các bước" : "Xem các bước"}
        onClick={() => setOpen(!open)}
      >
        {line}
        <ChevronDown />
      </button>
      <div className="stepDrawer" id={id} inert={!open}>
        <Steps steps={steps} />
      </div>
    </div>
  );
}
