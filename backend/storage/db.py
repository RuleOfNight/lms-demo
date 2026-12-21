import random

from sqlalchemy import (
    CheckConstraint,
    Column,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    UniqueConstraint,
    create_engine,
)

from backend.paths import DATA

DB = DATA / "demo.db"
subjects = dict(
    math="Toán",
    literature="Ngữ văn",
    english="Tiếng Anh",
    physics="Vật lý",
    chemistry="Hóa học",
    biology="Sinh học",
    history="Lịch sử",
    geography="Địa lý",
)
schools = ["THPT Minh Hà", "THPT An Khê", "THPT Nam Việt"]
classes = [f"10A{i}" for i in range(1, 11)]
periods = ["2024-1", "2024-2", "2025-1", "2025-2"]
meta = MetaData()


def table(name, *cols):
    return Table(name, meta, Column("id", Integer, primary_key=True), *cols)


def name():
    return Column("name", String, nullable=False)


def ref(key, target, nullable=False):
    return Column(key, Integer, ForeignKey(target.c.id), index=True, nullable=nullable)


school = table("schools", name())
year = table("academic_years", name())
term = table("semesters", name(), ref("year", year))
room = table(
    "classes", name(), ref("school", school), UniqueConstraint("school", "name")
)
student = table("students", name())
teacher = table("teachers", name(), ref("school", school))
subject = table("subjects", name(), Column("code", String, unique=True))
assignment = table(
    "teacher_assignments",
    ref("teacher", teacher),
    ref("room", room),
    ref("subject", subject, True),
)
enrollment = table(
    "enrollments",
    ref("student", student),
    ref("room", room),
    ref("term", term),
    UniqueConstraint("student", "term"),
)


def fact(name, *cols):
    return table(name, ref("enrollment", enrollment), *cols)


grade = fact(
    "student_subject_results",
    ref("subject", subject),
    Column("score", Float),
    CheckConstraint("score between 0 and 10"),
    UniqueConstraint("enrollment", "subject"),
)
behavior = fact(
    "student_behavior",
    Column("score", Integer, nullable=False),
    CheckConstraint("score between 0 and 100"),
    UniqueConstraint("enrollment"),
)
attendance = fact(
    "attendance",
    Column("day", Integer),
    Column("kind", String),
    UniqueConstraint("enrollment", "day"),
)
feedback = fact("teacher_feedback", ref("teacher", teacher), Column("note", String))


def seed(path=DB):
    rng = random.Random(625)
    engine = create_engine("sqlite:///" + path.as_posix())
    data = {t: [] for t in meta.sorted_tables}

    def add(t, **kw):
        i = len(data[t]) + 1
        data[t].append(dict(id=i, **kw))
        return i

    def person():
        return " ".join(
            rng.choice(pool.split())
            for pool in [
                "Nguyễn Trần Lê Phạm Vũ Đỗ Hoàng Bùi Đặng Lý",
                "Phương Gia Hà Thanh Minh Đức Ngọc Khánh Bảo Quỳnh",
                "Anh Bình Chi Dũng Hải Lan Mai Nam Thảo Trang Tú Vy Linh Huy An Khang",
            ]
        )

    for y in [2024, 2025]:
        add(year, name=f"{y}-{y + 1}")
    for i, p in enumerate(periods):
        add(term, name=p, year=i // 2 + 1)
    for code, label in subjects.items():
        add(subject, name=label, code=code)
    for label in schools:
        s = add(school, name=label)
        tutors = [add(teacher, name=person(), school=s) for _ in subjects]
        rooms = [add(room, name=n, school=s) for n in classes]
        for j, c in enumerate(rooms):
            home = add(teacher, name=person(), school=s)
            add(assignment, teacher=home, room=c, subject=None)
            for k, t in enumerate(tutors, 1):
                if k == 1 and j == 3:
                    tutors[0] = t = add(teacher, name=person(), school=s)
                add(assignment, teacher=t, room=c, subject=k)
            for i in range(40):
                st = add(student, name="Nguyễn Minh An" if i < 2 else person())
                for h in range(1, 5):
                    target = rooms[(j + 1) % 10] if i == 39 and h < 3 else c
                    e = add(enrollment, student=st, room=target, term=h)
                    add(behavior, enrollment=e, score=rng.randint(50, 100))
                    base = rng.uniform(3.5, 9)
                    for k in range(1, 9):
                        value = round(max(0, min(10, rng.gauss(base, 1.6))), 1)
                        if (i == 2 and k == 1) or rng.random() < 0.04:
                            value = None
                        if i == 3 and k == 1:
                            value = 0
                        add(grade, enrollment=e, subject=k, score=value)
                    for d in rng.sample(range(1, 91), rng.randrange(10)):
                        add(
                            attendance,
                            enrollment=e,
                            day=d,
                            kind=rng.choice(["late", "absent"]),
                        )
                    for t in rng.sample(tutors[1:], rng.randrange(4)):
                        add(
                            feedback,
                            enrollment=e,
                            teacher=t,
                            note=rng.choice(
                                [
                                    "Tích cực phát biểu",
                                    "Cần ôn bài đều hơn",
                                    "Có tiến bộ",
                                ]
                            ),
                        )
    with engine.begin() as conn:
        conn.exec_driver_sql("PRAGMA foreign_keys=ON")
        # Preserve extension tables if the demo has already been expanded.
        for name in conn.dialect.get_table_names(conn):
            if name not in meta.tables and any(
                fk["referred_table"] in meta.tables
                for fk in conn.dialect.get_foreign_keys(conn, name)
            ):
                raise ValueError(
                    "Có bảng mở rộng. Hãy tạo database demo mới trước khi seed lại."
                )
        meta.drop_all(conn)
        meta.create_all(conn)
        for t, rows in data.items():
            conn.execute(t.insert(), rows)
    engine.dispose()


if __name__ == "__main__":
    seed()
