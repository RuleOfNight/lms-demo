import json
import re
import time

import pytest

from backend import app as main
from backend import names
from backend import policy as p
from backend.llm import optimized, providers
from tests.test_insight import ask, seeded  # noqa: F401

ROLL = """select s.id, s.name, r.name from students s
    join enrollments e on e.student=s.id join classes r on r.id=e.room
    where r.school=1 and e.term={term} order by s.id"""


def roll(conn, given, term=4, rooms=("10A1",)):
    return [
        (i, name)
        for i, name, room in conn.execute(ROLL.format(term=term))
        if room in rooms and name.split()[-1] == given
    ]


def shown(data):
    return [r[p.NAME] for r in data["rows"]]


@pytest.fixture(autouse=True)
def no_model(monkeypatch):
    def refuse(*_):
        raise AssertionError("The model must not be called.")

    monkeypatch.setattr(main.model, "remote", refuse)


@pytest.fixture
def pupils(monkeypatch):
    def use(*full):
        monkeypatch.setattr(names, "roster", lambda *_: list(full))

    return use


def understood(prompt, user="home1"):
    return names.match(prompt, main.identity(user), [])


def test_count_and_list(seeded):  # noqa: F811
    expected = [name for _, name in roll(seeded, "Lan")]
    assert len(expected) > 1
    for prompt in (
        "lớp tôi có mấy bạn tên Lan",
        "Lớp tôi có bao nhiêu học sinh tên Lan?",
        "Liệt kê học sinh tên lan",
        "co may ban ten lan",
    ):
        data = ask(prompt, provider="openai")
        assert shown(data) == expected
        assert f"có {len(expected)} học sinh tên Lan" in data["answer"]


def test_one_figure_of_every_match(seeded):  # noqa: F811
    marks = dict(
        seeded.execute(
            """select e.student, g.score from enrollments e
            join student_subject_results g on g.enrollment=e.id
            where e.room=1 and e.term=4 and g.subject=1"""
        )
    )
    expected = [marks[i] for i, _ in roll(seeded, "Lan")]
    for prompt in ("bạn Lan điểm Toán bao nhiêu", "Lan được mấy điểm Toán?"):
        data = ask(prompt, provider="openai")
        assert [r[p.GRADE] for r in data["rows"]] == expected


def test_same_full_name_is_told_apart(seeded):  # noqa: F811
    codes = [f"HS{i:04d}" for i, n in roll(seeded, "An") if n == "Nguyễn Minh An"]
    data = ask("điểm của Nguyễn Minh An", provider="openai")
    assert data["details"]["codes"] == codes and len(codes) == 2
    assert all(c in data["answer"] for c in codes)
    assert "điểm trung bình chung" in data["answer"]
    assert "_student" not in data["rows"][0]
    # The usual follow-up works on this list.
    second = ask("Bạn thứ 2 nghỉ mấy buổi?", context=data["context"])
    assert shown(second) == ["Nguyễn Minh An"]


def test_only_allowed_classes(seeded):  # noqa: F811
    three = ("10A1", "10A2", "10A3")
    data = ask("bạn Lan điểm Toán bao nhiêu", "math", provider="openai")
    assert len(data["rows"]) == len(roll(seeded, "Lan", rooms=three))
    assert {r[p.CLASS] for r in data["rows"]} <= set(three)
    one = ask("lớp 10A2 có mấy bạn tên An", "math", provider="openai")
    assert len(one["rows"]) == len(roll(seeded, "An", rooms=("10A2",)))
    ask("bạn Lan lớp 10A2 điểm Toán bao nhiêu", status=403)
    ask("bạn Lan nghỉ mấy buổi", "math", status=403)
    ask("điểm Tiếng Anh của bạn Lan", "math", status=403)
    ask("điểm Toán của bạn Lan 2024-1", status=403)


def test_a_name_from_another_class_is_not_revealed(seeded):  # noqa: F811
    here = {n for _, n in seeded.execute("select 1, name from students where id<=40")}
    other = next(
        n
        for _, n, room in seeded.execute(ROLL.format(term=4))
        if room == "10A5" and n not in here
    )
    data = ask(f"điểm Toán của {other}", provider="openai")
    assert data["rows"] == [] and "không có học sinh nào tên" in data["answer"]


def test_earlier_term(seeded):  # noqa: F811
    data = ask("bạn Lan nghỉ mấy buổi kỳ trước", provider="openai")
    assert shown(data) == [n for _, n in roll(seeded, "Lan", term=3)]
    assert data["answer"].startswith("Học kỳ 1 năm học 2025–2026")


def test_nobody_has_the_name():
    for prompt in ("bạn Tèo điểm Toán bao nhiêu", "có bạn nào tên tèo không"):
        data = ask(prompt, provider="openai")
        assert data["rows"] == []
        assert "lớp 10A1 không có học sinh nào tên Tèo" in data["answer"]


def test_steps_do_not_tell_names_from_the_result():
    data = ask("bạn Lan điểm Toán bao nhiêu", provider="openai")
    told = json.dumps(data["trace"], ensure_ascii=False)
    assert "Học sinh tên Lan, điểm Toán" in told
    assert not any(name in told for name in shown(data))


def test_other_requests_about_a_name_are_explained():
    for prompt in (
        "bạn Lan học thế nào",
        "điểm Toán và Văn của bạn Lan",
        "bạn Lan có trên 5 điểm Toán không",
        "điểm Toán của Lan và Mai",
    ):
        assert "một chỉ số" in ask(prompt, provider="openai", status=422)["error"]


@pytest.mark.parametrize(
    "prompt,expected",
    [
        ("bạn Lan điểm Toán bao nhiêu", ["Lê Lan"]),
        ("bạn Lân điểm Toán bao nhiêu", ["Lê Lân"]),
        ("ban lan diem toan bao nhieu", ["Lê Lan", "Lê Lân"]),
        ("bạn Hoà nghỉ mấy buổi", ["Vũ Hòa"]),
        ("bạn Hoa nghỉ mấy buổi", ["Vũ Hoa"]),
        ("bạn Đat nghỉ mấy buổi", None),
        ("bạn Dat nghỉ mấy buổi", ["Bùi Đạt"]),
        ("bạn Thu nghỉ mấy buổi", ["Đỗ Thu"]),
        ("Điểm Toán của bạn Văn", ["Hồ Văn"]),
        ("điểm Tiếng Anh của bạn Anh", ["Trần Minh Anh", "Lý Anh"]),
        ("điểm Tiếng Anh của Minh Anh", ["Trần Minh Anh"]),
        ("Nguyễn Văn Minh nghỉ mấy buổi", ["Nguyễn Văn Minh"]),
        ("bạn Nam nghỉ mấy buổi", ["Lê Nam"]),
    ],
)
def test_accents_and_names_that_are_words(pupils, prompt, expected):
    pupils(
        *["Lê Lan", "Lê Lân", "Vũ Hòa", "Vũ Hoa", "Bùi Đạt", "Đỗ Thu", "Hồ Văn"],
        *["Trần Minh Anh", "Lý Anh", "Nguyễn Văn Minh", "Lê Nam"],
    )
    found = understood(prompt).query["filters"]["conditions"][0]["value"]
    assert found == (expected or ["Đat"])


HARD = "Văn Anh Hóa Sử Lý Địa Sinh Toán Nam Nữ Bình Toàn Trung Kỳ Đạt Thi Tú Mai An Chi Thu Tư Ba Minh Nghi Nghỉ Khá Giỏi Ai Nào Ấy"


@pytest.mark.parametrize(
    "prompt",
    [
        "Điểm Văn",
        "Điểm Anh lớp tôi",
        "điểm của Văn",
        "Còn môn Sử?",
        "Hóa thì sao",
        "Có mấy bạn nam?",
        "lớp có bao nhiêu học sinh Nam",
        "bạn nào nghỉ nhiều nhất",
        "Em ấy điểm Toán bao nhiêu?",
        "bạn thứ 2 nghỉ mấy buổi",
        "ban thu hai diem toan bao nhieu",
        "Bình quân điểm Toán lớp tôi",
        "Trung bình môn Văn lớp tôi",
        "Toàn trường có bao nhiêu học sinh",
        "Mai có mấy bạn nghỉ",
        "Điểm Toán Văn Anh của lớp tôi",
        "điểm trung bình lớp em mình",
        "Danh Sách Học Sinh Giỏi",
        "Các bạn Văn dưới 5",
        "bạn bình thường",
        "em đạt mấy điểm Toán",
        "điểm Toán lớp cô Mai",
    ],
)
def test_other_questions_are_not_names(pupils, prompt):
    pupils(*("Nguyễn " + w for w in HARD.split()))
    assert understood(prompt) is None


def test_saved_questions_are_not_names(pupils):
    from backend.llm.examples import questions
    from benchmarks.paths import LOGS

    asked = set(questions)
    for path in LOGS.glob("*.jsonl"):
        for line in path.read_text(encoding="utf8").splitlines():
            asked.add(json.loads(line).get("prompt") or "")
    assert len(asked) > 100
    # Every word of these questions is the name of a student here.
    words = {w for q in asked for w in re.findall(r"[^\W\d_]+", q)}
    pupils("Nguyễn Minh An", *("Nguyễn " + w.capitalize() for w in words))
    for user in ("home1", "math", "school"):
        assert [q for q in asked if understood(q, user)] == []


def test_ordinary_questions_do_not_read_the_roster(monkeypatch):
    def refuse(*_):
        raise AssertionError("No name was asked for.")

    monkeypatch.setattr(names, "roster", refuse)
    for prompt in (
        "Cộng hết điểm Toán của lớp này giúp tôi.",
        "Liệt kê 10 học sinh có điểm Toán thấp nhất lớp tôi.",
        "Tình hình lớp tôi kỳ này thế nào?",
        "Bạn nào tiến bộ nhất?",
    ):
        assert understood(prompt) is None


@pytest.mark.parametrize(
    "prompt,gone",
    [
        ("Vì sao Bùi Ngọc Dũng học kém Toán?", "Dũng"),
        ("Tình hình lớp tôi kỳ này thế nào, nhất là Ngọc Dũng?", "Dũng"),
        ("Tôi nên quan tâm bạn nào trước, có phải Ngọc Dũng không?", "Dũng"),
        ("bạn Trần Phương Khang học lớp khác thế nào", "Khang"),
    ],
)
def test_typed_names_never_reach_the_model(monkeypatch, prompt, gone):
    sent = []

    def post(url, json=None, **kw):
        sent.append(str(json))
        raise providers.httpx.ConnectError("offline")

    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_MODEL", "stub")
    monkeypatch.setattr(providers.httpx, "post", post)
    optimized.cache.clear()
    body = json.dumps(dict(prompt=prompt, provider="openai")).encode()
    main.pipeline("natural", main.identity("home1"), body, time.perf_counter())
    assert not any(gone in x for x in sent)


def test_names_return_to_the_query():
    u = main.identity("home1")
    text, hidden = names.mask("Có mấy bạn tên đúng Nguyễn Minh An?", u)
    assert "An" not in text and hidden == {"TEN1": "Nguyễn Minh An"}
    where = [["student_name", "eq", "TEN1"]]
    assert names.unmask(where, hidden) == [["student_name", "eq", "Nguyễn Minh An"]]
    plain = "Lớp tôi có bao nhiêu học sinh điểm Toán dưới 5?"
    assert names.mask(plain, u) == (plain, {})
