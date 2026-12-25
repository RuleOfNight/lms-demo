// Compact chat for other sites (inside widget.js) and mobile apps (WebView).
import { useCallback, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  ArrowUp,
  ChevronRight,
  History,
  Maximize2,
  MessageSquarePlus,
  Minimize2,
  Square,
  Trash2,
  X,
} from "lucide-react";
import { Conversation, FillHint, readChat, withStep } from "./Chat";
import { ContextMeter, ContextNotice, history, isFull } from "./ContextMeter";
import {
  summarize,
  type Catalog,
  type Details,
  type DisplayQuery,
  type Row,
} from "./results";
import type { Step } from "./Thoughts";
import type { TableData } from "./ChatTable";
import {
  deleteThread,
  lastOpen,
  loadThreads,
  newThreadId,
  rememberOpen,
  saveThread,
  type Thread,
} from "./threads";
import "@fontsource/be-vietnam-pro/400.css";
import "@fontsource/be-vietnam-pro/500.css";
import "@fontsource/be-vietnam-pro/600.css";
import "./embed.css";
import "./contextMeter.css";

type User = { id: string; role: string; school: string; classes: string[] };
type Overview = {
  room: string;
  items: { count: number; label: string; question: string }[];
};
type Result = {
  rows?: Row[];
  display?: DisplayQuery;
  details?: Details;
  suggestion?: string | null;
  context?: string;
  answer?: string;
  operation?: string;
  trace?: Step[];
  table?: TableData | null;
  error?: string;
  detail?: string;
  ms: number;
};
type ChatThread = Thread<never>;

// Demo only: the LMS states who the user is. A real integration must replace
// this with a signed token that the server verifies.
const params = new URLSearchParams(location.search);
const userId = params.get("user") ?? "";
const owner = "embed:" + userId;
const framed = params.has("widget") && window.parent !== window;
// These messages carry no user data, so any host page may receive them.
const tell = (type: string) =>
  framed && window.parent.postMessage({ type: "lms-chat:" + type }, "*");

const getJson = <T,>(path: string): Promise<T> =>
  fetch(path + "?user=" + encodeURIComponent(userId)).then((r) => {
    if (!r.ok) throw new Error();
    return r.json();
  });

function Embed() {
  const [user, setUser] = useState<User>();
  const [failure, setFailure] = useState("");
  const [provider, setProvider] = useState("mock");
  const [catalog, setCatalog] = useState<Catalog>({});
  const [samples, setSamples] = useState<string[]>([]);
  // Answered from fixed queries, so they never need a paid model call.
  const [free, setFree] = useState<string[]>([]);
  const [overview, setOverview] = useState<Overview>();
  const [threads, setThreads] = useState<ChatThread[]>([]);
  const [activeId, setActiveId] = useState<string>();
  const [showHistory, setShowHistory] = useState(false);
  const [large, setLarge] = useState(false);
  const [prompt, setPrompt] = useState("");
  const [pending, setPending] = useState("");
  const [steps, setSteps] = useState<Step[]>([]);
  const [playing, play] = useState(false);
  const [notice, setNotice] = useState("");
  const finish = useCallback(() => play(false), []);
  const controller = useRef<AbortController | null>(null);
  const input = useRef<HTMLTextAreaElement>(null);

  const active = threads.find((t) => t.id === activeId);
  const turns = active?.turns ?? [];

  useEffect(() => {
    Promise.all([
      getJson<User[]>("/api/demo/users"),
      getJson<{ provider: string }>("/api/health"),
      getJson<Catalog>("/api/catalog"),
      getJson<[string, { insight?: string }][]>("/api/examples"),
      loadThreads(owner).catch(() => []),
    ])
      .then(([users, health, fields, examples, saved]) => {
        // Admin answers include SQL and debug data, which never belong here.
        const found = users.find((x) => x.id === userId && x.id !== "admin");
        if (!found) throw new Error();
        setProvider(health.provider);
        setCatalog(fields);
        setSamples(examples.map(([question]) => question));
        setFree(examples.filter(([, q]) => !q.insight).map(([q]) => q));
        const list = (saved as ChatThread[]).sort(
          (a, b) => b.updated - a.updated,
        );
        setThreads(list);
        setActiveId(list.find((t) => t.id === lastOpen(owner))?.id);
        setUser(found);
      })
      .catch(() =>
        setFailure("Chưa mở được trợ lý. Bạn thử tải lại trang nhé."),
      );
    // The start screen still works without these counts.
    getJson<Overview>("/api/overview")
      .then(setOverview)
      .catch(() => {});
  }, []);

  // Samples that the counts do not cover. The start screen lists the first 3.
  const others = samples.filter(
    (q) => !overview?.items.some((item) => item.question === q),
  );
  const suggestion =
    pending || playing
      ? undefined
      : (turns.at(-1)?.suggestion ??
        others
          .slice(3)
          .find((q) => !turns.some((turn) => turn.question === q)));
  function fill() {
    setPrompt(suggestion!);
    input.current?.focus();
  }

  function openThread(id?: string) {
    finish();
    setActiveId(id);
    rememberOpen(owner, id ?? "");
    setShowHistory(false);
    setNotice("");
  }

  async function removeThread(id: string) {
    try {
      await deleteThread(id);
    } catch {
      setNotice("Không xóa được cuộc trò chuyện.");
      return;
    }
    setThreads((list) => list.filter((t) => t.id !== id));
    if (id === activeId) setActiveId(undefined);
    fetch(
      `/api/conversations/${id}/context?user=${encodeURIComponent(userId)}`,
      { method: "DELETE" },
    )
      .then((r) => {
        if (!r.ok) throw new Error();
      })
      .catch(() => setNotice("Không thể xóa ngữ cảnh trên máy chủ."));
  }

  async function ask(text: string) {
    const question = text.trim();
    if (!question || !user) return;
    if (pending || isFull(turns)) {
      setPrompt((draft) => draft || question);
      return;
    }
    finish();
    setNotice("");
    setShowHistory(false);
    setPending(question);
    setPrompt("");
    setSteps([]);
    const abort = new AbortController();
    controller.current = abort;
    const id = active?.id ?? newThreadId();

    function respond(reply: string, failed: boolean, data?: Result) {
      const label =
        data?.rows?.length === 1 && data.rows[0].student_name
          ? String(data.rows[0].student_name)
          : "Kết quả vừa hỏi";
      const thread: ChatThread = {
        id,
        owner,
        provider,
        title: active?.title || question.replace(/\s+/g, " ").slice(0, 120),
        updated: Date.now(),
        context: data?.context
          ? { token: data.context, label }
          : failed
            ? active?.context
            : undefined,
        turns: [
          ...turns,
          {
            id: (turns.at(-1)?.id ?? 0) + 1,
            question,
            reply,
            failed,
            ms: data?.ms,
            trace: data?.trace,
            suggestion: data?.suggestion ?? undefined,
            ...(data && summarize(data, data.display, user!.classes, catalog)),
          },
        ],
      };
      setThreads((list) => [thread, ...list.filter((t) => t.id !== id)]);
      setActiveId(id);
      rememberOpen(owner, id);
      play(!failed && !matchMedia("(prefers-reduced-motion: reduce)").matches);
      saveThread(thread).catch(() =>
        setNotice("Trình duyệt này không lưu được lịch sử."),
      );
    }

    try {
      const response = await fetch(
        `/api/query/natural?stream=true&user=${encodeURIComponent(userId)}`,
        {
          method: "POST",
          signal: abort.signal,
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            prompt: question,
            provider: free.includes(question) ? "mock" : provider,
            mode: "optimized",
            thread: id,
            context: active?.context?.token,
            history: history(turns),
          }),
        },
      );
      const { ok, data } = await readChat<Result>(response, (at, step) =>
        setSteps((list) => withStep(list, at, step)),
      );
      abort.signal.throwIfAborted();
      respond(
        ok
          ? data.answer || "Đã có kết quả trong bảng bên dưới."
          : data.error || data.detail || "Yêu cầu không hợp lệ.",
        !ok,
        data,
      );
    } catch {
      setPrompt((draft) => draft || question);
      if (!abort.signal.aborted)
        respond(
          "Mình chưa kết nối được với máy chủ. Bạn thử gửi lại nhé.",
          true,
        );
    } finally {
      controller.current = null;
      setPending("");
    }
  }

  // The host page can open the chat with a question through LmsChat.ask().
  const latestAsk = useRef(ask);
  latestAsk.current = ask;
  const ready = !!user;
  useEffect(() => {
    if (!framed || !ready) return;
    const receive = (event: MessageEvent) => {
      if (event.source !== window.parent) return;
      const { type, question } = event.data ?? {};
      if (type === "lms-chat:ask" && typeof question === "string")
        latestAsk.current(question.slice(0, 1500));
      if (type === "lms-chat:focus") input.current?.focus();
    };
    window.addEventListener("message", receive);
    tell("ready");
    return () => window.removeEventListener("message", receive);
  }, [ready]);
  useEffect(() => {
    const close = (event: KeyboardEvent) => {
      if (event.key === "Escape") tell("close");
    };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, []);

  const room = user?.classes.length === 1 ? user.classes[0] : undefined;
  const welcome = (
    <div className="start">
      <h1>
        {room ? `Bạn muốn biết gì về lớp ${room}?` : "Bạn muốn tra cứu gì?"}
      </h1>
      <p>Hỏi về điểm, chuyên cần, hoặc nhờ nhận định tình hình lớp.</p>
      <ul>
        {overview?.items.map((item) => (
          <li key={item.question}>
            <button
              disabled={!item.count}
              title={item.question}
              onClick={() => ask(item.question)}
            >
              <b>{item.count}</b>
              <span>{item.label}</span>
              <ChevronRight />
            </button>
          </li>
        ))}
        {others.slice(0, 3).map((question) => (
          <li key={question}>
            <button onClick={() => ask(question)}>
              <span>{question}</span>
              <ChevronRight />
            </button>
          </li>
        ))}
      </ul>
    </div>
  );

  return (
    <div className="embed">
      <header>
        <div className="who">
          <strong>LMS AI</strong>
          <span>{user?.role}</span>
        </div>
        <button
          aria-label="Lịch sử trò chuyện"
          title="Lịch sử trò chuyện"
          aria-pressed={showHistory}
          disabled={!ready || !!pending}
          onClick={() => setShowHistory(!showHistory)}
        >
          <History />
        </button>
        <button
          aria-label="Cuộc trò chuyện mới"
          title="Cuộc trò chuyện mới"
          disabled={!ready || !!pending}
          onClick={() => {
            openThread();
            input.current?.focus();
          }}
        >
          <MessageSquarePlus />
        </button>
        {framed && (
          <>
            <button
              className="resize"
              aria-label={large ? "Thu nhỏ" : "Mở rộng"}
              title={large ? "Thu nhỏ" : "Mở rộng"}
              onClick={() => {
                tell(large ? "shrink" : "expand");
                setLarge(!large);
              }}
            >
              {large ? <Minimize2 /> : <Maximize2 />}
            </button>
            <button
              aria-label="Đóng trợ lý"
              title="Đóng"
              onClick={() => tell("close")}
            >
              <X />
            </button>
          </>
        )}
      </header>
      {failure ? (
        <p className="failure" role="alert">
          {failure}
        </p>
      ) : showHistory ? (
        <div className="history">
          <h2>Lịch sử trò chuyện</h2>
          {!threads.length && <p>Chưa có cuộc trò chuyện nào.</p>}
          <ul>
            {threads.map((thread) => (
              <li key={thread.id}>
                <button
                  aria-current={thread.id === activeId}
                  onClick={() => openThread(thread.id)}
                >
                  <span>{thread.title}</span>
                  <small>
                    {new Date(thread.updated).toLocaleString("vi-VN", {
                      day: "2-digit",
                      month: "2-digit",
                      hour: "2-digit",
                      minute: "2-digit",
                    })}
                  </small>
                </button>
                <button
                  aria-label={"Xóa " + thread.title}
                  title="Xóa"
                  onClick={() => removeThread(thread.id)}
                >
                  <Trash2 />
                </button>
              </li>
            ))}
          </ul>
        </div>
      ) : (
        <Conversation
          key={activeId ?? "new"}
          turns={turns}
          pending={pending}
          steps={steps}
          mock={provider === "mock"}
          focus
          playing={playing}
          finish={finish}
          welcome={ready ? welcome : null}
        />
      )}
      {notice && (
        <p className="notice" role="alert">
          {notice}
        </p>
      )}
      {!failure && !showHistory && !pending && (
        <ContextNotice
          turns={turns}
          fresh={() => {
            openThread();
            input.current?.focus();
          }}
        />
      )}
      {!failure && !showHistory && (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            ask(prompt);
          }}
        >
          <textarea
            ref={input}
            rows={1}
            maxLength={1500}
            value={prompt}
            aria-label="Câu hỏi"
            placeholder={
              suggestion ?? (turns.length ? "Hỏi tiếp" : "Nhập câu hỏi")
            }
            aria-description={suggestion && "Nhấn Tab để điền câu gợi ý"}
            onChange={(event) => setPrompt(event.target.value)}
            onKeyDown={(event) => {
              if (
                event.key === "Tab" &&
                !event.shiftKey &&
                !prompt &&
                suggestion
              ) {
                event.preventDefault();
                fill();
              }
              if (
                event.key === "Enter" &&
                !event.shiftKey &&
                !event.nativeEvent.isComposing
              ) {
                event.preventDefault();
                ask(prompt);
              }
            }}
          />
          {suggestion && !prompt && <FillHint fill={fill} />}
          <ContextMeter turns={turns} />
          {pending ? (
            <button
              type="button"
              className="send"
              aria-label="Dừng chờ"
              title="Dừng chờ"
              onClick={() => controller.current?.abort()}
            >
              <Square />
            </button>
          ) : (
            <button
              className="send"
              aria-label="Gửi"
              title="Gửi"
              disabled={!ready || !prompt.trim() || isFull(turns)}
            >
              <ArrowUp />
            </button>
          )}
        </form>
      )}
    </div>
  );
}

createRoot(document.getElementById("root")!).render(<Embed />);
