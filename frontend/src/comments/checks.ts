import type { Level, Row, Subject } from "./data";

export type Issue = { field: "level" | "score" | "comment"; text: string };

// Mốc tham khảo cho bản demo. Trường cần xác nhận trước khi dùng thật.
export const GOOD_FROM = 7;
export const PASS_FROM = 5;

const topics: Record<string, RegExp> = {
  "Tiếng Việt":
    /đọc|viết|chính tả|kể chuyện|câu văn|đoạn văn|bài văn|từ ngữ|dấu câu/i,
  Toán: /phép (tính|cộng|trừ|nhân|chia)|bảng nhân|đặt tính|tính toán|có lời văn|đếm hình|hình đã học|giải toán/i,
  "Tiếng Anh": /tiếng anh|từ vựng|phát âm|mẫu câu/i,
  "Mĩ thuật": /bài vẽ|nét vẽ|phối màu|tô màu|tạo hình/i,
  "Thể dục": /thể lực|thể dục|chạy bền|động tác/i,
  "Âm nhạc": /giai điệu|bài hát|tiết tấu|hát đúng/i,
};
const harsh =
  /(?<!\p{L})(lười|lười biếng|dốt|chậm chạp|ngu|kém cỏi|vô ý thức|hư|hỗn)(?!\p{L})/iu;

const squash = (s: string) =>
  s
    .toLowerCase()
    .replace(/[^\p{L}\s]/gu, " ")
    .replace(/(?<!\p{L})(em|con)(?!\p{L})/gu, " ")
    .trim()
    .split(/\s+/)
    .filter(Boolean);

export function similarity(a: string, b: string) {
  const pairs = (s: string) => {
    const w = squash(s);
    return new Set(w.slice(1).map((x, i) => w[i] + " " + x));
  };
  const x = pairs(a),
    y = pairs(b);
  if (!x.size || !y.size) return 0;
  let both = 0;
  for (const p of x) if (y.has(p)) both++;
  return both / (x.size + y.size - both);
}

export function parseScore(s: string) {
  const text = s.trim().replace(",", ".");
  if (!/^\d+(\.\d+)?$/.test(text)) return null;
  const n = Number(text);
  return n <= 10 ? n : null;
}

export function checkMarks(level: Level, score: string): Issue[] {
  if (!score.trim()) return [];
  const n = parseScore(score);
  if (n === null) return [{ field: "score", text: "Điểm từ 0 đến 10" }];
  if (level === "C" && n >= PASS_FROM)
    return [
      { field: "level", text: `${score} điểm nhưng mức Chưa hoàn thành` },
    ];
  if (level === "T" && n < GOOD_FROM)
    return [{ field: "level", text: `${score} điểm nhưng mức Hoàn thành tốt` }];
  if (level === "H" && n < PASS_FROM)
    return [{ field: "level", text: `${score} điểm nhưng mức Hoàn thành` }];
  return [];
}

/** others: nhận xét của các bạn cùng lớp, cùng môn. */
export function checkComment(
  text: string,
  subject: Subject,
  others: { name: string; text: string }[],
): Issue[] {
  const s = text.trim();
  if (!s) return [];
  const found: string[] = [];
  if (squash(s).length < 5) found.push("Quá ngắn, phụ huynh khó hiểu");
  const twin = others.find((o) => similarity(o.text, s) >= 0.8);
  if (twin) found.push(`Gần giống nhận xét của ${twin.name}`);
  if (!topics[subject].test(s)) {
    const other = Object.keys(topics).find((k) => topics[k].test(s));
    if (other) found.push(`Nội dung giống môn ${other}, có thể dán nhầm`);
  }
  if (
    /(?<!\p{L})em(?!\p{L})/iu.test(s) &&
    /(?<!\p{L})con(?!\p{L})(?! (chữ|số|vật|đường|người|dấu))/iu.test(s)
  )
    found.push("Lẫn cách gọi “em” và “con”");
  if (harsh.test(s)) found.push("Từ ngữ nặng, nên viết theo hướng khích lệ");
  return found.map((text) => ({ field: "comment", text }));
}

export function checkRow(
  row: Row,
  subject: Subject,
  rows: Row[],
  nameOf: (id: number) => string,
) {
  const others = rows
    .filter((r) => r.id !== row.id && r.comment.trim())
    .map((r) => ({ name: nameOf(r.id), text: r.comment }));
  return [
    ...checkMarks(row.level, row.score),
    ...checkComment(row.comment, subject, others),
  ];
}

/** Bỏ tên học sinh khỏi phần ghi thêm trước khi gửi cho AI. */
export function hideNames(text: string, names: string[]) {
  let out = text.normalize("NFC");
  for (const name of names)
    out = out.replaceAll(name, "em").replaceAll(name.toUpperCase(), "em");
  // “Bạn Hà”, “em Minh”: the first word may be a capital at the start.
  for (const name of names)
    out = out.replace(
      new RegExp(
        `(?<!\\p{L})([Bb]ạn|[Ee]m) (?:\\p{Lu}\\p{L}* )?${name.split(" ").at(-1)}(?!\\p{L}| \\p{Lu})`,
        "gu",
      ),
      "$1",
    );
  for (const name of names) {
    const words = name.split(" ");
    for (const part of [words.slice(-2).join(" "), words[words.length - 1]])
      out = out.replace(
        new RegExp(
          `(?<!\\p{L}|\\p{Lu}\\p{L}* )${part}(?!\\p{L}| \\p{Lu})`,
          "gu",
        ),
        "em",
      );
  }
  return out;
}
