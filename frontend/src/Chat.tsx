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
  activity?: string;
  log?: LogEntry[];
  operation?: string;
  table?: TableData;
};
export const phases = [
  "Đang đọc câu hỏi",
  "Đang kiểm tra phạm vi",
  "Đang chọn nguồn dữ liệu",
  "Đang phân tích câu hỏi",
  "Đang kiểm tra truy vấn",
  "Đang đối chiếu điều kiện",
  "Đang kiểm tra quyền",
  "Đang lập kế hoạch",
  "Đang tạo truy vấn",
  "Đang chuẩn bị tham số",
  "Đang tra cứu dữ liệu",
  "Đang soạn câu trả lời",
];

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

function Progress({ turn }: { turn: Turn }) {
  // A fast answer delivers every step at once, so its times say nothing.
  const steps = turn.log ?? [];
  const spread = steps.length
    ? steps[steps.length - 1].ms - steps[0].ms > 100
    : false;
  const lines: { text: string; ms?: number }[] = steps.map(({ stage, ms }) => {
    // "Đang đọc câu hỏi" becomes "Đọc câu hỏi" once the step is over.
    const text = (phases[stage - 1] ?? "").replace("Đang ", "");
    return {
      text: text.charAt(0).toUpperCase() + text.slice(1),
      ms: spread ? ms : undefined,
    };
  });
  if (turn.activity) lines.push({ text: turn.activity });
  if (turn.operation) lines.push({ text: turn.operation });
  return <Thoughts lines={lines} total={turn.ms} />;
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
                <Progress turn={turn} />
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
                    ? steps.map(({ stage, ms }) => ({
                        text: phases[stage - 1],
                        ms: ms > 100 ? ms : undefined,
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
