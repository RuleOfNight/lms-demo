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
import { Conversation, readChat } from "./Chat";
import type { TableData } from "./ChatTable";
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
import type { LogEntry } from "./Thoughts";
import "@fontsource/be-vietnam-pro/400.css";
import "@fontsource/be-vietnam-pro/500.css";
import "@fontsource/be-vietnam-pro/600.css";
import "@fontsource/be-vietnam-pro/700.css";
import "@fontsource-variable/big-shoulders";
import "./theme.css";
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
const labels: Record<string, string> = {
  student_name: "Họ và tên",
  class_name: "Lớp",
  behavior_score: "Điểm văn minh",
  absence_count: "Số buổi nghỉ",
  late_count: "Số lần muộn",
  feedback_count: "Số nhận xét",
  subject_average: "Điểm môn",
  overall_average: "ĐTB chung học kỳ",
  value: "Giá trị",
  subject: "Môn học",
  math: "Toán",
  literature: "Ngữ văn",
  english: "Tiếng Anh",
  physics: "Vật lý",
  chemistry: "Hóa học",
  biology: "Sinh học",
  history: "Lịch sử",
  geography: "Địa lý",
  avg: "Trung bình",
  count: "Số học sinh",
  min: "Nhỏ nhất",
  max: "Lớn nhất",
  sum: "Tổng",
  grouped_count: "Số học sinh",
  prompt_tokens: "Token vào",
  completion_tokens: "Token ra",
  total_tokens: "Tổng token",
  cached_tokens: "Token đọc từ bộ nhớ đệm",
};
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
type Row = Record<string, string | number | null>;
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
type DisplayQuery = {
  operation: string;
  metric?: string;
  subject?: string;
  dataset: string;
  class_name?: string;
  period: string;
  scope: string;
  order_by?: { field: string; direction?: string }[];
  group_by?: string[];
  filters?: unknown;
};
type Result = {
  context?: string;
  contextual?: boolean;
  display?: DisplayQuery;
  answer?: string;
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
  return (
    <div className="intro">
      {(scene === "aurora" || scene === "dawn") && <Halo />}
      <h1>{overview ? `Lớp ${overview.room}` : "Lớp học"}</h1>
      <p>{school ? school + ", học kỳ này. " : ""}Dữ liệu mô phỏng.</p>
      {!!overview?.items.length && (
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
      )}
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
  const [catalog, setCatalog] = useState<
    Record<string, Record<string, { description: string }>>
  >({});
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
  const [log, setLog] = useState<LogEntry[]>([]);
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
      setProvider(thread.provider);
      set(thread.result);
      warn(thread.result?.error || "");
    }
    const q = thread?.result?.stages?.[4]?.output;
    edit(q && !thread?.result?.routing?.contextual ? pretty(q) : "");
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
    edit(pretty(q));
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
        const sample =
          list.find((x) => x[1].dataset === trial) || list[1] || list[0];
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
    if (busy || (chat && !s.trim())) return;
    clear();
    finish();
    wait(true);
    const started = performance.now();
    const abort = new AbortController();
    controller.current = abort;
    const steps: LogEntry[] = [];
    setLog([]);
    const onStage = (stage: number) => {
      steps.push({ stage, ms: performance.now() - started });
      setLog([...steps]);
    };
    const threadId = active?.id ?? newThreadId();
    let nextContext = context;
    if (chat) {
      setPending(s);
      setPrompt("");
    }
    function respond(reply: string, failed = false, data?: Result) {
      const turnId = (turns.at(-1)?.id ?? 0) + 1;
      const query = data?.display ?? data?.stages?.[4]?.output;
      const summary =
        data?.rows && query
          ? describeResult(
              data.rows,
              query,
              !!(data.contextual || data.routing?.contextual),
            )
          : undefined;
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
            log: steps,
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
                })
              : source,
        },
      );
      const { ok: success, data } = await readChat<Result>(r, onStage);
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
          : success
            ? "Thống kê vừa hỏi"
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
        if (admin)
          edit(data.routing?.contextual ? "" : pretty(data.stages?.[4].output));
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
  const format = (x: Row[string], field?: string) =>
    x === null
      ? "—"
      : typeof x === "number"
        ? x.toLocaleString(
            "vi-VN",
            field &&
              ["subject_average", "overall_average", "behavior_score"].includes(
                field,
              )
              ? { minimumFractionDigits: 2, maximumFractionDigits: 2 }
              : { maximumFractionDigits: 3 },
          )
        : labels[x] || x;
  function describeResult(
    items: Row[],
    query: DisplayQuery,
    contextual: boolean,
  ): { activity: string; operation: string; table?: TableData } {
    const room =
      query.class_name || (u?.classes.length === 1 ? u.classes[0] : null);
    // The table title already names the class when there is only one.
    const fields = Object.keys(items[0] || {}).filter(
      (key) => !(key === "class_name" && room && items[0].student_name),
    );
    const single = fields.length === 1 && fields[0] === "value";
    const scope = room
      ? "Lớp " + room
      : query.scope === "my_school"
        ? "Toàn trường"
        : "Các lớp phụ trách";
    const [year, term] = query.period.split("-");
    const period = term
      ? `Học kỳ ${term} · ${year}–${+year + 1}`
      : "Học kỳ này";
    const metric = (key: string) => (key === "value" ? query.metric : key);
    const heading = (key: string) => {
      if (key === "subject_average")
        return query.subject ? "Điểm " + labels[query.subject] : "Điểm";
      return labels[key] || catalog[query.dataset]?.[key]?.description || key;
    };
    const aggregate = () => {
      if (!query.metric) return labels[query.operation];
      if (query.metric === "subject_average" && query.operation === "avg")
        return (
          "Điểm trung bình" + (query.subject ? " " + labels[query.subject] : "")
        );
      const name = heading(query.metric);
      return (
        labels[query.operation] +
        " " +
        name.charAt(0).toLowerCase() +
        name.slice(1)
      );
    };
    const source =
      (
        {
          student_performance: "kết quả học tập",
          student_behavior: "điểm văn minh",
          student_attendance: "dữ liệu chuyên cần",
          teacher_feedback: "nhận xét của giáo viên",
        } as Record<string, string>
      )[query.dataset] || "dữ liệu";
    const topic = query.subject
      ? "điểm " + labels[query.subject]
      : fields.includes("overall_average") || query.metric === "overall_average"
        ? "điểm trung bình chung"
        : source;
    const activity = contextual
      ? items.length === 1 && items[0].student_name
        ? `Mình đã tra cứu ${topic} của ${items[0].student_name}.`
        : `Mình đã tra lại ${topic} theo yêu cầu trước.`
      : `Mình đã tra cứu ${topic} của ${scope.charAt(0).toLowerCase() + scope.slice(1)}.`;
    const sort = query.order_by?.[0];
    const group = query.group_by
      ?.map((key) => heading(key).toLowerCase())
      .join(", ");
    let operation =
      (
        {
          count: "Đếm học sinh",
          grouped_count: "Đếm học sinh",
          avg: "Tính trung bình",
          sum: "Tính tổng",
          min: "Tìm giá trị nhỏ nhất",
          max: "Tìm giá trị lớn nhất",
        } as Record<string, string>
      )[query.operation] ||
      (query.filters ? "Lọc theo điều kiện" : "Tra cứu theo học sinh");
    if (group) operation += " theo " + group;
    if (sort) {
      const by = sort.field === "value" ? aggregate() : heading(sort.field);
      operation = `Sắp xếp ${by.charAt(0).toLowerCase() + by.slice(1)} ${sort.direction === "desc" ? "giảm dần" : "tăng dần"}`;
    }
    if (!items.length) return { activity, operation };
    const columns = fields.map((key) => ({
      name: key === "value" ? (single ? "Kết quả" : aggregate()) : heading(key),
      numeric: !["student_name", "class_name", "subject"].includes(key),
    }));
    if (single) columns.unshift({ name: "Chỉ số", numeric: false });
    return {
      activity,
      operation,
      table: {
        title: scope + " · " + period,
        columns,
        rows: items.map((row) => {
          const cells = fields.map((key) => {
            const value = row[key];
            const field = metric(key);
            const max =
              field === "behavior_score"
                ? 100
                : field === "subject_average" || field === "overall_average"
                  ? 10
                  : 0;
            const percent =
              typeof value === "number" && max && query.operation !== "sum"
                ? Math.min(100, Math.max(0, (value / max) * 100))
                : undefined;
            const low =
              max === 10 && percent !== undefined && Number(value) < 5;
            return { text: format(value, field), percent, low };
          });
          return single ? [{ text: aggregate() }, ...cells] : cells;
        }),
      },
    };
  }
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
      {focus && <Scene scene={scene} calm={!welcome} />}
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
                    log={log}
                    turns={turns}
                    pending={pending}
                    mock={provider === "mock"}
                    welcome={
                      <Welcome
                        scene={scene}
                        school={u?.school}
                        overview={overview}
                        busy={busy || loading}
                        // These are sample questions, so no paid model call is needed.
                        ask={(question) => run("natural", question, "mock")}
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
                      <button
                        title="Bỏ ngữ cảnh"
                        onClick={() => {
                          if (active) {
                            forget(active);
                            saveRecord({ ...active, context: undefined });
                          }
                        }}
                      >
                        Bỏ ngữ cảnh
                      </button>
                    </div>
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
                        : context
                          ? "Hỏi tiếp hoặc nhập câu hỏi mới…"
                          : provider === "mock"
                            ? "Chọn câu hỏi mẫu…"
                            : "Nhập câu hỏi của bạn…"
                    }
                    onChange={(e) => {
                      if (manual) clear();
                      manual ? edit(e.target.value) : setPrompt(e.target.value);
                    }}
                    onKeyDown={(e) => {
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
                          onClick={() => pick(samples[0])}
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
                          busy || (!manual && (!prompt.trim() || loading))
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
                {focus && welcome && (
                  <div className="suggestions">
                    {[18, 12].map((index, i) => {
                      const sample = samples[index] || samples[i + 1];
                      return (
                        sample && (
                          <button
                            key={i}
                            onClick={() => reloadQuestion(sample)}
                          >
                            {sample[0]}
                          </button>
                        )
                      );
                    })}
                  </div>
                )}
                {focus && !welcome && (
                  <small className="disclaimer">
                    {u?.school} · Dữ liệu mô phỏng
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
