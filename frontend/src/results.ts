import type { TableData } from "./ChatTable";

export const labels: Record<string, string> = {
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
export type Row = Record<string, string | number | null>;
export type DisplayQuery = {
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
// Values that explain a filtered list, in the same order as the rows.
export type Details = {
  columns: { field: string; subject: string | null }[];
  values: Row[string][][];
  codes?: string[];
};
export type Catalog = Record<string, Record<string, { description: string }>>;

export const format = (x: Row[string], field?: string) =>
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

// Analyses arrive with a finished table. Lookups are described from their rows.
export function summarize(
  data: {
    rows?: Row[];
    details?: Details;
    table?: TableData | null;
    operation?: string;
  },
  query: DisplayQuery | undefined,
  classes: string[],
  catalog: Catalog,
) {
  if (data.operation)
    return { operation: data.operation, table: data.table ?? undefined };
  return data.rows && query
    ? describeResult(data.rows, query, classes, catalog, data.details)
    : undefined;
}

// Turns raw rows into the table and step labels shown in a chat reply.
function describeResult(
  items: Row[],
  query: DisplayQuery,
  classes: string[],
  catalog: Catalog,
  details?: Details,
): { operation: string; table?: TableData } {
  const room = query.class_name || (classes.length === 1 ? classes[0] : null);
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
  const period = term ? `Học kỳ ${term} · ${year}–${+year + 1}` : "Học kỳ này";
  const metric = (key: string) => (key === "value" ? query.metric : key);
  const heading = (key: string, subject = query.subject) => {
    if (key === "subject_average")
      return subject ? "Điểm " + labels[subject] : "Điểm";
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
  if (!items.length) return { operation };
  const columns = fields.map((key) => ({
    name: key === "value" ? (single ? "Kết quả" : aggregate()) : heading(key),
    numeric: !["student_name", "class_name", "subject"].includes(key),
  }));
  // The code goes next to the name, where it tells namesakes apart.
  const codeAt = details?.codes ? fields.indexOf("student_name") + 1 : 0;
  if (codeAt) columns.splice(codeAt, 0, { name: "Mã HS", numeric: false });
  for (const { field, subject } of details?.columns ?? [])
    columns.push({ name: heading(field, subject ?? undefined), numeric: true });
  const cell = (value: Row[string], field?: string) => {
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
    const low = max === 10 && percent !== undefined && Number(value) < 5;
    return { text: format(value, field), percent, low };
  };
  if (single) columns.unshift({ name: "Chỉ số", numeric: false });
  return {
    operation,
    table: {
      title: scope + " · " + period,
      columns,
      rows: items.map((row, i) => {
        const cells: TableData["rows"][number] = fields.map((key) =>
          cell(row[key], metric(key)),
        );
        if (codeAt) cells.splice(codeAt, 0, { text: details!.codes![i] });
        details?.columns.forEach(({ field }, j) =>
          cells.push(cell(details.values[i][j], field)),
        );
        return single ? [{ text: aggregate() }, ...cells] : cells;
      }),
    },
  };
}
