import {
  Check,
  ChevronDown,
  CircleAlert,
  CircleCheck,
  Clock3,
  PenLine,
  Plus,
  RotateCcw,
  X,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource/be-vietnam-pro/400.css";
import "@fontsource/be-vietnam-pro/500.css";
import "@fontsource/be-vietnam-pro/600.css";
import { checkComment, checkRow, hideNames, type Issue } from "./checks";
import {
  levels,
  notes,
  roster,
  sample,
  subjects,
  type Book,
  type Level,
  type Row,
  type Subject,
} from "./data";
import "./comments.css";

type Style = "record" | "family";
type Draft =
  | { state: "loading" }
  | { state: "ready"; text: string; source: "model" | "mock" }
  | { state: "error"; text: string };
type Drafts = Record<string, Draft>;
type Filter = "all" | "todo" | "review" | "done";
type Toast = { text: string; undo?: () => void };

const STORE = "nhan-xet-demo-1";
const styles: Record<Style, string> = {
  record: "Ghi học bạ, xưng “em”",
  family: "Gửi phụ huynh, xưng “con”",
};
const names = roster.map((r) => r.name);
const nameOf = (id: number) => roster[id - 1].name;
const hasNotes = (r: Row) =>
  r.strengths.length + r.needs.length > 0 || r.extra.trim().length > 1;
const statusOf = (r: Row, issues: Issue[]): Filter =>
  issues.length
    ? "review"
    : r.level && r.score.trim() && r.comment.trim()
      ? "done"
      : "todo";

function load(): Book {
  try {
    const book = JSON.parse(localStorage.getItem(STORE) ?? "");
    if (subjects.every((s) => book[s]?.length === roster.length)) return book;
  } catch {
    // Lần đầu mở hoặc dữ liệu cũ hỏng thì dùng dữ liệu mẫu.
  }
  return sample();
}

async function requestDrafts(
  subject: Subject,
  style: Style,
  rows: Row[],
  avoid: string[],
  previous: Record<number, string>,
) {
  const response = await fetch("/api/comments/suggest", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    // Không gửi tên, mã học sinh và điểm số.
    body: JSON.stringify({
      subject,
      style,
      avoid: avoid.map((t) => hideNames(t, names).slice(0, 600)),
      students: rows.map((r) => ({
        ref: r.id,
        level: r.level || null,
        strengths: r.strengths,
        needs: r.needs,
        extra: hideNames(r.extra, names).slice(0, 600),
        previous: hideNames(previous[r.id] ?? "", names).slice(0, 600),
      })),
    }),
  });
  if (!response.ok) {
    const detail = (await response.json().catch(() => null))?.detail;
    throw new Error(
      typeof detail === "string" ? detail : "Chưa lấy được gợi ý. Hãy thử lại.",
    );
  }
  return (await response.json()) as {
    source: "model" | "mock";
    items: { ref: number; text: string | null }[];
  };
}

function Chips({
  title,
  items,
  chosen,
  tone,
  onToggle,
}: {
  title: string;
  items: string[];
  chosen: string[];
  tone: "good" | "need";
  onToggle: (item: string) => void;
}) {
  return (
    <fieldset className={"chips " + tone}>
      <legend>{title}</legend>
      {items.map((item) => {
        const on = chosen.includes(item);
        return (
          <button
            key={item}
            type="button"
            aria-pressed={on}
            onClick={() => onToggle(item)}
          >
            {on ? <Check /> : <Plus />}
            {item}
          </button>
        );
      })}
    </fieldset>
  );
}

function App() {
  const [saved, setSaved] = useState(load);
  const [book, setBook] = useState(saved);
  const [subject, setSubject] = useState<Subject>("Tiếng Việt");
  const [style, setStyle] = useState<Style>("record");
  const [drafts, setDrafts] = useState<Drafts>({});
  const [open, setOpen] = useState<number | null>(null);
  const [filter, setFilter] = useState<Filter>("all");
  // Giữ danh sách lúc bấm lọc, để dòng đang sửa không biến mất giữa chừng.
  const [shown, setShown] = useState<number[] | null>(null);
  const [toast, setToast] = useState<Toast | null>(null);
  const confirm = useRef<HTMLDialogElement>(null);
  const reset = useRef<HTMLDialogElement>(null);

  const rows = book[subject];
  const issues = useMemo(
    () => new Map(rows.map((r) => [r.id, checkRow(r, subject, rows, nameOf)])),
    [rows, subject],
  );
  const statuses = new Map(
    rows.map((r) => [r.id, statusOf(r, issues.get(r.id)!)]),
  );
  const count = (f: Filter) =>
    f === "all"
      ? rows.length
      : [...statuses.values()].filter((s) => s === f).length;
  const changed = (s: Subject) =>
    JSON.stringify(book[s]) !== JSON.stringify(saved[s]);
  const dirty = changed(subject);
  const badScore = [...issues.values()].some((list) =>
    list.some((i) => i.field === "score"),
  );
  const anyDirty = subjects.some(changed);

  const key = (id: number) => subject + id;
  const draftOf = (id: number) => drafts[key(id)];
  const draftIssues = (id: number) => {
    const draft = draftOf(id);
    if (draft?.state !== "ready") return [];
    const others = rows
      .filter((r) => r.id !== id)
      .flatMap((r) => {
        const d = draftOf(r.id);
        return [r.comment, d?.state === "ready" ? d.text : ""]
          .filter((t) => t.trim())
          .map((text) => ({ name: nameOf(r.id), text }));
      });
    return checkComment(draft.text, subject, others);
  };
  const ready = rows.filter((r) => draftOf(r.id)?.state === "ready");
  const clean = ready.filter((r) => !draftIssues(r.id).length);
  const loading = rows.some((r) => draftOf(r.id)?.state === "loading");
  const wanting = rows.filter(
    (r) =>
      !draftOf(r.id) &&
      (!r.comment.trim() ||
        issues.get(r.id)!.some((i) => i.field === "comment")),
  );
  const eligible = wanting.filter(hasNotes);
  const missing = wanting.filter((r) => !hasNotes(r));

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), 6000);
    return () => clearTimeout(timer);
  }, [toast]);
  useEffect(() => {
    if (!anyDirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    addEventListener("beforeunload", warn);
    return () => removeEventListener("beforeunload", warn);
  }, [anyDirty]);

  const patch = (id: number, change: Partial<Row>) =>
    setBook((b) => ({
      ...b,
      [subject]: b[subject].map((r) => (r.id === id ? { ...r, ...change } : r)),
    }));
  const toggle = (row: Row, group: "strengths" | "needs", item: string) =>
    patch(row.id, {
      [group]: row[group].includes(item)
        ? row[group].filter((x) => x !== item)
        : [...row[group], item],
    });
  const dropDrafts = (ids: number[], from = subject) =>
    setDrafts((d) => {
      const next = { ...d };
      for (const id of ids) delete next[from + id];
      return next;
    });
  function pick(f: Filter) {
    setFilter(f);
    setShown(
      f === "all"
        ? null
        : rows.filter((r) => statuses.get(r.id) === f).map((r) => r.id),
    );
    setOpen(null);
  }
  function pickSubject(s: Subject) {
    setSubject(s);
    setFilter("all");
    setShown(null);
    setOpen(null);
  }

  async function suggest(targets: Row[]) {
    const from = subject;
    const put = (entries: [number, Draft][]) =>
      setDrafts((d) => ({
        ...d,
        ...Object.fromEntries(entries.map(([id, v]) => [from + id, v])),
      }));
    const previous: Record<number, string> = {};
    for (const r of targets) {
      const old = draftOf(r.id);
      previous[r.id] = old?.state === "ready" ? old.text : "";
    }
    const ids = new Set(targets.map((r) => r.id));
    const avoid = rows
      .filter((r) => !ids.has(r.id))
      .flatMap((r) => {
        const d = draftOf(r.id);
        return [r.comment, d?.state === "ready" ? d.text : ""];
      })
      .filter((t) => t.trim());
    put(targets.map((r) => [r.id, { state: "loading" }]));
    const groups: Row[][] = [];
    for (let i = 0; i < targets.length; i += 4)
      groups.push(targets.slice(i, i + 4));
    await Promise.all(
      groups.map(async (group) => {
        try {
          const result = await requestDrafts(
            from,
            style,
            group,
            avoid,
            previous,
          );
          put(
            result.items.map(({ ref, text }) => [
              ref,
              text
                ? { state: "ready", text, source: result.source }
                : {
                    state: "error",
                    text: "Bản nháp chưa đạt yêu cầu nên đã bị loại.",
                  },
            ]),
          );
        } catch (e) {
          const text =
            e instanceof TypeError
              ? "Mất kết nối tới máy chủ."
              : (e as Error).message;
          put(group.map((r) => [r.id, { state: "error", text }]));
        }
      }),
    );
  }

  function accept(targets: Row[]) {
    const before = book[subject];
    const from = subject;
    const kept = Object.fromEntries(
      targets.map((r) => [from + r.id, draftOf(r.id)!]),
    );
    const text = new Map(
      targets.map((r) => [r.id, (draftOf(r.id) as { text: string }).text]),
    );
    setBook((b) => ({
      ...b,
      [from]: b[from].map((r) =>
        text.has(r.id) ? { ...r, comment: text.get(r.id)! } : r,
      ),
    }));
    dropDrafts(targets.map((r) => r.id));
    setToast({
      text:
        targets.length === 1
          ? `Đã đưa gợi ý vào nhận xét của ${nameOf(targets[0].id)}.`
          : `Đã đưa ${targets.length} gợi ý vào bảng. Bạn vẫn sửa được từng câu.`,
      undo: () => {
        setBook((b) => ({
          ...b,
          [from]: b[from].map((r) =>
            text.has(r.id)
              ? { ...r, comment: before.find((x) => x.id === r.id)!.comment }
              : r,
          ),
        }));
        setDrafts((d) => ({ ...d, ...kept }));
      },
    });
  }

  function save() {
    const next = { ...saved, [subject]: rows };
    confirm.current?.close();
    try {
      localStorage.setItem(STORE, JSON.stringify(next));
    } catch {
      setToast({
        text: "Trình duyệt không cho lưu. Dữ liệu vẫn còn trên bảng.",
      });
      return;
    }
    setSaved(next);
    setToast({ text: `Đã lưu điểm và nhận xét môn ${subject}.` });
  }
  function discard() {
    const before = rows;
    const from = subject;
    setBook((b) => ({ ...b, [from]: saved[from] }));
    setToast({
      text: "Đã trở về bản lưu gần nhất.",
      undo: () => setBook((b) => ({ ...b, [from]: before })),
    });
  }
  function restore() {
    try {
      localStorage.removeItem(STORE);
    } catch {
      // Không có gì để xóa.
    }
    const fresh = sample();
    setSaved(fresh);
    setBook(fresh);
    setDrafts({});
    pick("all");
    reset.current?.close();
    setToast({ text: "Đã đặt lại dữ liệu mẫu." });
  }

  const visible = shown ? rows.filter((r) => shown.includes(r.id)) : rows;
  const tiles: [Filter, string][] = [
    ["all", "Tất cả"],
    ["todo", "Chưa nhập đủ"],
    ["review", "Cần xem lại"],
    ["done", "Đã hoàn thành"],
  ];

  return (
    <>
      <header className="top">
        <span className="brand">
          <i aria-hidden="true">
            <PenLine />
          </i>
          Trường Tiểu học Demo
        </span>
        <button className="fake" onClick={() => reset.current?.showModal()}>
          <RotateCcw />
          Đặt lại dữ liệu giả
        </button>
        <span className="me">
          <b>Nguyễn Thu Lan</b>
          <small>Chủ nhiệm lớp 3A</small>
        </span>
      </header>

      <main>
        <div className="heading">
          <div>
            <h1>Nhập điểm và nhận xét</h1>
            <p>Lớp 3A, cuối học kỳ 1, năm học 2026–2027</p>
          </div>
          <div className="ask">
            <label>
              <span>Kiểu nhận xét</span>
              <span className="select">
                <select
                  value={style}
                  onChange={(e) => setStyle(e.target.value as Style)}
                >
                  {Object.entries(styles).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
                <ChevronDown />
              </span>
            </label>
            <button
              className="primary"
              disabled={!eligible.length || loading}
              onClick={() => suggest(eligible)}
            >
              <PenLine />
              {loading
                ? "Đang viết nháp…"
                : eligible.length
                  ? `Gợi ý nhận xét cho ${eligible.length} em`
                  : "Gợi ý nhận xét"}
            </button>
          </div>
        </div>

        <nav className="subjects" aria-label="Môn học">
          {subjects.map((s) => (
            <button
              key={s}
              aria-current={s === subject ? "page" : undefined}
              onClick={() => pickSubject(s)}
            >
              {s}
              {changed(s) && <em title="Có thay đổi chưa lưu">Chưa lưu</em>}
            </button>
          ))}
        </nav>

        <section className="card">
          <div className="tiles" role="group" aria-label="Lọc học sinh">
            {tiles.map(([f, label]) => (
              <button
                key={f}
                className={f}
                aria-pressed={filter === f}
                onClick={() => pick(f)}
              >
                <span>{label}</span>
                <b>{count(f)}</b>
              </button>
            ))}
          </div>

          {missing.length > 0 && (
            <p className="hint">
              {missing.length} em chưa có ghi nhận nên chưa gợi ý được:{" "}
              {missing.map((r, i) => (
                <span key={r.id}>
                  {i > 0 && ", "}
                  <button
                    onClick={() => {
                      pick("all");
                      setOpen(r.id);
                      requestAnimationFrame(() =>
                        document
                          .getElementById("row" + r.id)
                          ?.scrollIntoView({ block: "center" }),
                      );
                    }}
                  >
                    {nameOf(r.id)}
                  </button>
                </span>
              ))}
            </p>
          )}

          <table>
            <thead>
              <tr>
                <th className="n">STT</th>
                <th>Học sinh</th>
                <th>Mức đạt được</th>
                <th>Điểm</th>
                <th>Ghi nhận của giáo viên</th>
                <th>Nhận xét</th>
              </tr>
            </thead>
            {visible.map((row) => {
              const student = roster[row.id - 1];
              const found = issues.get(row.id)!;
              const of = (field: Issue["field"]) =>
                found.filter((i) => i.field === field);
              const draft = draftOf(row.id);
              const warnings = draftIssues(row.id);
              const status = statuses.get(row.id)!;
              const expanded = open === row.id;
              return (
                <tbody
                  key={subject + row.id}
                  id={"row" + row.id}
                  className={expanded ? "open" : undefined}
                >
                  <tr>
                    <td className="n">{row.id}</td>
                    <td className="who">
                      <b>{student.name}</b>
                      <small>{student.code}</small>
                      <span className={"state " + status}>
                        {status === "done" ? (
                          <CircleCheck />
                        ) : status === "review" ? (
                          <CircleAlert />
                        ) : (
                          <Clock3 />
                        )}
                        {status === "done"
                          ? "Đã hoàn thành"
                          : status === "review"
                            ? "Cần xem lại"
                            : "Chưa nhập đủ"}
                      </span>
                    </td>
                    <td className="level" data-label="Mức đạt được">
                      <span className="select">
                        <select
                          aria-label={"Mức đạt được của " + student.name}
                          aria-invalid={of("level").length > 0}
                          value={row.level}
                          onChange={(e) =>
                            patch(row.id, { level: e.target.value as Level })
                          }
                        >
                          <option value="">Chọn mức</option>
                          {Object.entries(levels).map(([k, v]) => (
                            <option key={k} value={k}>
                              {v}
                            </option>
                          ))}
                        </select>
                        <ChevronDown />
                      </span>
                      <Notes items={of("level")} />
                    </td>
                    <td className="score" data-label="Điểm">
                      <input
                        inputMode="decimal"
                        aria-label={"Điểm của " + student.name}
                        aria-invalid={of("score").length > 0}
                        value={row.score}
                        maxLength={5}
                        placeholder="–"
                        onChange={(e) =>
                          patch(row.id, { score: e.target.value })
                        }
                      />
                      <Notes items={of("score")} />
                    </td>
                    <td className="seen" data-label="Ghi nhận của giáo viên">
                      <button
                        className="noteBox"
                        aria-expanded={expanded}
                        aria-controls={"notes" + row.id}
                        aria-label={"Sửa ghi nhận về " + student.name}
                        onClick={() => setOpen(expanded ? null : row.id)}
                      >
                        {hasNotes(row) ? (
                          <span>
                            {row.strengths.map((x) => (
                              <i key={x} className="good">
                                {x}
                              </i>
                            ))}
                            {row.needs.map((x) => (
                              <i key={x} className="need">
                                {x}
                              </i>
                            ))}
                            {row.extra.trim() && <i>{row.extra}</i>}
                          </span>
                        ) : (
                          <span className="empty">Thêm ghi nhận</span>
                        )}
                        <ChevronDown />
                      </button>
                    </td>
                    <td className="text" data-label="Nhận xét">
                      <textarea
                        aria-label={"Nhận xét về " + student.name}
                        aria-invalid={of("comment").length > 0}
                        rows={2}
                        maxLength={600}
                        placeholder="Nhập nhận xét"
                        value={row.comment}
                        onChange={(e) =>
                          patch(row.id, { comment: e.target.value })
                        }
                      />
                      <Notes items={of("comment")} />
                      {!draft && (
                        <button
                          className="link"
                          disabled={!hasNotes(row)}
                          title={
                            hasNotes(row)
                              ? undefined
                              : "Cần ít nhất một ghi nhận để gợi ý không chung chung"
                          }
                          onClick={() => suggest([row])}
                        >
                          <PenLine />
                          {row.comment.trim()
                            ? "Gợi ý cách viết khác"
                            : "Gợi ý"}
                        </button>
                      )}
                      {draft && (
                        <div className="draft" aria-live="polite">
                          {draft.state === "loading" && (
                            <p className="writing">
                              <span>Đang viết nháp…</span>
                            </p>
                          )}
                          {draft.state === "error" && (
                            <>
                              <p className="failed">{draft.text}</p>
                              <div>
                                <button onClick={() => suggest([row])}>
                                  Thử lại
                                </button>
                                <button onClick={() => dropDrafts([row.id])}>
                                  Đóng
                                </button>
                              </div>
                            </>
                          )}
                          {draft.state === "ready" && (
                            <>
                              <small>
                                {draft.source === "model"
                                  ? "Bản nháp AI viết"
                                  : "Bản nháp mô phỏng, chưa nối AI"}
                              </small>
                              <p>{draft.text}</p>
                              <Notes items={warnings} />
                              <div>
                                <button
                                  className="use"
                                  onClick={() => accept([row])}
                                >
                                  <Check />
                                  {row.comment.trim() ? "Thay câu cũ" : "Dùng"}
                                </button>
                                <button onClick={() => suggest([row])}>
                                  <RotateCcw />
                                  Viết lại
                                </button>
                                <button onClick={() => dropDrafts([row.id])}>
                                  <X />
                                  Bỏ
                                </button>
                              </div>
                            </>
                          )}
                        </div>
                      )}
                    </td>
                  </tr>
                  {expanded && (
                    <tr className="picker" id={"notes" + row.id}>
                      <td colSpan={6}>
                        <div>
                          <Chips
                            title="Em làm tốt"
                            tone="good"
                            items={notes[subject].strengths}
                            chosen={row.strengths}
                            onToggle={(x) => toggle(row, "strengths", x)}
                          />
                          <Chips
                            title="Em cần rèn thêm"
                            tone="need"
                            items={notes[subject].needs}
                            chosen={row.needs}
                            onToggle={(x) => toggle(row, "needs", x)}
                          />
                          <label className="extra">
                            Ghi thêm điều bạn thấy ở lớp
                            <input
                              value={row.extra}
                              maxLength={200}
                              placeholder="Ví dụ: hay giúp bạn cùng bàn"
                              onChange={(e) =>
                                patch(row.id, { extra: e.target.value })
                              }
                            />
                          </label>
                          <div className="pickerEnd">
                            <button
                              className="primary"
                              disabled={
                                !hasNotes(row) || draft?.state === "loading"
                              }
                              onClick={() => {
                                setOpen(null);
                                suggest([row]);
                              }}
                            >
                              <PenLine />
                              Gợi ý từ các ghi nhận này
                            </button>
                            <button onClick={() => setOpen(null)}>Xong</button>
                          </div>
                        </div>
                      </td>
                    </tr>
                  )}
                </tbody>
              );
            })}
          </table>
          {!visible.length && (
            <p className="none">
              {filter === "review"
                ? "Không có chỗ nào cần xem lại."
                : filter === "done"
                  ? "Chưa có em nào hoàn thành."
                  : "Cả lớp đã nhập đủ."}
            </p>
          )}
        </section>
      </main>

      {(dirty || ready.length > 0) && (
        <div className="bar" role="region" aria-label="Lưu thay đổi">
          {ready.length > 0 && (
            <div className="pending">
              <span>
                {ready.length} gợi ý chờ bạn đọc
                {ready.length > clean.length &&
                  `, ${ready.length - clean.length} có cảnh báo`}
              </span>
              <button disabled={!clean.length} onClick={() => accept(clean)}>
                Dùng {clean.length} gợi ý
              </button>
              <button onClick={() => dropDrafts(ready.map((r) => r.id))}>
                Bỏ hết
              </button>
            </div>
          )}
          {dirty && (
            <div className="saving">
              <button onClick={discard}>Huỷ thay đổi</button>
              <button
                className="primary"
                onClick={() =>
                  count("review") ? confirm.current?.showModal() : save()
                }
              >
                Cập nhật
              </button>
            </div>
          )}
        </div>
      )}

      <div className="toast" role="status">
        {toast && (
          <p>
            {toast.text}
            {toast.undo && (
              <button
                onClick={() => {
                  toast.undo!();
                  setToast(null);
                }}
              >
                Hoàn tác
              </button>
            )}
          </p>
        )}
      </div>

      <dialog ref={confirm} aria-labelledby="confirmTitle">
        <h2 id="confirmTitle">Còn {count("review")} em cần xem lại</h2>
        <ul>
          {rows
            .filter((r) => issues.get(r.id)!.length)
            .map((r) => (
              <li key={r.id}>
                <b>{nameOf(r.id)}</b>
                <span>
                  {issues
                    .get(r.id)!
                    .map((i) => i.text)
                    .join(". ")}
                </span>
              </li>
            ))}
        </ul>
        <div>
          {badScore ? (
            <span className="blocked">Sửa điểm sai trước khi lưu.</span>
          ) : (
            <button onClick={save}>Vẫn lưu</button>
          )}
          <button
            className="primary"
            onClick={() => {
              confirm.current?.close();
              pick("review");
            }}
          >
            Xem lại
          </button>
        </div>
      </dialog>
      <dialog ref={reset} aria-labelledby="resetTitle">
        <h2 id="resetTitle">Đặt lại dữ liệu mẫu?</h2>
        <p>
          Học sinh, điểm và nhận xét ở đây đều là giả. Đặt lại sẽ xoá mọi thay
          đổi bạn đã làm trên trình duyệt này.
        </p>
        <div>
          <button onClick={() => reset.current?.close()}>Để nguyên</button>
          <button className="primary" onClick={restore}>
            Đặt lại
          </button>
        </div>
      </dialog>
    </>
  );
}

function Notes({ items }: { items: Issue[] }) {
  if (!items.length) return null;
  return (
    <ul className="issues">
      {items.map((i) => (
        <li key={i.text}>
          <CircleAlert />
          {i.text}
        </li>
      ))}
    </ul>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
