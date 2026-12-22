import { useState } from "react";
import {
  Database,
  ScanLine,
  ShieldCheck,
  Play,
  Check,
  Upload,
  Search,
  ArrowRight,
  Table2,
} from "lucide-react";
import "./studio.css";
type Table = {
  columns: Record<string, string>;
  link: string;
  metrics: string[];
  reason: string;
};
type Draft = {
  dataset: string;
  title: string;
  keywords: string;
  fields: Record<string, [string, string]>;
};
type Entry = Draft & {
  source: string;
  revision: string;
  live: boolean;
  readers: string[];
  valid: boolean;
};
type Catalog = {
  tables: Record<string, Table>;
  datasets: Entry[];
  readers: Record<string, string>;
  suggestions: Record<string, Draft>;
};
type Row = { col: string; key: string; label: string; on: boolean };

async function api(user: string, path: string, body?: unknown) {
  const r = await fetch(
    "/api/studio/" + path + "?user=" + encodeURIComponent(user),
    body
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }
      : {},
  );
  const data = await r.json();
  if (!r.ok)
    throw Error(
      typeof data.detail === "string"
        ? data.detail
        : "Kiểm tra tên kỹ thuật, dùng chữ thường không dấu, số và dấu gạch dưới.",
    );
  return data;
}

export default function Studio({
  user,
  demo,
}: {
  user: string;
  demo: (user: string, dataset: string) => void;
}) {
  const [catalog, set] = useState<Catalog>(),
    [source, choose] = useState(""),
    [search, filter] = useState(""),
    [busy, wait] = useState(false),
    [error, warn] = useState("");
  const [dataset, name] = useState(""),
    [title, label] = useState(""),
    [keywords, tags] = useState(""),
    [readers, grant] = useState<string[]>([]),
    [rows, edit] = useState<Row[]>([]),
    [dirty, change] = useState(false);
  const table = catalog?.tables[source],
    entry = catalog?.datasets.find((i) => i.source === source),
    live = entry?.live,
    approved = entry?.valid && !dirty,
    tables = Object.entries(catalog?.tables || {}).sort(
      (a, b) => Number(!!a[1].reason) - Number(!!b[1].reason),
    );
  function select(c: Catalog, s: string) {
    choose(s);
    change(false);
    warn("");
    const i = c.datasets.find((x) => x.source === s),
      d = i || c.suggestions[s];
    name(d?.dataset || "");
    label(d?.title || "");
    tags(d?.keywords || "");
    grant(i?.readers || [user]);
    const fields = Object.entries(d?.fields || {});
    edit(
      c.tables[s]?.metrics.map((col) => {
        const pair = fields.find(([, v]) => v[0] === col);
        return {
          col,
          key: pair?.[0] || "",
          label: pair?.[1][1] || "",
          on: !!pair,
        };
      }) || [],
    );
  }
  async function act(action = "scan") {
    wait(true);
    warn("");
    try {
      if (action === "approve")
        await api(user, action, {
          source,
          dataset,
          title,
          keywords,
          readers,
          fields: Object.fromEntries(
            rows.filter((r) => r.on).map((r) => [r.key, [r.col, r.label]]),
          ),
        });
      else if (action !== "scan" && entry)
        await api(
          user,
          entry.dataset + "/" + entry.revision + "/" + action,
          {},
        );
      const c: Catalog = await api(user, "scan");
      set(c);
      filter("");
      select(
        c,
        c.tables[source]
          ? source
          : Object.keys(c.tables).find((k) => !c.tables[k].reason) ||
              Object.keys(c.tables)[0],
      );
    } catch (e) {
      warn((e as Error).message);
    } finally {
      wait(false);
    }
  }
  const picked = rows.filter((r) => r.on);
  const valid =
    dataset &&
    keywords.trim() &&
    title.trim() &&
    readers.length &&
    picked.length &&
    picked.every((r) => r.key && r.label.trim()) &&
    new Set(picked.map((r) => r.key)).size === picked.length;
  return (
    <div className="studio">
      <div className="studioTitle">
        <div>
          <small>ADMIN · MÔ PHỎNG</small>
          <h1>Quản lý dataset</h1>
        </div>
        <button disabled={busy} className="primary" onClick={() => act()}>
          <ScanLine />
          {busy ? "Đang xử lý…" : catalog ? "Quét lại" : "Scan database"}
        </button>
      </div>
      <div className="steps">
        {["Quét SQLite", "Duyệt mapping", "Publish dataset"].map((x, i) => (
          <div
            key={x}
            className={i <= (!catalog ? 0 : approved ? 2 : 1) ? "reached" : ""}
          >
            <b>
              {(i === 0 ? catalog : i === 1 ? approved : live) ? (
                <Check />
              ) : (
                i + 1
              )}
            </b>
            {x}
          </div>
        ))}
      </div>
      {error && <div role="alert">{error}</div>}
      {!catalog ? (
        <section className="intro">
          <Database />
          <h2>Khám phá dữ liệu LMS</h2>
          <p>
            Quét cấu trúc demo.db để tìm bảng mới có thể liên kết với học sinh
            theo học kỳ.
          </p>
          <small>
            Chỉ đọc metadata cục bộ. Không gửi cấu trúc bảng tới AI.
          </small>
        </section>
      ) : (
        <div className="workspace">
          <section className="sources">
            <h3>
              <Database />
              Bảng dữ liệu <em>{tables.length}</em>
            </h3>
            <small>
              {tables.filter(([, t]) => !t.reason).length} đủ điều kiện ·{" "}
              {catalog.datasets.filter((i) => i.live && i.valid).length} đã
              publish
            </small>
            <div className="search">
              <Search />
              <input
                placeholder="Tìm bảng…"
                aria-label="Tìm bảng"
                value={search}
                onChange={(e) => filter(e.target.value)}
              />
            </div>
            {tables
              .filter(([k]) => k.includes(search.toLowerCase()))
              .map(([k, t]) => (
                <button
                  key={k}
                  disabled={busy}
                  className={source === k ? "active" : ""}
                  onClick={() => select(catalog, k)}
                >
                  <Table2 />
                  <div>
                    {k}
                    <small>
                      {t.reason ||
                        (catalog.datasets.some((i) => i.source === k && i.live)
                          ? "Đã publish"
                          : "Có thể ánh xạ")}
                    </small>
                  </div>
                </button>
              ))}
          </section>
          {table && (
            <article>
              <section>
                <h3>
                  <Table2 />
                  {source}
                  <span className="spacer" />
                  <em>
                    {live ? "Đã publish" : approved ? "Đã duyệt" : "Chưa duyệt"}
                  </em>
                </h3>
                {table.reason ? (
                  <>
                    <p>{table.reason}</p>
                    {Object.entries(table.columns).map(([k, t]) => (
                      <code key={k}>
                        {k} · {t}
                      </code>
                    ))}
                  </>
                ) : (
                  <>
                    <p className="join">
                      {table.link}
                      <ArrowRight /> enrollments.id · Tối đa 1 dòng mỗi lượt ghi
                      danh
                    </p>
                    {entry && !entry.valid && (
                      <div role="alert">
                        Cấu trúc đã đổi. Dataset bị chặn, cần duyệt lại.
                      </div>
                    )}
                    <fieldset
                      disabled={busy || live}
                      onChange={() => change(true)}
                    >
                      <div className="twocol">
                        <label>
                          Mã dataset
                          <input
                            disabled={!!entry}
                            value={dataset}
                            onChange={(e) => name(e.target.value)}
                          />
                        </label>
                        <label>
                          Tên nghiệp vụ
                          <input
                            value={title}
                            onChange={(e) => label(e.target.value)}
                          />
                        </label>
                      </div>
                      <label>
                        Từ khóa định tuyến, cách nhau bằng dấu phẩy
                        <input
                          value={keywords}
                          onChange={(e) => tags(e.target.value)}
                        />
                      </label>
                      <h4>
                        Mapping chỉ số{" "}
                        <em>
                          {picked.length}/{rows.length}
                        </em>
                      </h4>
                      <small>
                        {catalog.suggestions[source] && !entry
                          ? "Gợi ý từ từ điển nghiệp vụ. "
                          : ""}
                        Chọn cột, đặt mã và nhãn cho AI. Tên học sinh và lớp có
                        sẵn.
                      </small>
                      <div className="mapping">
                        <b>Cột SQLite</b>
                        <b>Mã trường</b>
                        <b>Nhãn nghiệp vụ</b>
                        {rows.map((r, i) => {
                          const update = (patch: Partial<Row>) =>
                            edit(
                              rows.map((v, j) =>
                                i === j ? { ...v, ...patch } : v,
                              ),
                            );
                          return (
                            <div key={r.col}>
                              <label>
                                <input
                                  type="checkbox"
                                  checked={r.on}
                                  onChange={(e) =>
                                    update({ on: e.target.checked })
                                  }
                                />
                                {r.col}
                              </label>
                              <input
                                aria-label={"Mã " + r.col}
                                disabled={!r.on}
                                value={r.key}
                                onChange={(e) =>
                                  update({ key: e.target.value })
                                }
                              />
                              <input
                                aria-label={"Nhãn " + r.col}
                                disabled={!r.on}
                                value={r.label}
                                onChange={(e) =>
                                  update({ label: e.target.value })
                                }
                              />
                            </div>
                          );
                        })}
                      </div>
                      <h4>Quyền đọc</h4>
                      <div className="grants">
                        {Object.entries(catalog.readers).map(([k, v]) => (
                          <label key={k}>
                            <input
                              type="checkbox"
                              checked={readers.includes(k)}
                              onChange={(e) =>
                                grant(
                                  e.target.checked
                                    ? [...readers, k]
                                    : readers.filter((x) => x !== k),
                                )
                              }
                            />
                            {v}
                          </label>
                        ))}
                      </div>
                    </fieldset>
                    <footer>
                      <small>
                        <ShieldCheck />
                        Giữ giới hạn trường, lớp và kỳ học
                      </small>
                      <span className="spacer" />
                      {live ? (
                        <button disabled={busy} onClick={() => act("withdraw")}>
                          Thu hồi
                        </button>
                      ) : (
                        <>
                          <button
                            disabled={busy || !valid || approved}
                            className={approved ? "" : "primary"}
                            onClick={() => act("approve")}
                          >
                            <ShieldCheck />
                            {approved ? "Đã duyệt" : "Duyệt mapping"}
                          </button>
                          <button
                            disabled={busy || !approved}
                            className={approved ? "primary" : ""}
                            onClick={() => act("publish")}
                          >
                            <Upload />
                            Publish dataset
                          </button>
                        </>
                      )}
                    </footer>
                  </>
                )}
              </section>
              {live && entry.valid && (
                <section className="published">
                  <div>
                    <h3>
                      <Check />
                      query_{dataset}
                    </h3>
                    <p>
                      Đã cấp quyền cho {readers.length} tài khoản · Phiên bản{" "}
                      {entry.revision.slice(0, 8)}
                    </p>
                  </div>
                  <button
                    className="primary"
                    disabled={busy}
                    onClick={() =>
                      demo(
                        readers.includes("home1") ? "home1" : readers[0],
                        dataset,
                      )
                    }
                  >
                    <Play />
                    Mở chat
                  </button>
                </section>
              )}
            </article>
          )}
        </div>
      )}
    </div>
  );
}
