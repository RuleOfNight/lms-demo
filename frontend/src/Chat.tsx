import {
  useEffect,
  useRef,
  useState,
  useLayoutEffect,
  type ReactNode,
} from "react";
import { Thoughts, type LogEntry } from "./Thoughts";
import { ChatTable, type TableData } from "./ChatTable";
import { Check, Copy, Table2, ArrowDown } from "lucide-react";

export type Turn = {
  id: number;
  question: string;
  reply: string;
  failed?: boolean;
  ms?: number;
  log?: LogEntry[];
  operation?: string;
  suggestion?: string;
  table?: TableData;
};
// The server reports 12 technical stages. People only need these four.
const phases = [
  { until: 6, text: "Đọc hiểu câu hỏi" },
  { until: 7, text: "Kiểm tra quyền" },
  { until: 11, text: "Tra cứu dữ liệu" },
  { until: 12, text: "Soạn câu trả lời" },
];
function stepLines(log: LogEntry[] = []) {
  const last = Math.max(0, ...log.map(({ stage }) => stage));
  const count = last ? phases.findIndex(({ until }) => last <= until) + 1 : 0;
  return phases.slice(0, count);
}

export async function readChat<T>(
  response: Response,
  onStage: (stage: number) => void,
) {
  if (
    !response.headers.get("content-type")?.includes("ndjson") ||
    !response.body
  )
    return { ok: response.ok, data: (await response.json()) as T };
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) throw new Error("Incomplete chat response");
      buffer += value;
      const lines = buffer.split("\n");
      buffer = lines.pop()!;
      for (const line of lines) {
        if (!line.trim()) continue;
        const event = JSON.parse(line);
        if (event.result)
          return { ok: event.status === 200, data: event.result as T };
        if (event.stage) onStage(event.stage);
      }
    }
  } finally {
    reader.releaseLock();
  }
}

function CopyAnswer({ value }: { value: string }) {
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    const timer = setTimeout(() => setCopied(false), 1600);
    return () => clearTimeout(timer);
  }, [copied]);
  return (
    <button
      title="Sao chép câu trả lời"
      aria-label="Sao chép câu trả lời"
      onClick={async () => {
        await navigator.clipboard.writeText(value);
        setCopied(true);
      }}
    >
      {copied ? (
        <>
          <Check /> Đã chép
        </>
      ) : (
        <Copy />
      )}
    </button>
  );
}

// The suggestion shows as the placeholder. Tab, or this button, fills it in.
export function FillHint({ fill }: { fill: () => void }) {
  return (
    <button
      type="button"
      className="fillHint"
      title="Điền câu gợi ý"
      aria-label="Điền câu gợi ý"
      onClick={fill}
    >
      Tab
    </button>
  );
}

export function Conversation({
  turns,
  pending,
  log: steps,
  mock,
  focus,
  playing,
  finish,
  showRows,
  welcome,
}: {
  turns: Turn[];
  pending: string;
  log: LogEntry[];
  mock: boolean;
  focus: boolean;
  playing: boolean;
  finish: () => void;
  showRows?: () => void;
  welcome: ReactNode;
}) {
  const log = useRef<HTMLDivElement>(null);
  const pinned = useRef(true);
  const [away, setAway] = useState(false);
  const [visible, setVisible] = useState("");
  const last = turns.at(-1);
  useLayoutEffect(() => {
    if (!playing || !last) return;
    const reduced = matchMedia("(prefers-reduced-motion: reduce)");
    if (reduced.matches) {
      finish();
      return;
    }
    const chars = Array.from(last.reply.normalize("NFC"));
    const start = performance.now();
    const delay = Math.min(24, 4200 / chars.length);
    let frame = 0,
      index = 0;
    setVisible("");
    function tick(now: number) {
      const next = Math.floor((now - start) / delay);
      if (next >= chars.length || reduced.matches) {
        finish();
        return;
      }
      if (next > index) {
        index = next;
        setVisible(chars.slice(0, index).join(""));
      }
      frame = requestAnimationFrame(tick);
    }
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [playing, last, finish]);
  useLayoutEffect(() => {
    if (pending || !last) {
      pinned.current = true;
      setAway(false);
    }
  }, [pending, last]);
  useLayoutEffect(() => {
    const el = log.current;
    if (!el || !pinned.current) return;
    // A large result should reveal the answer and first rows, not jump past the text.
    const answer =
      !pending && !playing && last?.table
        ? el.querySelector(".exchange:last-child .reply")
        : null;
    el.scrollTop = answer
      ? el.scrollTop +
        answer.getBoundingClientRect().top -
        el.getBoundingClientRect().top -
        12
      : el.scrollHeight;
  }, [turns, pending, visible, playing, focus, steps]);
  return (
    <div className="chatViewport">
      <div
        className="conversation"
        ref={log}
        role="log"
        aria-label="Hội thoại với LMS AI"
        onScroll={(e) => {
          const node = e.currentTarget;
          pinned.current =
            node.scrollHeight - node.scrollTop - node.clientHeight < 50;
          setAway(!pinned.current);
        }}
      >
        {!turns.length &&
          !pending &&
          (focus ? (
            welcome
          ) : (
            <div className="reply">
              <strong>LMS AI</strong>
              {mock
                ? "Chọn một câu hỏi mẫu để bắt đầu."
                : "Bạn muốn biết gì về lớp mình?"}
            </div>
          ))}
        {turns.map((turn) => {
          const typing = playing && turn === last;
          return (
            <div className="exchange complete" key={turn.id}>
              <div className="question">{turn.question}</div>
              <div className={turn.failed ? "reply failed" : "reply"}>
                <strong>LMS AI</strong>
                <Thoughts
                  title={turn.operation}
                  lines={stepLines(turn.log)}
                  total={turn.ms}
                />
                <div
                  className="answerText"
                  aria-live={typing ? "off" : "polite"}
                >
                  {typing ? (
                    <span aria-hidden="true">
                      {visible}
                      <span className="typeCursor" />
                    </span>
                  ) : (
                    turn.reply
                  )}
                </div>
                {!typing && turn.table && <ChatTable data={turn.table} />}
                {!typing && !turn.failed && (
                  <div className="answerActions">
                    <CopyAnswer value={turn.reply} />
                    {showRows && turn === last && (
                      <button onClick={showRows}>
                        <Table2 /> Mở trong bảng điều khiển
                      </button>
                    )}
                  </div>
                )}
              </div>
            </div>
          );
        })}
        {pending && (
          <div className="exchange" key="pending">
            <div className="question">{pending}</div>
            <div className="reply">
              <strong>LMS AI</strong>
              <Thoughts
                live
                lines={
                  steps.length
                    ? stepLines(steps).map(({ text }) => ({
                        text:
                          "Đang " +
                          text.charAt(0).toLowerCase() +
                          text.slice(1),
                      }))
                    : [{ text: "Đang gửi câu hỏi" }]
                }
              />
            </div>
          </div>
        )}
      </div>
      {away && (
        <button
          className="toBottom"
          title="Xuống cuối hội thoại"
          onClick={() =>
            log.current?.scrollTo({ top: log.current.scrollHeight })
          }
        >
          <ArrowDown />
        </button>
      )}
    </div>
  );
}
