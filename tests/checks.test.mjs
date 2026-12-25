// node --test tests/checks.test.mjs
import assert from "node:assert/strict";
import test from "node:test";
import {
  checkComment,
  checkMarks,
  checkRow,
  hideNames,
  similarity,
} from "../frontend/src/comments/checks.ts";
import {
  notes,
  roster,
  sample,
  subjects,
} from "../frontend/src/comments/data.ts";

const texts = (list) => list.map((i) => i.text).join("|");
const name = (id) => roster[id - 1].name;

test("điểm và mức", () => {
  assert.match(texts(checkMarks("C", "9")), /Chưa hoàn thành/);
  assert.match(texts(checkMarks("T", "6,5")), /Hoàn thành tốt/);
  assert.match(texts(checkMarks("H", "4")), /Hoàn thành/);
  for (const [l, s] of [
    ["T", "9"],
    ["H", "5"],
    ["C", "4,5"],
    ["", "9"],
    ["T", ""],
    ["H", "10"],
  ])
    assert.deepEqual(checkMarks(l, s), []);
  for (const s of ["11", "-1", "abc", "7 điểm"])
    assert.equal(checkMarks("H", s)[0].field, "score");
});

test("nhận xét", () => {
  const check = (s, subject = "Tiếng Việt", others = []) =>
    texts(checkComment(s, subject, others));
  assert.match(check("con học tốt"), /Quá ngắn/);
  assert.match(
    check("Em biết phối màu hài hòa, bài vẽ rất sáng tạo."),
    /Mĩ thuật/,
  );
  assert.match(
    check("Em đọc tốt. Con cần viết đều nét hơn khi làm bài."),
    /Lẫn cách gọi/,
  );
  assert.equal(
    check("Em viết con chữ đều nét, trình bày sạch đẹp hơn trước."),
    "",
  );
  assert.match(check("Em còn lười đọc bài và chưa viết đủ câu ở lớp."), /nặng/);
  assert.equal(
    check(
      "Em tự tin hỏi đáp và hào hứng với các bài hát tiếng Anh.",
      "Tiếng Anh",
    ),
    "",
  );
  assert.equal(
    check("Con đọc bài như đang kể chuyện, có nguồn cảm xúc riêng."),
    "",
  );
  const twin = "Em đọc to, rõ ràng và hiểu nội dung bài đọc.";
  assert.match(
    check(twin.replace("Em", "Con"), "Tiếng Việt", [{ name: "A", text: twin }]),
    /Gần giống/,
  );
  assert.ok(
    similarity(twin, "Em viết chữ đều nét, trình bày bài sạch đẹp.") < 0.2,
  );
});

test("che tên", () => {
  const names = roster.map((r) => r.name);
  assert.equal(
    hideNames("Lê Minh Đức hay giúp Hà, Bảo Trâm cũng quý Minh", names),
    "em hay giúp em, em cũng quý em",
  );
  assert.equal(
    hideNames("Bạn Hà ngoan, em Minh chăm, LÊ MINH ĐỨC tốt", names),
    "Bạn ngoan, em chăm, em tốt",
  );
  assert.equal(
    hideNames("thích đọc về Hà Nội và bình minh", names),
    "thích đọc về Hà Nội và bình minh",
  );
});

test("dữ liệu mẫu có đúng các lỗi muốn trình bày", () => {
  const book = sample();
  const issues = (s) =>
    book[s].flatMap((r) =>
      checkRow(r, s, book[s], name).map((i) => r.id + " " + i.text),
    );
  assert.deepEqual(issues("Tiếng Việt"), [
    "4 Gần giống nhận xét của Vũ Thảo Linh",
    "6 9 điểm nhưng mức Chưa hoàn thành",
    "6 Gần giống nhận xét của Phạm Ngọc Hà",
    "7 Quá ngắn, phụ huynh khó hiểu",
    "8 Nội dung giống môn Mĩ thuật, có thể dán nhầm",
  ]);
  assert.equal(issues("Toán").length, 4);
  assert.equal(issues("Tiếng Anh").length, 2);
  for (const s of subjects) {
    assert.equal(book[s].length, 12);
    assert.ok(
      book[s].every((r) =>
        [...r.strengths, ...r.needs].every(
          (x) =>
            x && (notes[s].strengths.includes(x) || notes[s].needs.includes(x)),
        ),
      ),
    );
  }
});
