import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  SquarePen,
  Search,
  PanelLeftClose,
  Ellipsis,
  Pencil,
  Trash2,
  X,
  ChevronsUpDown,
} from "lucide-react";
import type { Thread } from "./threads";
import "./sidebar.css";

function groupTitle(time: number) {
  const date = new Date();
  date.setHours(0, 0, 0, 0);
  if (time >= date.getTime()) return "Hôm nay";
  date.setDate(date.getDate() - 1);
  if (time >= date.getTime()) return "Hôm qua";
  date.setDate(date.getDate() - 6);
  if (time >= date.getTime()) return "7 ngày qua";
  return "Trước đó";
}

function when(time: number) {
  const date = new Date(time);
  return groupTitle(time) === "Hôm nay" || groupTitle(time) === "Hôm qua"
    ? date.toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" })
    : date.toLocaleDateString("vi-VN", { day: "numeric", month: "numeric" });
}

export function Sidebar<T>({
  role,
  school,
  roleSelect,
  scenePicker,
  settingsButton,
  threads,
  active,
  busy,
  close,
  select,
  rename,
  remove,
  warning,
}: {
  role?: string;
  school?: string;
  roleSelect: ReactNode;
  scenePicker: ReactNode;
  settingsButton: ReactNode;
  threads: Thread<T>[];
  active?: string;
  busy: boolean;
  close: () => void;
  select: (thread?: Thread<T>) => void;
  rename: (thread: Thread<T>, title: string) => void;
  remove: (thread: Thread<T>) => void;
  warning: string;
}) {
  const [filter, search] = useState("");
  const [target, choose] = useState<Thread<T>>();
  const [action, setAction] = useState<"options" | "rename" | "delete">(
    "options",
  );
  const dialog = useRef<HTMLDialogElement>(null);
  const title = useRef<HTMLInputElement>(null);
  const sidebar = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!target) return;
    dialog.current?.showModal();
    if (action === "rename") title.current?.select();
  }, [target, action]);
  useEffect(() => {
    if (matchMedia("(max-width: 900px)").matches) sidebar.current?.focus();
    function escape(e: KeyboardEvent) {
      if (e.key === "Escape" && !document.querySelector("dialog[open]"))
        close();
    }
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, [close]);
  const query = filter.trim().toLocaleLowerCase("vi");
  const visible = threads.filter(
    (t) =>
      !query ||
      t.title.toLowerCase().includes(query) ||
      t.turns.some(
        (turn) =>
          turn.question.toLowerCase().includes(query) ||
          turn.reply.toLowerCase().includes(query),
      ),
  );
  return (
    <>
      <div className="railShade" onClick={close} />
      <div
        ref={sidebar}
        tabIndex={-1}
        className="chatRail"
        role="navigation"
        aria-label="Lịch sử trò chuyện"
      >
        <div className="railHead">
          <span className="wordmark">LMS AI</span>
          <button
            onClick={close}
            aria-label="Thu gọn thanh bên"
            title="Thu gọn thanh bên"
          >
            <PanelLeftClose />
          </button>
        </div>
        <button
          className="createThread"
          disabled={busy}
          onClick={() => {
            search("");
            select();
          }}
        >
          <SquarePen />
          Cuộc trò chuyện mới
        </button>
        <div className="threadSearch">
          <Search />
          <input
            type="search"
            aria-label="Tìm cuộc trò chuyện"
            placeholder="Tìm cuộc trò chuyện"
            value={filter}
            onChange={(e) => search(e.target.value)}
          />
        </div>
        <div className="threadList">
          {!visible.length && (
            <div className="emptyThreads">
              {query
                ? "Không tìm thấy cuộc trò chuyện."
                : "Các câu bạn hỏi sẽ được lưu ở đây."}
            </div>
          )}
          {visible.map((thread, i) => {
            const group = groupTitle(thread.updated);
            return (
              <div key={thread.id}>
                {(!i || groupTitle(visible[i - 1].updated) !== group) && (
                  <div className="threadGroup">{group}</div>
                )}
                <div
                  className={
                    "threadRow" + (thread.id === active ? " selected" : "")
                  }
                >
                  <button
                    disabled={busy}
                    className="threadTitle"
                    aria-current={thread.id === active ? "page" : undefined}
                    title={thread.title}
                    onClick={() => select(thread)}
                  >
                    <span>{thread.title}</span>
                    <time dateTime={new Date(thread.updated).toISOString()}>
                      {when(thread.updated)}
                    </time>
                  </button>
                  <button
                    className="threadMore"
                    aria-label={"Tùy chọn " + thread.title}
                    disabled={busy}
                    onClick={() => {
                      choose(thread);
                      setAction("options");
                    }}
                  >
                    <Ellipsis />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
        {warning && (
          <div className="railWarning" role="alert">
            {warning}
          </div>
        )}
        {scenePicker}
        <div className="railFoot">
          <label className="railProfile" title="Đổi vai trò">
            <span className="profileAvatar" aria-hidden="true">
              {role?.startsWith("G")
                ? "GV"
                : role?.startsWith("Quản trị")
                  ? "QT"
                  : role?.[0]}
            </span>
            <span className="profileDetails">
              <strong>{role}</strong>
              <span>{school}</span>
            </span>
            <ChevronsUpDown />
            {roleSelect}
          </label>
          {settingsButton}
        </div>
      </div>
      <dialog
        className="threadDialog"
        ref={dialog}
        onClose={() => choose(undefined)}
        aria-label="Quản lý cuộc trò chuyện"
      >
        {target && (
          <>
            <div className="railHead">
              {action === "rename"
                ? "Đổi tên"
                : action === "delete"
                  ? "Xóa cuộc trò chuyện?"
                  : "Tùy chọn"}
              <button aria-label="Đóng" onClick={() => dialog.current?.close()}>
                <X />
              </button>
            </div>
            {action !== "rename" && (
              <div className="dialogTitle">{target.title}</div>
            )}
            {action === "options" ? (
              <>
                <button onClick={() => setAction("rename")}>
                  <Pencil />
                  Đổi tên
                </button>
                <button className="danger" onClick={() => setAction("delete")}>
                  <Trash2 />
                  Xóa
                </button>
              </>
            ) : (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  if (action === "rename") {
                    const value = title.current?.value.trim();
                    if (!value) return;
                    rename(target, value);
                  } else remove(target);
                  dialog.current?.close();
                }}
              >
                {action === "rename" && (
                  <input
                    aria-label="Tên cuộc trò chuyện"
                    required
                    maxLength={120}
                    ref={title}
                    defaultValue={target.title}
                  />
                )}
                <div className="dialogButtons">
                  <button type="button" onClick={() => dialog.current?.close()}>
                    Hủy
                  </button>
                  <button
                    className={action === "delete" ? "danger" : "confirm"}
                  >
                    {action === "delete" ? "Xóa vĩnh viễn" : "Lưu"}
                  </button>
                </div>
              </form>
            )}
          </>
        )}
      </dialog>
    </>
  );
}
