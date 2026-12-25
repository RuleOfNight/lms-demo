-- Table permissions (GRANT) and row-level security for the demo.
-- load.py runs this file after copying the data.

-- 1. Roles. The chatbot signs in as lms_chatbot, which can read nothing by
--    itself (NOINHERIT). For each question it takes the role of the person asking.
DO $$
DECLARE name text;
BEGIN
    FOREACH name IN ARRAY ARRAY['lms_homeroom', 'lms_subject_teacher', 'lms_school_admin'] LOOP
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = name) THEN
            EXECUTE format('CREATE ROLE %I NOLOGIN', name);
        END IF;
    END LOOP;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'lms_chatbot') THEN
        CREATE ROLE lms_chatbot;
    END IF;
END $$;
ALTER ROLE lms_chatbot LOGIN NOINHERIT NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE
    PASSWORD 'lms-demo-chatbot';
ALTER ROLE lms_chatbot SET default_transaction_read_only = on;
GRANT lms_homeroom, lms_subject_teacher, lms_school_admin TO lms_chatbot;

-- 2. Table permissions. A table that is not listed here stays closed.
GRANT USAGE ON SCHEMA public TO lms_homeroom, lms_subject_teacher, lms_school_admin;
GRANT SELECT ON schools, academic_years, semesters, subjects,
    classes, students, enrollments, student_subject_results
    TO lms_homeroom, lms_subject_teacher, lms_school_admin;
GRANT SELECT ON student_behavior, attendance, teacher_feedback, billing_term_snapshot
    TO lms_homeroom, lms_school_admin;

-- 3. Who is asking. Each function reads app.user_id, which the server sets for
--    one transaction. A role that does not match the account gets no rows.
CREATE SCHEMA access;
CREATE TABLE access.accounts (
    id text PRIMARY KEY,
    role text NOT NULL,
    school integer NOT NULL REFERENCES public.schools(id),
    teacher integer REFERENCES public.teachers(id)
);

CREATE FUNCTION access.my_role() RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
    SELECT a.role FROM access.accounts a
    WHERE a.id = pg_catalog.current_setting('app.user_id', true)
$$;

CREATE FUNCTION access.my_account() RETURNS SETOF access.accounts
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
    SELECT a.* FROM access.accounts a
    WHERE a.id = pg_catalog.current_setting('app.user_id', true)
      AND a.role = pg_catalog.current_setting('role')
$$;

CREATE FUNCTION access.my_classes() RETURNS SETOF integer
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
    SELECT c.id FROM access.my_account() a
    JOIN public.classes c ON c.school = a.school
    WHERE a.role = 'lms_school_admin' OR EXISTS (
        SELECT FROM public.teacher_assignments t
        WHERE t.teacher = a.teacher AND t.room = c.id
          -- A homeroom assignment has no subject.
          AND (t.subject IS NULL) = (a.role = 'lms_homeroom')
    )
$$;

CREATE FUNCTION access.my_subjects() RETURNS SETOF integer
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
    SELECT s.id FROM access.my_account() a CROSS JOIN public.subjects s
    WHERE a.role <> 'lms_subject_teacher' OR EXISTS (
        SELECT FROM public.teacher_assignments t
        WHERE t.teacher = a.teacher AND t.subject = s.id
    )
$$;

CREATE FUNCTION access.my_terms() RETURNS SETOF integer
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
    SELECT t.id FROM access.my_account() a CROSS JOIN public.semesters t
    WHERE a.role = 'lms_school_admin'
       OR t.year = (SELECT max(y.id) FROM public.academic_years y)
$$;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA access FROM PUBLIC;
GRANT USAGE ON SCHEMA access
    TO lms_chatbot, lms_homeroom, lms_subject_teacher, lms_school_admin;
GRANT EXECUTE ON FUNCTION access.my_role() TO lms_chatbot;
GRANT EXECUTE ON FUNCTION access.my_account(), access.my_classes(),
    access.my_subjects(), access.my_terms()
    TO lms_homeroom, lms_subject_teacher, lms_school_admin;

-- 4. Row-level security. ARRAY(SELECT ...) runs once per query, not once per row.
ALTER TABLE classes ENABLE ROW LEVEL SECURITY;
CREATE POLICY own_classes ON classes FOR SELECT
    USING (id = ANY (ARRAY(SELECT access.my_classes())));

ALTER TABLE enrollments ENABLE ROW LEVEL SECURITY;
CREATE POLICY own_enrollments ON enrollments FOR SELECT
    USING (room = ANY (ARRAY(SELECT access.my_classes()))
       AND term = ANY (ARRAY(SELECT access.my_terms())));

-- The tables below follow enrollments, whose own policy applies inside the subquery.
ALTER TABLE students ENABLE ROW LEVEL SECURITY;
CREATE POLICY own_students ON students FOR SELECT
    USING (id IN (SELECT student FROM enrollments));

ALTER TABLE student_subject_results ENABLE ROW LEVEL SECURITY;
CREATE POLICY own_results ON student_subject_results FOR SELECT
    USING (enrollment IN (SELECT id FROM enrollments)
       AND subject = ANY (ARRAY(SELECT access.my_subjects())));

ALTER TABLE student_behavior ENABLE ROW LEVEL SECURITY;
CREATE POLICY own_behavior ON student_behavior FOR SELECT
    USING (enrollment IN (SELECT id FROM enrollments));

ALTER TABLE attendance ENABLE ROW LEVEL SECURITY;
CREATE POLICY own_attendance ON attendance FOR SELECT
    USING (enrollment IN (SELECT id FROM enrollments));

ALTER TABLE teacher_feedback ENABLE ROW LEVEL SECURITY;
CREATE POLICY own_feedback ON teacher_feedback FOR SELECT
    USING (enrollment IN (SELECT id FROM enrollments));

ALTER TABLE billing_term_snapshot ENABLE ROW LEVEL SECURITY;
CREATE POLICY own_billing ON billing_term_snapshot FOR SELECT
    USING (registration_id IN (SELECT id FROM enrollments));
