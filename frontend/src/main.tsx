import Studio from "./Studio";
import { useCallback, useState, useEffect, useRef } from "react";
import { createRoot } from "react-dom/client";
import {
  Layers,
  PanelLeft,
  Database,
  Play,
  ArrowUp,
  Square,
  FastForward,
  LayoutDashboard,
  ChevronDown,
  BookOpenText,
  Settings,
  X,
  MessageSquarePlus,
  Braces,
  MessageSquareText,
  ShieldCheck,
  School,
  BookOpen,
  Workflow,
  Copy,
  Check,
  ChevronRight,
  CircleCheck,
  CircleX,
  Clock3,
  Table2,
  RotateCcw,
  ArrowDownUp,
  UserRound,
  Lightbulb,
} from "lucide-react";
import hljs from "highlight.js/lib/core";
import sql from "highlight.js/lib/languages/sql";
import json from "highlight.js/lib/languages/json";
import "highlight.js/styles/github.css";
import "./style.css";
import { Conversation, FillHint, readChat, withStep } from "./Chat";
import { ContextMeter, ContextNotice, history, isFull } from "./ContextMeter";
import {
  format,
  labels,
  summarize,
  type Catalog,
  type Details,
  type DisplayQuery,
  type Row,
} from "./results";
import "./cinema.css";
import { Sidebar } from "./Sidebar";
import {
  Halo,
  Scene,
  ScenePicker,
  savedScene,
  scenes,
  type SceneId,
} from "./Scene";
import { Blast } from "./Blast";
import type { Step } from "./Thoughts";
import type { TableData } from "./ChatTable";
import "@fontsource/be-vietnam-pro/400.css";
import "@fontsource/be-vietnam-pro/500.css";
import "@fontsource/be-vietnam-pro/600.css";
import "@fontsource/be-vietnam-pro/700.css";
import "@fontsource-variable/big-shoulders";
import "@fontsource-variable/newsreader";
import "./theme.css";
import "./paper.css";
import "./blast.css";
import "./contextMeter.css";
import {
  loadThreads,
  saveThread,
  deleteThread,
  newThreadId,
  rememberOpen,
  lastOpen,
  type Thread,
} from "./threads";
hljs.registerLanguage("sql", sql);
hljs.registerLanguage("json", json);
const stages = [
  "Đầu vào",
  "Công cụ được phép",
  "Lọc công cụ theo câu hỏi",
  "Công cụ và JSON đề xuất",
  "JSON hợp lệ",
  "Kiểm tra ngữ nghĩa",
  "Phân quyền",
  "Kế hoạch truy vấn",
  "SQL tham số hóa",
  "Tham số liên kết",
  "Kết quả cơ sở dữ liệu",
  "Phản hồi cuối",
];
type User = {
  id: string;
  role: string;
  school: string;
  classes: string[];
  permissions: string[];
};
type Sample = [string, Record<string, unknown>];
type Overview = {
  room: string;
  items: { count: number; label: string; question: string }[];
};
type Route = {
  contextual?: boolean;
  source?: string;
  attempts?: number;
  authorized: string[];
  retrieved: string[];
  selected: string | null;
  executed: string | null;
  method?: string;
  coverage?: { sources: string[] };
};
const toolLabels: Record<string, string> = {
  query_student_performance: "Học tập",
  query_student_behavior: "Văn minh",
  query_student_attendance: "Chuyên cần",
  query_teacher_feedback: "Nhận xét",
};
function Routing({ route, mock }: { route: Route; mock: boolean }) {
  const steps: [string, string[]][] = [
    ["Được phép", route.authorized],
    ["Router chọn", route.retrieved],
    [
      route.contextual ? "Theo ngữ cảnh" : mock ? "Mô phỏng chọn" : "LLM chọn",
      route.selected ? [route.selected] : [],
    ],
    ["Đã thực thi", route.executed ? [route.executed] : []],
  ];
  return (
    <section className="routing">
      <h3>
        <Workflow />
        Định tuyến công cụ
      </h3>
      <small>
        {route.coverage
          ? "V5 · " +
            route.coverage.sources
              .map((d) => toolLabels["query_" + d] || d)
              .join(" + ")
          : route.method || "Dừng trước khi chọn công cụ"}
        {route.source === "cache"
          ? " · Dùng lại mẫu, kiểm tra quyền và đọc lại dữ liệu"
          : route.source === "rule"
            ? " · Quy tắc cục bộ, không gọi mô hình"
            : ""}
      </small>
      {route.attempts === 2 && (
        <small>
          Đã gọi lại 1 lần để kiểm tra JSON. Thống kê gồm cả hai lượt.
        </small>
      )}
      {steps.map(([label, tools]) => (
        <div key={label}>
          <strong>{label}</strong>
          <em>{tools.length}</em>
          {tools.map((t) => (
            <span key={t} title={t}>
              {toolLabels[t] || t}
            </span>
          ))}
          {!tools.length && <small>—</small>}
        </div>
      ))}
    </section>
  );
}
type Result = {
  context?: string;
  contextual?: boolean;
  details?: Details;
  suggestion?: string | null;
  display?: DisplayQuery;
  answer?: string;
  operation?: string;
  trace?: Step[];
  table?: TableData | null;
  routing?: Route;
  error?: string;
  detail?: string;
  rows?: Row[];
  ms: number;
  usage?: Record<string, number>;
  cost?: {
    usd: number;
    vnd: number;
    input_usd: number;
    output_usd: number;
    rate?: number;
  } | null;
  stages?: { ms: number; status: string; output: any; error?: string }[];
};
// Follow-ups and class analyses are not single queries that can be edited.
const isManual = (r?: Result) => !r?.routing?.contextual && !r?.operation;
const pretty = (v: unknown) => JSON.stringify(v, null, 2);
function Code({ data, sql = false }: { data: unknown; sql?: boolean }) {
  const [copied, set] = useState(false);
  const value = sql ? String(data) : (pretty(data) ?? "");
  return (
    <div className="code">
      <button
        title="Sao chép"
        onClick={async () => {
          await navigator.clipboard.writeText(value);
          set(true);
          setTimeout(() => set(false), 1400);
        }}
      >
        {copied ? <Check /> : <Copy />}
        {copied ? "Đã chép" : "Sao chép"}
      </button>
      <pre
        dangerouslySetInnerHTML={{
          __html: hljs.highlight(value, { language: sql ? "sql" : "json" })
            .value,
        }}
      />
    </div>
  );
}
// Real numbers about the class. Each one opens the list behind it.
function Counts({
  overview,
  busy,
  ask,
}: {
  overview?: Overview;
  busy: boolean;
  ask: (question: string) => void;
}) {
  if (!overview?.items.length) return null;
  return (
    <ul className="overview">
      {overview.items.map((item) => (
        <li key={item.question}>
          <button
            disabled={busy || !item.count}
            title={item.question}
            onClick={() => ask(item.question)}
          >
            <strong>{item.count}</strong>
            <span>{item.label}</span>
            <ChevronRight />
          </button>
        </li>
      ))}
    </ul>
  );
}
function Welcome({
  scene,
  school,
  overview,
  busy,
  ask,
}: {
  scene: SceneId;
  school?: string;
  overview?: Overview;
  busy: boolean;
  ask: (question: string) => void;
}) {
  if (scene === "paper")
    return (
      <div className="intro">
        <h1>
          Bạn muốn biết gì về {overview ? `lớp ${overview.room}` : "lớp mình"}?
        </h1>
      </div>
    );
  return (
    <div className="intro">
      {(scene === "aurora" || scene === "dawn") && <Halo />}
      <h1>{overview ? `Lớp ${overview.room}` : "Lớp học"}</h1>
      <p>{school ? school + ", học kỳ này. " : ""}Dữ liệu mô phỏng.</p>
      <Counts overview={overview} busy={busy} ask={ask} />
    </div>
  );
}
type ChatThread = Thread<Result>;
const narrow = matchMedia("(max-width: 900px)");
function App() {
  const [scene, setScene] = useState(savedScene);
  const light = scenes.find((s) => s.id === scene)!.light;
  const scenePicker = (
    <ScenePicker
      value={scene}
      change={(next) => {
        setScene(next);
        try {
          localStorage.setItem("lms.scene", next);
        } catch {
          // The scene still changes when storage is disabled.
        }
      }}
    />
  );
  const settingsDialog = useRef<HTMLDialogElement>(null);
  const settingsButton = (
    <button
      className="themeToggle"
      type="button"
      aria-label="Cài đặt"
      title="Cài đặt"
      onClick={() => settingsDialog.current?.showModal()}
    >
      <Settings />
    </button>
  );
  const [overview, setOverview] = useState<Overview>();
  const [studio, open] = useState(false);
  const [trial, test] = useState(
    new URLSearchParams(location.search).get("demo") || "",
  );
  const [catalog, setCatalog] = useState<Catalog>({});
  const [threads, setThreads] = useState<ChatThread[]>([]);
  const [activeId, setActiveId] = useState<string>();
  const [storageError, setStorageError] = useState("");
  const [loading, setLoading] = useState(true);
  const [mobile, setMobile] = useState(narrow.matches);
  const [rail, setRail] = useState(!narrow.matches);
  const closeRail = useCallback(() => setRail(false), []);
  useEffect(() => {
    const change = () => {
      setMobile(narrow.matches);
      setRail(!narrow.matches);
    };
    narrow.addEventListener("change", change);
    return () => narrow.removeEventListener("change", change);
  }, []);
  const [lab, setLab] = useState(false);
  const [playing, play] = useState(false);
  const [steps, setSteps] = useState<Step[]>([]);
  const finish = useCallback(() => play(false), []);
  const controller = useRef<AbortController | null>(null);
  const examplesDialog = useRef<HTMLDialogElement>(null);
  const [pending, setPending] = useState("");
  const input = useRef<HTMLTextAreaElement>(null);
  const results = useRef<HTMLElement>(null);

  const [users, setUsers] = useState<User[]>([]),
    [id, choose] = useState("home1"),
    [provider, setProvider] = useState("mock"),
    [samples, setSamples] = useState<Sample[]>([]),
    [manual, mode] = useState(false),
    [prompt, setPrompt] = useState(""),
    [source, edit] = useState(""),
    [res, set] = useState<Result>(),
    [busy, wait] = useState(false),
    [error, warn] = useState(""),
    [tab, view] = useState(0);
  const u = users.find((x) => x.id === id);
  const admin = u?.id === "admin";
  const focus = !admin || (!lab && !manual && !studio);
  const owner = JSON.stringify([id, u?.school, u?.classes, u?.permissions]);
  const mine = threads.filter((t) => t.owner === owner);
  const active = mine.find((t) => t.id === activeId);
  const turns = active?.turns ?? [];
  const context = active?.context;
  const lastQuestion = turns.at(-1)?.question;
  const welcome = !pending && turns.length === 0;
  const clear = () => {
    set(undefined);
    warn("");
    view(0);
  };
  function saveRecord(thread: ChatThread) {
    setThreads((list) =>
      [thread, ...list.filter((t) => t.id !== thread.id)].sort(
        (a, b) => b.updated - a.updated,
      ),
    );
    saveThread(thread).catch(() =>
      setStorageError("Không lưu được. Hãy kiểm tra dung lượng trình duyệt."),
    );
  }
  function selectThread(thread?: ChatThread) {
    finish();
    clear();
    setActiveId(thread?.id);
    rememberOpen(owner, thread?.id || "");
    if (mobile) closeRail();
    setPrompt("");
    if (thread) {
      set(thread.result);
      warn(thread.result?.error || "");
    }
    const q = thread?.result?.stages?.[4]?.output;
    edit(q && isManual(thread?.result) ? pretty(q) : "");
    input.current?.focus({ preventScroll: true });
  }
  function resetChat() {
    selectThread();
  }
  function changeRole(user: string) {
    resetChat();
    setLoading(true);
    setLab(false);
    mode(false);
    open(false);
    choose(user);
  }
  function forget(thread: ChatThread) {
    fetch("/api/conversations/" + thread.id + "/context?user=" + id, {
      method: "DELETE",
    })
      .then((r) => {
        if (!r.ok) throw new Error();
      })
      .catch(() => setStorageError("Không thể xóa ngữ cảnh trên máy chủ."));
  }
  async function removeThread(thread: ChatThread) {
    try {
      await deleteThread(thread.id);
      forget(thread);
      setThreads((list) => list.filter((t) => t.id !== thread.id));
      if (activeId === thread.id) resetChat();
    } catch {
      setStorageError("Không xóa được cuộc trò chuyện.");
    }
  }
  useEffect(() => {
    if (!u || studio) return;
    let live = true;
    setLoading(true);
    setStorageError("");
    loadThreads(owner)
      .then((list: ChatThread[]) => {
        if (!live) return;
        setThreads(list.sort((a, b) => b.updated - a.updated));
        const previous = list.find((t) => t.id === lastOpen(owner));
        if (previous && !trial) selectThread(previous);
      })
      .catch(() => {
        if (live)
          setStorageError("Không đọc được lịch sử trên trình duyệt này.");
      })
      .finally(() => {
        if (live) setLoading(false);
      });
    return () => {
      live = false;
    };
  }, [owner, studio]);
  function pick([s, q]: Sample) {
    finish();
    clear();
    setPrompt(s);
    edit(q.insight ? "" : pretty(q));
  }
  useEffect(() => {
    Promise.all(
      ["/api/demo/users", "/api/health"].map((url) =>
        fetch(url).then((r) => r.json()),
      ),
    )
      .then(([list, h]) => {
        setUsers(list);
        setProvider(h.provider);
      })
      .catch(() => warn("Không kết nối được máy chủ."));
  }, []);
  useEffect(() => {
    if (!users.length || studio) return;
    let live = true;
    setSamples([]);
    setOverview(undefined);
    // The start screen still works without these counts.
    fetch("/api/overview?user=" + id)
      .then((r) => (r.ok ? r.json() : undefined))
      .then((data) => {
        if (live) setOverview(data);
      })
      .catch(() => {});
    fetch("/api/catalog?user=" + id)
      .then((r) => r.json())
      .then((c) => {
        if (live) setCatalog(c);
      });
    fetch("/api/examples?user=" + id)
      .then((x) => x.json())
      .then((list: Sample[]) => {
        if (!live) return;
        setSamples(list);
        const lookups = list.filter((x) => !x[1].insight);
        const sample =
          lookups.find((x) => x[1].dataset === trial) ||
          lookups[1] ||
          lookups[0];
        if (trial || manual) pick(sample);
        else if (admin) edit((current) => current || pretty(sample[1]));
        if (trial) test("");
        if (provider === "mock" && trial) run("natural", sample[0]);
      })
      .catch(() => {
        if (live) warn("Không tải được câu mẫu.");
      });
    return () => {
      live = false;
    };
  }, [id, users, studio]);
  async function run(action: string, s = prompt, model = provider) {
    const chat = action === "natural";
    if (busy || (chat && (!s.trim() || isFull(turns)))) return;
    clear();
    finish();
    wait(true);
    const started = performance.now();
    const abort = new AbortController();
    controller.current = abort;
    setSteps([]);
    const threadId = active?.id ?? newThreadId();
    let nextContext = context;
    if (chat) {
      setPending(s);
      setPrompt("");
    }
    function respond(reply: string, failed = false, data?: Result) {
      const turnId = (turns.at(-1)?.id ?? 0) + 1;
      const query = data?.display ?? data?.stages?.[4]?.output;
      const summary = data && summarize(data, query, u?.classes ?? [], catalog);
      play(!failed && !matchMedia("(prefers-reduced-motion: reduce)").matches);
      const record: ChatThread = {
        id: threadId,
        owner,
        provider,
        title: active?.title || s.trim().replace(/\s+/g, " ").slice(0, 120),
        updated: Date.now(),
        result: admin ? data : undefined,
        context: nextContext,
        turns: [
          ...turns,
          {
            id: turnId,
            question: s,
            reply,
            failed,
            ms: data?.ms,
            trace: data?.trace,
            suggestion: data?.suggestion ?? undefined,
            ...summary,
          },
        ],
      };
      setActiveId(threadId);
      rememberOpen(owner, threadId);
      saveRecord(record);
    }
    try {
      const r = await fetch(
        "/api/query/" + action + "?user=" + id + (chat ? "&stream=true" : ""),
        {
          signal: abort.signal,
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body:
            action === "natural"
              ? JSON.stringify({
                  prompt: s,
                  provider: model,
                  mode: "optimized",
                  thread: threadId,
                  context: context?.token,
                  history: history(turns),
                })
              : source,
        },
      );
      const { ok: success, data } = await readChat<Result>(r, (at, step) =>
        setSteps((list) => withStep(list, at, step)),
      );
      if (
        chat &&
        success &&
        !matchMedia("(prefers-reduced-motion: reduce)").matches
      ) {
        const pause = 740 - (performance.now() - started);
        if (pause > 0)
          await new Promise<void>((resolve) => {
            const timer = setTimeout(resolve, pause);
            abort.signal.addEventListener(
              "abort",
              () => {
                clearTimeout(timer);
                resolve();
              },
              { once: true },
            );
          });
      }
      abort.signal.throwIfAborted();
      if (chat && (success || data.context)) {
        const students = data.rows?.[0]?.student_name ? data.rows : undefined;
        const label = students
          ? students.length === 1
            ? String(students[0].student_name)
            : `Danh sách ${students.length} học sinh`
          : data.table && data.context
            ? data.table.columns[0].name === "Họ và tên"
              ? `Danh sách ${data.table.rows.length} học sinh`
              : "Phân tích vừa xem"
            : success && data.rows
              ? "Kết quả vừa hỏi"
              : context?.label || "";
        nextContext = data.context ? { token: data.context, label } : undefined;
      }
      set(data);
      if (!success) {
        const message = data.error || data.detail || "Yêu cầu không hợp lệ.";
        warn(message);
        if (chat) respond(message, true, data);
      } else if (action === "compile") view(2);
      else if (action === "validate") view(1);
      else if (chat) {
        if (admin) edit(isManual(data) ? pretty(data.stages?.[4].output) : "");
        respond(
          data.answer ||
            "Mình chưa nhận được câu trả lời. Bạn có thể xem dữ liệu trong bảng bên dưới.",
          false,
          data,
        );
      }
    } catch {
      if (abort.signal.aborted) {
        setPrompt(s);
        return;
      }
      warn("Không kết nối được máy chủ.");
      if (chat)
        respond(
          "Mình chưa kết nối được với máy chủ. Bạn thử gửi lại nhé.",
          true,
        );
      if (chat) setPrompt(s);
    } finally {
      controller.current = null;
      wait(false);
      if (chat) {
        setPending("");
        requestAnimationFrame(() =>
          input.current?.focus({ preventScroll: true }),
        );
      }
    }
  }
  const trace = res?.stages,
    rows = res?.rows,
    q = trace?.[4].output,
    ok = res && !error;
  const columns = Object.keys(rows?.[0] || {});
  const suggestion =
    manual || busy || loading || playing
      ? undefined
      : (turns.at(-1)?.suggestion ??
        [...samples.slice(0, 3), ...samples.slice(21), ...samples].find(
          ([q]) => !turns.some((turn) => turn.question === q),
        )?.[0]);
  function fill() {
    setPrompt(suggestion!);
    input.current?.focus();
  }
  // These are sample questions, so no paid model call is needed.
  const askSample = (question: string) => run("natural", question, "mock");
  function switchView(showLab: boolean) {
    finish();
    setLab(showLab);
    mode(false);
    if (manual) clear();
    window.scrollTo(0, 0);
  }
  function reloadQuestion(sample: Sample) {
    pick(sample);
    examplesDialog.current?.close();
    input.current?.focus();
  }
  const roleSelect = (
    <select
      aria-label="Người dùng thử nghiệm"
      disabled={busy}
      value={id}
      onChange={(e) => changeRole(e.target.value)}
    >
      {users.map((x) => (
        <option key={x.id} value={x.id}>
          {x.role}
        </option>
      ))}
    </select>
  );
  return (
    <div
      data-theme={light ? "light" : "dark"}
      data-scene={scene}
      className={focus ? "cinema" + (rail ? " withRail" : "") : "dashboard"}
    >
      {focus && scene === "blast" && (
        <Blast calm={!welcome} thinking={!!pending} />
      )}
      {focus && scene !== "blast" && scene !== "paper" && (
        <Scene scene={scene} calm={!welcome} />
      )}
      {focus && rail && (
        <Sidebar
          key={owner}
          role={u?.role}
          school={u?.school}
          roleSelect={roleSelect}
          scenePicker={scenePicker}
          settingsButton={settingsButton}
          threads={mine}
          active={activeId}
          busy={busy || loading}
          close={closeRail}
          select={selectThread}
          rename={(thread, title) => saveRecord({ ...thread, title })}
          remove={removeThread}
          warning={storageError}
        />
      )}
      <div className={focus ? "chatPane" : ""} inert={focus && rail && mobile}>
        {focus ? (
          <header className="cinemaHeader">
            {!rail && (
              <button
                className="showRail"
                title="Mở lịch sử chat"
                aria-label="Mở lịch sử chat"
                onClick={() => setRail(true)}
              >
                <PanelLeft />
              </button>
            )}
            {rail ? (
              <div className="threadHeading">{active?.title}</div>
            ) : (
              <div className="wordmark">LMS AI</div>
            )}
            {!rail && (
              <label className="rolePick">
                {u?.role}
                <ChevronDown />
                {roleSelect}
              </label>
            )}
            <span className="spacer" />
            {!rail && settingsButton}
            {admin && (
              <button
                className="openLab"
                title="Bảng điều khiển"
                aria-label="Bảng điều khiển"
                onClick={() => switchView(true)}
              >
                <LayoutDashboard />
                <span>Bảng điều khiển</span>
              </button>
            )}
            {!rail && (
              <button
                className="newChat"
                disabled={busy}
                title="Cuộc trò chuyện mới"
                aria-label="Cuộc trò chuyện mới"
                onClick={() => {
                  resetChat();
                  input.current?.focus();
                }}
              >
                <MessageSquarePlus />
              </button>
            )}
          </header>
        ) : (
          <header>
            <b className="logo">
              <Layers />
            </b>
            <strong>LMS AI</strong>
            <span className="divider" />
            {!studio && (
              <button className="backChat" onClick={() => switchView(false)}>
                <MessageSquareText /> Mở chat
              </button>
            )}
            <span className="spacer" />
            {scenePicker}
            <button
              className="active"
              disabled={busy}
              onClick={() => {
                resetChat();
                open(!studio);
                if (studio)
                  fetch("/api/demo/users")
                    .then((r) => r.json())
                    .then(setUsers);
              }}
            >
              <Database />
              {studio ? "Về truy vấn" : "Dataset V5"}
            </button>
            <small className="demoInfo">
              <i /> Dữ liệu mô phỏng
            </small>
            <span className="divider" />
            <Database /> SQLite
          </header>
        )}
        {studio && admin ? (
          <Studio
            user={id}
            demo={async (user, d) => {
              const list = await fetch("/api/demo/users").then((r) => r.json());
              setUsers(list);
              choose(user);
              test(d);
              mode(false);

              setLab(false);
              open(false);
            }}
          />
        ) : (
          <main>
            {!focus && (
              <aside>
                <section>
                  <h3>
                    <UserRound />
                    Ngữ cảnh truy cập
                  </h3>
                  <label>Người dùng thử nghiệm</label>
                  {roleSelect}
                  <p>
                    <School />
                    {u?.school}
                  </p>
                  <p>
                    <BookOpen />
                    Lớp {u?.classes.join(", ")}
                  </p>
                  <details>
                    <summary>
                      <ShieldCheck />
                      Quyền truy cập ({u?.permissions.length})<ChevronRight />
                    </summary>
                    {u?.permissions.map((x) => (
                      <code key={x}>{x}</code>
                    ))}
                  </details>
                  <label>Nhà cung cấp mô hình</label>
                  <select
                    value={provider}
                    disabled={manual || busy}
                    onChange={(e) => {
                      resetChat();
                      setProvider(e.target.value);
                    }}
                  >
                    <option value="mock">
                      Ngoại tuyến · Câu mẫu và hỏi tiếp
                    </option>
                    <option value="openai">AI · Hỏi tự do (API)</option>
                    <option value="ollama">Ollama · Cục bộ</option>
                  </select>
                </section>
                <section className="samples">
                  <h3>
                    <Lightbulb />
                    Câu hỏi mẫu <em>{samples.length}</em>
                  </h3>
                  <div>
                    {samples.map((x, i) => (
                      <button
                        disabled={busy}
                        className={prompt === x[0] ? "active" : ""}
                        key={i}
                        onClick={() => pick(x)}
                      >
                        <small>{String(i + 1).padStart(2, "0")}</small>
                        {x[0]}
                      </button>
                    ))}
                  </div>
                </section>
              </aside>
            )}
            <article>
              <section className={"editor" + (welcome ? " welcome" : "")}>
                {!focus && (
                  <nav>
                    {["Trò chuyện", "JSON thủ công"].map((x, i) => (
                      <button
                        disabled={busy}
                        key={x}
                        className={manual === !!i ? "on" : ""}
                        onClick={() => {
                          if (manual === !!i) return;
                          finish();
                          mode(!!i);
                          clear();
                          if (!i && active?.result) {
                            set(active?.result);
                            warn(active?.result?.error || "");
                          }
                        }}
                      >
                        {i ? <Braces /> : <MessageSquareText />}
                        {x}
                      </button>
                    ))}
                    {!manual && (
                      <button
                        className="newChat"
                        title="Cuộc trò chuyện mới"
                        aria-label="Cuộc trò chuyện mới"
                        disabled={busy}
                        onClick={() => {
                          resetChat();
                          input.current?.focus();
                        }}
                      >
                        <MessageSquarePlus />
                      </button>
                    )}
                  </nav>
                )}
                {!focus && !manual && (
                  <small className="modelVersion">Optimized V5</small>
                )}
                {!manual && (
                  <Conversation
                    key={activeId ?? "fresh"}
                    focus={focus}
                    playing={playing}
                    finish={finish}
                    steps={steps}
                    turns={turns}
                    pending={pending}
                    mock={provider === "mock"}
                    welcome={
                      <Welcome
                        scene={scene}
                        school={u?.school}
                        overview={overview}
                        busy={busy || loading}
                        ask={askSample}
                      />
                    }
                    showRows={
                      admin &&
                      rows?.length &&
                      res?.answer === turns.at(-1)?.reply
                        ? () => {
                            view(0);
                            switchView(true);
                            requestAnimationFrame(() =>
                              results.current?.scrollIntoView({
                                block: "start",
                              }),
                            );
                          }
                        : undefined
                    }
                  />
                )}
                <div className={manual ? "manualBox" : "composerBox"}>
                  {!manual && context && !pending && !playing && (
                    <div className="chatContext">
                      <MessageSquareText /> Hỏi tiếp về{" "}
                      <strong>{context.label}</strong>
                    </div>
                  )}
                  {!manual && !pending && (
                    <ContextNotice
                      turns={turns}
                      fresh={() => {
                        resetChat();
                        input.current?.focus();
                      }}
                    />
                  )}
                  <textarea
                    ref={input}
                    rows={manual ? undefined : 1}
                    aria-label={manual ? "Truy vấn" : "Câu hỏi"}
                    spellCheck={false}
                    disabled={busy || loading}
                    className={manual ? "manual" : "composer"}
                    value={manual ? source : prompt}
                    placeholder={
                      manual
                        ? "Nhập JSON độc lập. Bộ lọc học sinh từ trò chuyện chỉ áp dụng trong chat."
                        : suggestion
                          ? suggestion
                          : context
                            ? "Hỏi tiếp hoặc nhập câu hỏi mới…"
                            : provider === "mock"
                              ? "Chọn câu hỏi mẫu…"
                              : "Nhập câu hỏi của bạn…"
                    }
                    aria-description={
                      suggestion && "Nhấn Tab để điền câu gợi ý"
                    }
                    onChange={(e) => {
                      if (manual) clear();
                      manual ? edit(e.target.value) : setPrompt(e.target.value);
                    }}
                    onKeyDown={(e) => {
                      if (
                        e.key === "Tab" &&
                        !e.shiftKey &&
                        !prompt &&
                        suggestion
                      ) {
                        e.preventDefault();
                        fill();
                      }
                      if (
                        e.key === "Enter" &&
                        !e.nativeEvent.isComposing &&
                        (manual ? e.ctrlKey : !e.shiftKey)
                      ) {
                        e.preventDefault();
                        run(manual ? "execute" : "natural");
                      }
                    }}
                  />
                  <footer>
                    {manual ? (
                      <>
                        <button
                          title="Khôi phục ví dụ"
                          onClick={() =>
                            pick(samples.find(([, q]) => !q.insight)!)
                          }
                          disabled={busy || !samples.length}
                        >
                          <RotateCcw />
                        </button>
                        <button
                          disabled={busy}
                          onClick={() => {
                            try {
                              edit(pretty(JSON.parse(source)));
                              clear();
                            } catch {
                              warn("JSON không hợp lệ.");
                            }
                          }}
                        >
                          Định dạng
                        </button>
                        <button disabled={busy} onClick={() => run("validate")}>
                          Kiểm tra
                        </button>
                        <button disabled={busy} onClick={() => run("compile")}>
                          Biên dịch SQL
                        </button>
                      </>
                    ) : focus ? (
                      <>
                        <button
                          className="allSamples"
                          title="Câu hỏi mẫu"
                          aria-label="Câu hỏi mẫu"
                          disabled={busy}
                          onClick={() => examplesDialog.current?.showModal()}
                        >
                          <BookOpenText />
                          <span>Câu mẫu</span>
                        </button>
                      </>
                    ) : (
                      <>
                        <small>
                          {provider === "mock"
                            ? "Mô phỏng · Câu mẫu và hỏi tiếp"
                            : "Enter để gửi · Shift + Enter để xuống dòng"}
                        </small>
                        {!prompt && lastQuestion && (
                          <button
                            disabled={busy}
                            onClick={() => {
                              setPrompt(lastQuestion);
                              input.current?.focus();
                            }}
                          >
                            <RotateCcw /> Dùng lại câu hỏi
                          </button>
                        )}
                      </>
                    )}
                    <span className="spacer" />
                    {suggestion && !prompt && <FillHint fill={fill} />}
                    {!manual && <ContextMeter turns={turns} />}
                    {pending || (playing && !prompt.trim()) ? (
                      <button
                        className="primary skip"
                        title={playing ? "Hiện toàn bộ" : "Dừng chờ"}
                        aria-label={playing ? "Hiện toàn bộ" : "Dừng chờ"}
                        onClick={() =>
                          playing ? finish() : controller.current?.abort()
                        }
                      >
                        {playing ? (
                          <FastForward />
                        ) : (
                          <Square fill="currentColor" />
                        )}
                        {!focus && (playing ? "Hiện toàn bộ" : "Dừng chờ")}
                      </button>
                    ) : (
                      <button
                        title={manual ? "Chạy truy vấn" : "Gửi"}
                        aria-label={manual ? "Chạy truy vấn" : "Gửi"}
                        disabled={
                          busy ||
                          (!manual &&
                            (!prompt.trim() || loading || isFull(turns)))
                        }
                        className="primary"
                        onClick={() => run(manual ? "execute" : "natural")}
                      >
                        {manual ? <Play fill="currentColor" /> : <ArrowUp />}
                        {!focus &&
                          (busy
                            ? "Đang chạy…"
                            : manual
                              ? "Chạy truy vấn"
                              : "Gửi")}
                      </button>
                    )}
                  </footer>
                </div>
                {focus && welcome && scene === "paper" && (
                  <div className="suggestions">
                    <Counts
                      overview={overview}
                      busy={busy || loading}
                      ask={askSample}
                    />
                    <p className="overviewNote">
                      {u?.school ? u.school + ", học kỳ này. " : ""}Dữ liệu mô
                      phỏng.
                    </p>
                  </div>
                )}
                {focus && welcome && scene !== "paper" && (
                  <div className="suggestions">
                    {samples
                      .filter(([, query]) => query.insight)
                      .map((sample) => (
                        <button
                          key={sample[0]}
                          onClick={() => reloadQuestion(sample)}
                        >
                          {sample[0]}
                        </button>
                      ))}
                  </div>
                )}
                {focus && !welcome && (
                  <small className="disclaimer">
                    {u?.school} · Dữ liệu mô phỏng. AI có thể nhầm, bạn nhớ đối
                    chiếu số liệu.
                  </small>
                )}
                {focus && (
                  <dialog
                    ref={settingsDialog}
                    className="examplesDialog settingsDialog"
                    aria-label="Cài đặt"
                  >
                    <h3>
                      Cài đặt
                      <button
                        aria-label="Đóng"
                        onClick={() => settingsDialog.current?.close()}
                      >
                        <X />
                      </button>
                    </h3>
                    <div>
                      <span className="settingName">Giao diện</span>
                      {scenePicker}
                      <label htmlFor="provider">Nguồn trả lời</label>
                      <select
                        id="provider"
                        value={provider}
                        disabled={busy}
                        onChange={(e) => {
                          resetChat();
                          setProvider(e.target.value);
                        }}
                      >
                        <option value="openai">AI qua API, hỏi tự do</option>
                        <option value="ollama">Ollama trên máy chủ</option>
                        <option value="mock">Ngoại tuyến, chỉ câu mẫu</option>
                      </select>
                      <small>
                        Đổi nguồn sẽ mở cuộc trò chuyện mới. Bộ xử lý truy vấn:
                        Optimized V5.
                      </small>
                    </div>
                  </dialog>
                )}
                {focus && (
                  <dialog ref={examplesDialog} className="examplesDialog">
                    <h3>
                      <Lightbulb /> Câu hỏi mẫu
                      <button
                        aria-label="Đóng"
                        onClick={() => examplesDialog.current?.close()}
                      >
                        <X />
                      </button>
                    </h3>
                    <div>
                      {samples.map((sample, i) => (
                        <button key={i} onClick={() => reloadQuestion(sample)}>
                          {sample[0]}
                        </button>
                      ))}
                    </div>
                  </dialog>
                )}
              </section>
              {!focus && (
                <>
                  {res?.routing && (
                    <Routing route={res.routing} mock={provider === "mock"} />
                  )}
                  <section className="results" ref={results}>
                    <h3>
                      <Table2 />
                      Kết quả truy vấn
                      <span className="spacer" />
                      {ok && (
                        <small className="success">
                          <CircleCheck />
                          {rows ? "Thành công" : "Hợp lệ"}
                        </small>
                      )}
                      {res?.ms != null && (
                        <small>
                          <Clock3 />
                          {res.ms} ms
                        </small>
                      )}
                      {res?.cost?.rate && (
                        <small className="success">
                          ≈ {res.cost.vnd.toLocaleString("vi-VN")} ₫
                        </small>
                      )}
                    </h3>
                    <nav>
                      {["Dữ liệu", "JSON", "SQL", "Tham số"].map((x, i) => (
                        <button
                          key={i}
                          className={i === tab ? "on" : ""}
                          disabled={!trace?.[[10, 4, 8, 9][i]]?.output}
                          onClick={() => view(i)}
                        >
                          {x}
                          {!i && rows && <em>{rows.length}</em>}
                        </button>
                      ))}
                    </nav>
                    {error ? (
                      <div role="alert">{error}</div>
                    ) : tab ? (
                      <Code
                        data={trace?.[[10, 4, 8, 9][tab]].output}
                        sql={tab === 2}
                      />
                    ) : !rows?.length ? (
                      <center>
                        {busy
                          ? "Đang xử lý…"
                          : res?.operation
                            ? "Câu phân tích dùng nhiều truy vấn. Bảng số liệu nằm trong khung trò chuyện."
                            : rows
                              ? "Không có dữ liệu phù hợp."
                              : "Chạy truy vấn để xem dữ liệu."}
                      </center>
                    ) : columns.join() === "value" ? (
                      <div className="total">
                        {labels[q.operation]}{" "}
                        {catalog[q.dataset]?.[q.metric]?.description}
                        <strong>{format(rows[0].value, q.metric)}</strong>
                      </div>
                    ) : (
                      <div className="scroll">
                        <table>
                          <thead>
                            <tr>
                              <th>STT</th>
                              {columns.map((k) => (
                                <th key={k}>
                                  {k === "subject_average"
                                    ? "Điểm " + labels[q.subject]
                                    : k === "value"
                                      ? labels[q.operation]
                                      : catalog[q.dataset]?.[k]?.description ||
                                        labels[k] ||
                                        k}
                                  {q.order_by?.some(
                                    (o: any) => o.field === k,
                                  ) && <ArrowDownUp />}
                                </th>
                              ))}
                            </tr>
                          </thead>
                          <tbody>
                            {rows.map((row, i) => (
                              <tr key={i}>
                                <td>{i + 1}</td>
                                {columns.map((k) => (
                                  <td key={k}>
                                    {format(
                                      row[k],
                                      k === "value" ? q.metric : k,
                                    )}
                                  </td>
                                ))}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </section>
                </>
              )}
            </article>
            {!focus && (
              <section className="trace">
                <h3>
                  <Workflow />
                  Tiến trình xử lý
                  <em>
                    {trace?.filter((x) => x.status === "ok").length || 0}/12
                  </em>
                </h3>
                {stages.map((name, i) => {
                  const step = trace?.[i],
                    done = step && step.status !== "skip";
                  return (
                    <details
                      key={i + "-" + res?.ms}
                      open={step?.status === "error"}
                    >
                      <summary>
                        {done ? (
                          step.error ? (
                            <CircleX color="crimson" />
                          ) : (
                            <CircleCheck color="#06966a" />
                          )
                        ) : (
                          <b />
                        )}
                        {name}
                        <small>
                          {done ? step.ms + " ms" : res ? "Bỏ qua" : "—"}
                        </small>
                        <ChevronRight />
                      </summary>
                      {step?.error && <div role="alert">{step.error}</div>}
                      {done && step.output !== undefined && (
                        <Code data={step.output} sql={i === 8} />
                      )}
                    </details>
                  );
                })}
                <div className="stats">
                  <h4>Thống kê thực thi</h4>
                  {[
                    [
                      manual
                        ? "JSON thủ công"
                        : res?.routing?.source === "cache"
                          ? "Mẫu đã lưu"
                          : res?.routing?.source === "rule"
                            ? "Quy tắc"
                            : provider === "mock"
                              ? "Mô phỏng"
                              : "Mô hình",
                      trace?.[3].ms,
                    ],
                    ["Cơ sở dữ liệu", trace?.[10].ms],
                    ["Tổng thời gian", res?.ms],
                  ].map(([k, v]) => (
                    <p key={k}>
                      {k}
                      <span>{v != null ? v + " ms" : "—"}</span>
                    </p>
                  ))}
                  {res?.routing && (
                    <p>
                      Lượt gọi mô hình<span>{res.routing.attempts ?? 0}</span>
                    </p>
                  )}
                  {Object.entries(res?.usage || {}).map(([k, v]) => (
                    <p key={k}>
                      {labels[k]}
                      <span>{v}</span>
                    </p>
                  ))}
                  {res && (
                    <div className="cost">
                      <h4>Chi phí API ước tính · lần này</h4>
                      {!res.cost ? (
                        <small>Thiếu số token hoặc đơn giá</small>
                      ) : !res.cost.rate ? (
                        <small>Không gọi mô hình · 0 ₫</small>
                      ) : (
                        <>
                          <p>
                            Đầu vào<span>${res.cost.input_usd.toFixed(8)}</span>
                          </p>
                          <p>
                            Đầu ra<span>${res.cost.output_usd.toFixed(8)}</span>
                          </p>
                          <p>
                            Tổng USD<strong>${res.cost.usd.toFixed(8)}</strong>
                          </p>
                          <p>
                            Quy đổi
                            <strong>
                              {res.cost.vnd.toLocaleString("vi-VN")} ₫
                            </strong>
                          </p>
                          <small>
                            1 USD ≈ {res.cost.rate.toLocaleString("vi-VN")} ₫
                          </small>
                        </>
                      )}
                    </div>
                  )}
                </div>
              </section>
            )}
          </main>
        )}
      </div>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
