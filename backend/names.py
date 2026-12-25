"""Questions about students by name: how many, who, or one figure of each.

The name is compared here with the students the person may see. The query is
written by the server, so neither the question nor a name goes to the model.
"""

import re
import unicodedata
from dataclasses import dataclass, field

from backend import conversation, insight, ranking
from backend import policy as p
from backend.llm.routing import normalize
from backend.query import compiler, executor
from backend.query.answer import join, number

SHOWN = 5
PERSON = "ban|em|hoc sinh|hs|chau|dua|nguoi|ai"
MANY = "may|bao nhieu|so|so luong|cac|nhung|tat ca|danh sach"
SUBJECT_WORDS = set(
    "toán ngữ văn tiếng anh vật lý lí hóa hoá học sinh lịch sử địa".split()
)
# Never the start of a name, even with a capital letter.
NEVER = set(
    "lớp trường khối học nào gì điểm môn giỏi khá kém yếu ngoan xuất đạt được có "
    "nghỉ vắng đi chưa không bị là tên và hay dưới trên cao thấp gv gvcn".split()
) - {"đạt"}
# Ordinary words that are names only when written with a capital letter.
ORDINARY = NEVER | set(
    "nam nữ này đó ấy kia thứ số đầu vừa đang đã sẽ thi thì tôi mình tớ em bạn ai cô "
    "thầy chủ của trong ở với từ tới đến cho xem tìm hãy hỏi giúp muốn cần nên còn "
    "một hai ba bốn tư năm sáu bảy tám chín mười mấy bao các những tất cả cùng mỗi "
    "từng kỳ kì ơi à nhé đạt bắt đầy đủ trùng giống chung riêng liệt danh sách đếm "
    "sĩ tổng tính thế vậy so nhất hơn bằng tốt tệ làm phải bình thường an toàn đúng tăng giảm".split()
) - {"an", "bình"}


def plain(word):
    return "".join(
        c
        for c in unicodedata.normalize("NFD", word.lower().replace("đ", "d"))
        if not unicodedata.combining(c)
    )


def spelling(word):
    """The letters and the marks, wherever the tone mark is put (Hòa, Hoà)."""
    marks = unicodedata.normalize("NFD", word.lower().replace("đ", "d\u0335"))
    return plain(word), "".join(sorted(c for c in marks if unicodedata.combining(c)))


def accented(text):
    return plain(text) != text.lower()


PLAIN_ORDINARY = {plain(w) for w in ORDINARY}
PLAIN_SUBJECTS = {plain(w) for w in SUBJECT_WORDS}

LABELS = "|".join(normalize(v) for v in p.subjects.values())
ALIASES = "|".join(conversation.ALIASES)
SUBJECT = re.compile(
    rf"\b(?:(?:diem|mon) )*(?:({LABELS}|anh van)(?! truong)|(?:diem|mon) ({ALIASES})(?! minh))\b"
)
FIGURES = [
    (p.BEH, r"(?:diem )?(?:van minh|hanh kiem|ren luyen)"),
    (p.LATE, r"(?:so lan )?(?:di hoc|di|den lop|den|vao) (?:muon|tre)"),
    (p.ABS, r"(?:so buoi )?(?:nghi|vang)(?: hoc| mat)?"),
    (p.FB, r"(?:so|may|bao nhieu) (?:loi )?nhan xet(?: cua giao vien)?"),
    (p.OVERALL, r"(?:diem )?(?:trung binh|dtb|tb)(?: chung)?"),
]
WHO = re.compile(
    rf"\b(?:(may|bao nhieu|so|so luong) )?(?:(?:tat ca|cac|nhung) )*"
    rf"(?:(?:{PERSON})(?: nao)?(?: (?:co|mang))? )?(?:(?:ho va |ho )?ten (?:la )?)?@"
)
FILLER = re.compile(
    r"\b(?:cho (?:toi|minh|em|co|thay)(?: (?:biet|xem|hoi))?|(?:toi|minh) (?:muon|can) (?:xem|biet|hoi|tim)"
    r"|giup (?:toi|minh)|(?:trong |o )?(?:toan truong|lop (?:toi|minh|em|nay|chung toi|dang day)|lop)"
    r"|(?:hoc )?ky(?: (?:nay|truoc|roi))?|la ai|xin|hay|xem|tim|tra cuu|liet ke|danh sach|dem"
    r"|trong|o|diem|diem so|so buoi|so lan|buoi|lan|may|bao nhieu|co|duoc|bi|da|cua|la|thi|nao|khong"
    r"|vay|the|ra sao|nhi|nhe|nha|a|voi)\b"
)


@dataclass
class Reading:
    """What is asked, once the name itself is taken out of the question."""

    figures: list = field(default_factory=list)
    count: bool = False
    where: bool = False
    # Only “điểm” was said, without a subject.
    bare: bool = False
    # Every word is understood. Otherwise the question asks for something else.
    whole: bool = False


def read(before, after, u):
    text = f"{normalize(before)} @ {normalize(after)}".strip()
    found = Reading()

    def take(pattern):
        nonlocal text
        hit = re.search(pattern, text)
        text = re.sub(pattern, " . ", text)
        return hit

    text = re.sub(
        r"^ban (?=(?:oi|hay|cho|giup|tim|xem|liet ke|dem)\b)(?:oi )?", "", text
    )
    if hit := WHO.search(text):
        found.count = bool(hit[1])
        text = text[: hit.start()] + " @ " + text[hit.end() :]
    found.where = bool(take(r"\b(?:(?:dang )?hoc |o |thuoc )?lop nao\b"))
    subjects = [
        conversation.SUBJECTS.get(a or b, "english") for a, b in SUBJECT.findall(text)
    ]
    take(SUBJECT)
    for key, pattern in FIGURES:
        if take(rf"\b{pattern}\b") and not (key == p.OVERALL and subjects):
            found.figures.append((key, None))
    found.figures += [(p.GRADE, s) for s in dict.fromkeys(subjects)]
    if not found.figures and re.search(r"\bdiem\b", text):
        # A bare “điểm” is the average, or the only subject of the teacher.
        found.bare = True
        found.figures = [
            (p.GRADE, u["subjects"][0])
            if len(u["subjects"]) == 1
            else (p.OVERALL, None)
        ]
    # “Bạn Lan thế nào” does not say which figure.
    asked = not found.figures and re.search(
        r"\b(?:may|bao nhieu|the nao|ra sao)\b", text
    )
    found.whole = (
        not asked
        and not re.search(r"\d", before + after)
        and not re.sub(r"[ .@]", "", FILLER.sub(" ", text))
    )
    return found


def roster(u, rooms, period):
    """Full names in the allowed classes, read with the usual checks."""
    names = []
    for room in rooms:
        q = p.Query.model_validate(
            dict(
                dataset=p.P,
                operation="list",
                scope="selected_class",
                class_name=room,
                period=period,
                fields=[p.NAME],
            ),
            context=u,
        )
        plan = p.make_plan(q, p.authorize(q, u))
        rows = executor.execute(compiler.build(plan), u["id"])
        p.require(len(rows) < q.limit, "Lớp quá đông để tìm theo tên trong một lần.")
        names += [row[p.NAME] for row in rows]
    return list(dict.fromkeys(names))


def same(typed, names, loose):
    """Names that end with the typed words: Lan, Gia Lan or Trần Gia Lan."""
    size = len(typed)
    form = plain if loose else spelling
    wanted = [form(w) for w in typed]
    return [n for n in names if [form(w) for w in n.split()[-size:]] == wanted]


def find(typed, names, prompt):
    """Return (names, whether accents were ignored)."""
    exact = same(typed, names, False)
    if accented(" ".join(typed)) or exact and accented(prompt):
        return exact, False
    found = same(typed, names, True)
    return found, len(found) > len(exact)


@dataclass
class Named:
    query: dict
    typed: str
    loose: bool
    figure: tuple | None
    # The question with X for the name, for checks that look for subject words.
    rest: str
    codes: list | None = None
    kind = "name"
    method = "Tìm học sinh theo tên"

    @property
    def goal(self):
        # Only the name typed by the person, never one from the result.
        return f"Học sinh tên {self.typed}" + (
            f", {self.phrase(None)}" if self.figure else ""
        )

    def phrase(self, value):
        key, subject = self.figure
        label = "điểm " + p.subjects[subject] if subject else p.labels[key].lower()
        if key == p.OVERALL:
            label = "điểm trung bình chung"
        if value is None:
            return label
        return {
            p.ABS: f"nghỉ học {value} buổi",
            p.LATE: f"đi học muộn {value} lần",
            p.FB: f"có {value} nhận xét của giáo viên",
        }.get(key, f"có {label} {number(value, score=True)}")

    def answer(self, rows, when):
        room = self.query.get("class_name")
        place = f"lớp {room}" if room else "các lớp bạn được xem"
        name = f"tên {'giống ' if self.loose else ''}{self.typed}"
        if not rows:
            return f"{when}, {place} không có học sinh nào tên {self.typed}. Bạn kiểm tra lại tên, dấu hoặc học kỳ nhé."
        full = [row[p.NAME] for row in rows]

        def one(i, row):
            extra = []
            if full.count(row[p.NAME]) > 1 and self.codes:
                extra.append(self.codes[i])
            if p.CLASS in row:
                extra.append("lớp " + row[p.CLASS])
            text = row[p.NAME] + (f" ({', '.join(extra)})" if extra else "")
            if not self.figure:
                return text
            value = row[self.figure[0]]
            return f"{text} " + (
                "chưa có " + self.phrase(None) if value is None else self.phrase(value)
            )

        told = [one(i, row) for i, row in enumerate(rows[:SHOWN])]
        if len(rows) == 1 and self.figure:
            return f"{when}, {told[0]}."
        text = f"{when}, {place} có {len(rows)} học sinh {name}"
        if len(rows) > SHOWN:
            return f"{text}. {SHOWN} em đầu là {join(told)}. Bạn có thể xem cả {len(rows)} em trong bảng bên dưới."
        return f"{text}: {join(told)}."


ONE = "Khi hỏi theo tên, mỗi lần mình tra được một chỉ số hoặc một môn, ví dụ “Bạn {name} được mấy điểm Toán?” hay “Bạn {name} nghỉ mấy buổi?”."


def spans(prompt, text):
    """Places where a name may stand, as (words, i, marker, capital)."""
    words = [(m.start(), m.end(), m[0]) for m in re.finditer(r"[^\W\d_]+", text)]
    marked = accented(prompt)

    def ordinary(i, group=ORDINARY, bare=PLAIN_ORDINARY):
        word = words[i][2].lower()
        return word in group or not marked and word in bare

    def subject(i):
        return ordinary(i, SUBJECT_WORDS, PLAIN_SUBJECTS)

    def capital(i):
        return words[i][2][0].isupper() and not prompt.isupper()

    def touching(i):
        return text[words[i][1] : words[i + 1][0]].isspace()

    def before(i, k=1):
        return normalize(words[i - k][2]) if i >= k else ""

    result = []
    for i, (_, _, word) in enumerate(words):
        last, big = before(i), capital(i)
        previous = words[i - 1][2].lower() if i else ""
        if i and last != "ten" and not touching(i - 1):
            last = previous = ""
        marker = None
        if last == "ten" or last == "la" and before(i, 2) == "ten":
            marker = "ten"
        elif last in ("ban", "hs", "chau") or last == "em" and before(i, 2) != "lop":
            marker = "ban"
        elif last == "sinh" and before(i, 2) == "hoc":
            marker = "ban"
        elif last == "cua" and before(i, 2) != "lop":
            marker = "cua"
        if ordinary(i, NEVER, {plain(w) for w in NEVER} - {"dat"}):
            continue
        if not big and (not marker or ordinary(i) or subject(i) and marker != "ten"):
            continue
        if previous in ("cô", "thầy", "lớp", "trường", "nhiệm", "thpt"):
            continue
        many = " ".join(before(i, k) for k in (4, 3, 2))
        several = marker == "ban" and re.search(rf"\b(?:{MANY})(?: hoc)?$", many)
        if marker == "ban" and word.lower() in ("nam", "nữ", "nu"):
            # “Học sinh nam” are boys, not students called Nam.
            if several or last in ("sinh", "hs"):
                continue
        if several and subject(i):
            continue
        if not marker and (ordinary(i) or i == 0 and not marked):
            continue
        if not marker and i and capital(i - 1) and touching(i - 1):
            if not (ordinary(i - 1) or subject(i - 1)):
                # In the middle of a longer name.
                continue
        ends = []
        for j in range(i, min(i + 6, len(words))):
            if j > i and not touching(j - 1):
                break
            if j + 1 < len(words) and touching(j) and capital(j) and capital(j + 1):
                if not subject(j + 1):
                    continue
            ends.append(j + 1)
        run = i + 1
        while big and run < len(words) and touching(run - 1) and capital(run):
            run += 1
        for end in ends:
            topic = all(subject(k) for k in range(i, end))
            if not marker and (topic or not all(capital(k) for k in range(i, end))):
                continue
            result.append((words, i, end, marker, big, topic, end == run))
    return result


def without_codes(prompt):
    """Blank out class codes and terms, which are read elsewhere."""
    return re.sub(
        r"(?i)\b\d{1,2}[a-z]\d+\b|" + insight.PERIOD,
        lambda m: " " * len(m[0]),
        prompt,
    )


def everyone(u):
    """Full names in the allowed classes, for every term the person may see."""
    return list(
        dict.fromkeys(n for t in u["periods"] for n in roster(u, u["classes"], t))
    )


def mask(prompt, u, hidden=None, known=None):
    """Replace student names before a question goes to the model.

    Return (text, {placeholder: typed name}). Names of the person's own classes
    are known. Others are recognised by their capital letters and their place.
    Several texts can share `hidden`, so that a name keeps its code. With `known`,
    full names are replaced wherever they stand, as in an earlier answer.
    """
    hidden = {} if hidden is None else hidden
    # Private characters stand in until the end, because spans() reads letters.
    prompt = re.sub("[\ue000-\uf8ff]", "", unicodedata.normalize("NFC", prompt))

    def code(name):
        for key, value in hidden.items():
            if value.lower() == name.lower():
                return chr(0xE000 + int(key[3:]))
        hidden[f"TEN{len(hidden) + 1}"] = name
        return chr(0xE000 + len(hidden))

    def done(text):
        return re.sub("[\ue000-\uf8ff]", lambda m: f"TEN{ord(m[0]) - 0xE000}", text)

    if known:
        full = "|".join(map(re.escape, sorted(known, key=len, reverse=True)))
        prompt = re.sub(rf"(?i)(?<!\w)(?:{full})(?!\w)", lambda m: code(m[0]), prompt)
    options = spans(prompt, without_codes(prompt))
    if not options:
        return done(prompt), hidden
    if known is None:
        known = [
            name
            for period in u["periods"][-2:]
            for name in roster(u, u["classes"], period)
        ]
    places = []
    for words, i, end, marker, big, topic, run in options:
        found = find([w for _, _, w in words[i:end]], known, prompt)[0]
        if topic and marker != "ten":
            continue
        if found or marker and big and run:
            places.append((words[i][0], words[end - 1][1]))
    text, last = "", 0
    # The longest name wins where two overlap.
    for start, stop in sorted(places, key=lambda x: (x[0], -x[1])):
        if start < last:
            continue
        text += prompt[last:start] + code(prompt[start:stop])
        last = stop
    return done(text + prompt[last:]), hidden


def unmask(value, hidden):
    """Put the typed names back into a reply, at any depth."""
    if isinstance(value, str):
        return re.sub(r"\bTEN\d+\b", lambda m: hidden.get(m[0], m[0]), value)
    if isinstance(value, list):
        return [unmask(x, hidden) for x in value]
    if isinstance(value, dict):
        return {k: unmask(v, hidden) for k, v in value.items()}
    return value


def match(prompt, u, requested):
    """The query for a question about a name, or None for any other question."""
    prompt = unicodedata.normalize("NFC", prompt)
    text = without_codes(prompt)
    options = []
    for words, i, end, marker, big, topic, run in spans(prompt, text):
        head, tail = text[: words[i][0]], text[words[end - 1][1] :]
        if conversation.refers(head + " @ " + tail):
            continue
        reading = read(head, tail, u)
        if topic and marker == "cua" and (reading.bare or not reading.figures):
            # “điểm của Văn” is more likely the subject.
            continue
        if not reading.whole and (not (marker and big) or topic):
            # Not a question that is answered or explained below.
            continue
        typed = [w for _, _, w in words[i:end]]
        rest = prompt[: words[i][0]] + " X " + prompt[words[end - 1][1] :]
        options.append((typed, marker, big, topic, run, reading, rest))
    if not options:
        return None
    rooms = list(dict.fromkeys(requested)) or u["classes"]
    try:
        period = ranking.period(
            prompt, u, lambda x: re.search(rf"\b(?:{x})\b", normalize(text))
        )
        names = roster(u, rooms, period)
    except p.Denied:
        if any(o[5].whole and o[1] for o in options):
            raise
        return None
    known = [(*o, *find(o[0], names, prompt)) for o in options]
    known.sort(key=lambda o: len(o[0]), reverse=True)
    asked = next((o for o in known if o[5].whole and o[7]), None)
    if not asked:
        # Nobody has this name. Only say so when it is clearly meant as a name.
        asked = next(
            (
                o
                for o in known[::-1]
                if o[5].whole
                and o[1]
                and not o[3]
                and (o[4] if o[2] else o[1] == "ten")
            ),
            None,
        )
    if not asked:
        for typed, marker, big, topic, _, _, rest, found, _ in known:
            if not found or not marker or not big or topic:
                continue
            if insight.match(rest)[0]:
                raise ValueError(insight.ONE_STUDENT)
            if any(len(n.split()) == len(typed) for n in found):
                # An exact full name can already be used as a filter.
                return None
            raise ValueError(ONE.format(name=" ".join(typed)))
        return None
    typed, _, _, _, _, reading, rest, found, loose = asked
    name = " ".join(
        w.capitalize() if w.isupper() else w[:1].upper() + w[1:] for w in typed
    )
    p.require(
        len(rooms) == 1 or not requested, "Mỗi lần mình tìm theo tên trong một lớp."
    )
    terms = set(re.findall(insight.PERIOD, prompt))
    p.require(len(reading.figures) <= 1 and len(terms) <= 1, ONE.format(name=name))
    p.require(
        len(found) <= 30,
        "Có quá nhiều học sinh trùng tên. Bạn nêu rõ lớp giúp mình nhé.",
    )
    figure = reading.figures[0] if reading.figures else None
    fields = [p.NAME]
    if len(rooms) > 1 or reading.where:
        fields.append(p.CLASS)
    query = dict(
        dataset=p.owners[figure[0]] if figure else p.P,
        operation="list",
        scope="selected_class" if len(rooms) == 1 else u["scopes"][0],
        period=period,
        fields=fields + ([figure[0]] if figure else []),
        # Without a match this filter finds nobody, which answer() explains.
        filters=dict(
            logic="AND",
            conditions=[dict(field=p.NAME, operator="in", value=found or [name])],
        ),
    )
    if len(rooms) == 1:
        query["class_name"] = rooms[0]
    if figure and figure[1]:
        query["subject"] = figure[1]
    return Named(query, name, loose, figure, rest)
