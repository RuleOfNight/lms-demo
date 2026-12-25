"""Local hybrid retrieval over the authorized catalog only."""

import re
import unicodedata
from collections import Counter
from math import log, sqrt

from backend import policy as p

PERF = "query_" + p.P
SIGNALS = {
    PERF: r"toan|van(?! minh)|tieng anh|vat ly|hoa hoc|sinh hoc|lich su|dia ly|dtb|trung binh|hoc luc|hoc tap|mon|diem so|diem thi",
    "query_" + p.B: r"van minh|hanh kiem|ren luyen|hanh vi|ne nep",
    "query_"
    + p.A: r"nghi|vang|muon|di tre|di hoc tre|chuyen can|diem danh|cup tiet|tron hoc",
    "query_" + p.F: r"nhan xet|phan hoi|loi phe|gop y|danh gia cua giao vien",
}
SYNONYMS = {
    PERF: "bảng điểm điểm kiểm tra xếp hạng đội sổ học sinh tên danh sách sĩ số tên họ tên trùng tên",
    "query_" + p.B: "kỷ luật đạo đức vi phạm nội quy ngoan",
    "query_" + p.A: "vắng mặt bỏ tiết tới trễ không đi học có mặt học đầy đủ",
    "query_" + p.F: "thầy cô nhận định bình luận giáo viên ghi chú ý kiến",
}


def normalize(text):
    plain = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    words = re.findall(
        "[a-z]+", "".join(c for c in plain if not unicodedata.combining(c))
    )
    # Two spellings of the same word: kì and kỳ, lí and lý.
    return " ".join({"ki": "ky", "li": "ly"}.get(w, w) for w in words)


def features(text):
    words = normalize(text).split()
    return Counter(words + [" ".join(pair) for pair in zip(words, words[1:])])


def similarity(prompt, tools):
    # Sparse TF-IDF vectors. Ignore features common to the entire catalog.
    docs = {
        name: features(
            " ".join([tool["description"], SYNONYMS.get(name, ""), *tool["examples"]])
        )
        for name, tool in tools.items()
    }
    df = Counter(word for doc in docs.values() for word in doc)

    def vector(counts):
        weights = {
            w: (1 + log(n)) * log(len(docs) / df[w])
            for w, n in counts.items()
            if w in df
        }
        norm = sqrt(sum(x * x for x in weights.values())) or 1
        return {w: x / norm for w, x in weights.items()}

    query = vector(features(prompt))
    return {
        name: round(sum(query.get(w, 0) * x for w, x in vector(doc).items()), 5)
        for name, doc in docs.items()
    }


def hybrid(prompt, tools):
    text = normalize(re.sub(r"\bvẫn\b", " ", prompt, flags=re.I))
    hits = [
        k
        for k in tools
        if k in SIGNALS and re.search(r"\b(?:" + SIGNALS[k] + r")\b", text)
    ]
    scores = similarity(prompt, tools)
    ranking = sorted(tools, key=scores.get, reverse=True)
    if len(tools) <= 1:
        chosen, method = ranking, "Phạm vi quyền"
    elif len(hits) > 1 and PERF in tools:
        chosen, method = [PERF], "Kết hợp nhiều nhóm dữ liệu"
    elif hits:
        chosen, method = hits, "Từ khóa nghiệp vụ"
    elif PERF in tools and re.search(r"\bdiem\b", text):
        # A bare “điểm” means marks. Conduct is always named.
        chosen, method = [PERF], "Từ khóa nghiệp vụ"
    elif scores[ranking[0]] >= 0.10:
        chosen = [k for k in ranking[:2] if scores[k] >= scores[ranking[0]] * 0.6]
        method = "Độ tương đồng TF-IDF"
    else:
        chosen, method = ranking, "Chưa rõ ý định, giữ tất cả"
    return dict(retrieved=chosen, method=method, scores=scores, matched=hits)
