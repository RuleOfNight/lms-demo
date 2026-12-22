import { useEffect, useRef, useState, useLayoutEffect, memo } from "react";
import { ChatTable, type TableData } from "./ChatTable";
import {
  Check,
  Copy,
  Clock3,
  Database,
  Sparkles,
  Table2,
  ArrowDown,
  Workflow,
} from "lucide-react";

export type Turn = {
  id: number;
  question: string;
  reply: string;
  failed?: boolean;
  ms?: number;
  activity?: string;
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

// Project a moving family of curved filaments onto a softly illuminated sphere.
export const Halo = memo(function Halo({ small = false }: { small?: boolean }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const el = canvas.current!;
    const ctx = el.getContext("2d");
    if (!ctx) return;
    const motion = matchMedia("(prefers-reduced-motion: reduce)");
    let frame = 0,
      previous = -50;
    const size = small ? 80 : 320;
    el.width = el.height = size * 2;
    ctx.scale(size / 100, size / 100);
    ctx.translate(100, 100);
    const gradient = ctx.createLinearGradient(-65, -26, 65, 26);
    ["#61fbff", "#3b8aff", "#8f72ff", "#ff89ef"].forEach((c, i) =>
      gradient.addColorStop(i / 3, c),
    );
    const glow = ctx.createRadialGradient(0, 0, 12, 0, 0, 100);
    glow.addColorStop(0, "#6577ff35");
    glow.addColorStop(0.6, "#5141ff42");
    glow.addColorStop(1, "#536eff00");
    function draw(now: number) {
      cancelAnimationFrame(frame);
      if (!motion.matches && !document.hidden)
        frame = requestAnimationFrame(draw);
      if (!motion.matches && now - previous < 33) return;
      previous = now;
      const t = motion.matches ? 0 : now * (small ? 0.002 : 0.00065);
      const c = ctx!;
      c.clearRect(-100, -100, 200, 200);
      c.fillStyle = glow;
      c.fillRect(-100, -100, 200, 200);
      c.strokeStyle = gradient;
      c.globalCompositeOperation = "lighter";
      const count = small ? 16 : 46;
      for (let i = 0; i < count; i++) {
        const f = i / count,
          m = f * 2 * Math.PI;
        c.globalAlpha = 0.23 + 0.22 * Math.cos(m + t) ** 2;
        c.lineWidth = small ? 1.75 : 0.62;
        c.beginPath();
        for (let j = 0; j <= 128; j++) {
          const a = (j * Math.PI) / 64;
          const radius =
            53 +
            9 * Math.sin(3 * a + t + m) +
            5 * Math.cos(2 * a - 1.2 * t + m) +
            4 * Math.sin(a * 4 + t * 1.4 - m);
          const x = radius * Math.cos(a),
            y = radius * Math.sin(a);
          c.lineTo(x, y + 7 * Math.sin(2 * a + m - t));
        }
        c.closePath();
        c.stroke();
      }
      c.globalAlpha = 1;
      c.globalCompositeOperation = "source-over";
    }
    const restart = () => {
      previous = -50;
      draw(performance.now());
    };
    restart();
    motion.addEventListener("change", restart);
    document.addEventListener("visibilitychange", restart);
    return () => {
      cancelAnimationFrame(frame);
      motion.removeEventListener("change", restart);
      document.removeEventListener("visibilitychange", restart);
    };
  }, [small]);
  return (
    <canvas
      className={small ? "halo small" : "halo"}
      ref={canvas}
      aria-hidden="true"
    />
  );
});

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
  if (!turn.activity || turn.ms == null) return null;
  const time =
    turn.ms >= 1000
      ? (turn.ms / 1000).toLocaleString("vi-VN", { maximumFractionDigits: 1 }) +
        " giây"
      : Math.max(1, Math.round(turn.ms)) + " ms";
  return (
    <div className="chatProgress">
      <div className="duration">
        <Clock3 /> Đã xử lý trong {time}
      </div>
      <div className="activity">{turn.activity}</div>
      <div className="operation">
        <Database /> {turn.operation}
      </div>
    </div>
  );
}

export function Conversation({
  turns,
  pending,
  stage,
  mock,
  focus,
  playing,
  finish,
  showRows,
}: {
  turns: Turn[];
  pending: string;
  stage: number;
  mock: boolean;
  focus: boolean;
  playing: boolean;
  finish: () => void;
  showRows?: () => void;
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
        24
      : el.scrollHeight;
  }, [turns, pending, visible, playing, focus, stage]);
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
            <div className="intro">
              <Halo />
              <h1>Mình có thể giúp gì?</h1>
              <p>
                {mock
                  ? "Chọn câu hỏi mẫu để bắt đầu trò chuyện."
                  : "Hỏi mình về điểm số, chuyên cần hay tình hình của lớp."}
              </p>
            </div>
          ) : (
            <div className="reply">
              <strong>
                <Sparkles /> LMS AI
              </strong>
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
                <strong>
                  <Sparkles /> LMS AI
                </strong>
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
            <div className="thinking" role="status">
              <Halo small />
              <div>
                <strong>Đang suy nghĩ</strong>
                <span className="dots" aria-hidden="true">
                  <b />
                  <b />
                  <b />
                </span>
              </div>
              <svg className="signal" viewBox="0 0 460 60" aria-hidden="true">
                <defs>
                  <linearGradient id="filament">
                    <stop stopColor="#8cd8ff" stopOpacity="0" />
                    <stop offset=".25" stopColor="#679bff" />
                    <stop offset=".55" stopColor="#bb93ff" />
                    <stop offset="1" stopColor="#eb94ff" stopOpacity="0" />
                  </linearGradient>
                </defs>
                {Array.from({ length: 14 }, (_, i) => (
                  <path
                    key={i}
                    fill="none"
                    stroke="url(#filament)"
                    opacity=".4"
                    style={{ animationDelay: -i * 0.09 + "s" }}
                    d={`M0 30 Q75 ${12 + i * 3} 135 30 T245 30 Q290 ${-10 + i * 5} 345 30 T460 30`}
                  />
                ))}
              </svg>
            </div>
            <div className="chatProgress liveProgress" role="status">
              <div className="activity">
                {stage >= 12
                  ? "Mình đã tra xong dữ liệu bạn được phép xem."
                  : stage >= 8
                    ? "Mình đang tra cứu dữ liệu trong phạm vi bạn được xem."
                    : "Mình đang xác định dữ liệu cần tra cứu cho câu hỏi này."}
              </div>
              <div className="operation" key={stage}>
                <Workflow />
                {phases[stage - 1] || "Đang gửi câu hỏi"}
              </div>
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
