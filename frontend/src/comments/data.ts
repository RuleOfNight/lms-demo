export const subjects = ["Tiếng Việt", "Toán", "Tiếng Anh"] as const;
export type Subject = (typeof subjects)[number];
export type Level = "" | "T" | "H" | "C";
export const levels: Record<Exclude<Level, "">, string> = {
  T: "Hoàn thành tốt",
  H: "Hoàn thành",
  C: "Chưa hoàn thành",
};
export type Row = {
  id: number;
  level: Level;
  score: string;
  strengths: string[];
  needs: string[];
  extra: string;
  comment: string;
};

// Tên và mã học sinh đều bịa, không lấy từ trường nào.
export const roster = [
  "Nguyễn Gia Bảo",
  "Trần Khánh Chi",
  "Lê Minh Đức",
  "Phạm Ngọc Hà",
  "Hoàng Tuấn Kiệt",
  "Vũ Thảo Linh",
  "Đỗ Quang Minh",
  "Bùi Thanh Ngân",
  "Đặng Hữu Phúc",
  "Phan Bảo Trâm",
  "Ngô Anh Tú",
  "Dương Hải Yến",
].map((name, i) => ({
  id: i + 1,
  name,
  code: "DEMO-3A-" + String(i + 1).padStart(2, "0"),
}));

export const notes: Record<Subject, { strengths: string[]; needs: string[] }> =
  {
    "Tiếng Việt": {
      strengths: [
        "Đọc to, rõ ràng",
        "Đọc trôi chảy, ngắt nghỉ đúng",
        "Hiểu nội dung bài đọc",
        "Chữ viết đều, sạch đẹp",
        "Kể chuyện có cảm xúc",
        "Hay phát biểu xây dựng bài",
      ],
      needs: [
        "Rèn chữ viết đều nét hơn",
        "Soát lỗi chính tả trước khi nộp bài",
        "Viết câu đủ ý, có dấu câu",
        "Đọc to hơn trước lớp",
      ],
    },
    Toán: {
      strengths: [
        "Thuộc bảng nhân, chia",
        "Đặt tính và tính cẩn thận",
        "Giải được bài toán có lời văn",
        "Nhận biết tốt các hình đã học",
        "Trình bày bài sạch sẽ",
        "Biết giải thích cách làm",
      ],
      needs: [
        "Ôn lại bảng nhân, chia",
        "Đọc kỹ đề trước khi làm",
        "Kiểm tra lại kết quả phép tính",
        "Luyện thêm bài toán có lời văn",
      ],
    },
    "Tiếng Anh": {
      strengths: [
        "Phát âm rõ ràng",
        "Nhớ từ vựng theo chủ đề",
        "Nghe và làm theo hướng dẫn tốt",
        "Tự tin hỏi đáp với bạn",
        "Tích cực tham gia trò chơi, bài hát",
      ],
      needs: [
        "Ôn từ vựng ở nhà mỗi ngày",
        "Nói câu đầy đủ hơn",
        "Luyện viết đúng chính tả từ mới",
        "Mạnh dạn nói trước lớp",
      ],
    },
  };

type Seed = [Level, string, number[], number[], string, string?];
const seeds: Record<Subject, Seed[]> = {
  "Tiếng Việt": [
    [
      "T",
      "9",
      [0, 4],
      [],
      "Em đọc to, rõ ràng và biết thể hiện cảm xúc khi kể chuyện. Em nên đọc thêm truyện ngắn để có nhiều vốn từ hơn.",
    ],
    ["T", "9", [3, 2], [], ""],
    ["H", "7", [2], [0, 1], ""],
    [
      "T",
      "10",
      [1, 3, 5],
      [],
      "Em có tiến bộ trong kỹ năng đọc và viết, mạnh dạn phát biểu ý kiến trên lớp.",
    ],
    ["H", "6", [5], [2], "", "hay giúp bạn cùng bàn sửa lỗi chính tả"],
    [
      "C",
      "9",
      [1],
      [1],
      "Em có tiến bộ trong kỹ năng đọc và viết, mạnh dạn phát biểu ý kiến trên lớp.",
    ],
    ["H", "7", [0], [0], "con học tốt"],
    [
      "T",
      "9",
      [2, 4],
      [],
      "Em biết phối màu hài hòa, bài vẽ sáng tạo. Em cần tỉ mỉ hơn khi hoàn thiện sản phẩm.",
    ],
    ["C", "4", [], [2, 3], ""],
    ["H", "8", [3], [3], ""],
    ["H", "7", [], [], ""],
    ["T", "9", [], [], ""],
  ],
  Toán: [
    ["T", "10", [0, 2, 5], [], ""],
    ["H", "8", [1, 4], [1], ""],
    [
      "H",
      "6",
      [3],
      [0, 2],
      "Em nhận biết đúng các hình đã học. Em nên ôn bảng nhân mỗi tối và kiểm tra lại kết quả trước khi nộp bài.",
    ],
    ["T", "9", [1, 2], [], ""],
    [
      "H",
      "4",
      [3],
      [3],
      "Em nhận biết được các hình đã học. Em cần luyện thêm bài toán có lời văn cùng thầy cô.",
    ],
    [
      "T",
      "9",
      [0, 1],
      [],
      "Em thuộc bảng nhân, chia và đặt tính rất cẩn thận.",
    ],
    ["H", "7", [4], [2], ""],
    [
      "H",
      "7",
      [1],
      [3],
      "Em đặt tính đúng. Con cần đọc kỹ đề toán có lời văn trước khi làm bài.",
    ],
    ["C", "3", [4], [0], ""],
    [
      "T",
      "9",
      [0, 5],
      [],
      "Em thuộc bảng nhân, chia và đặt tính rất cẩn thận.",
    ],
    ["H", "8", [2], [1], ""],
    ["H", "6", [], [], ""],
  ],
  "Tiếng Anh": [
    ["H", "8", [0, 3], [1], ""],
    [
      "T",
      "10",
      [0, 1, 3],
      [],
      "Em phát âm rõ ràng, nhớ nhiều từ vựng và tự tin hỏi đáp với bạn.",
    ],
    ["H", "6", [4], [0, 3], ""],
    ["T", "9", [2, 1], [], ""],
    ["H", "7", [4], [2], "ok"],
    ["H", "7", [2], [3], ""],
    [
      "T",
      "5",
      [3, 4],
      [],
      "Em tự tin hỏi đáp với bạn và hào hứng tham gia các bài hát tiếng Anh.",
    ],
    ["H", "8", [1], [1], ""],
    ["C", "4", [4], [0], ""],
    ["T", "9", [0, 2], [], ""],
    ["H", "", [2], [2], ""],
    ["", "", [], [], ""],
  ],
};

export type Book = Record<Subject, Row[]>;
export const sample = (): Book =>
  Object.fromEntries(
    subjects.map((subject) => [
      subject,
      seeds[subject].map(([level, score, good, need, comment, extra], i) => ({
        id: i + 1,
        level,
        score,
        strengths: good.map((k) => notes[subject].strengths[k]),
        needs: need.map((k) => notes[subject].needs[k]),
        extra: extra ?? "",
        comment,
      })),
    ]),
  ) as Book;
