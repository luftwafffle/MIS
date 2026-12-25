-- ============================================================================
-- ФИЗИЧЕСКАЯ МОДЕЛЬ БАЗЫ ДАННЫХ (DDL PostgreSQL 16)
-- Тема: Информационная система планирования и сопровождения хирургических операций
-- Соответствует концептуальной и логической схемам БД (14 таблиц)
-- ============================================================================

CREATE TABLE patients (
    id              SERIAL PRIMARY KEY,
    full_name       VARCHAR(150) NOT NULL,
    birth_date      DATE NOT NULL,
    gender          VARCHAR(10) NOT NULL,
    snils           VARCHAR(20) NOT NULL UNIQUE,
    oms_policy      VARCHAR(25) NOT NULL UNIQUE,
    contacts        VARCHAR(150) NOT NULL,
    blood_group     VARCHAR(20) NOT NULL DEFAULT 'A(II) Rh+',
    allergies       TEXT NOT NULL DEFAULT 'Не отягощён',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE employees (
    id              SERIAL PRIMARY KEY,
    full_name       VARCHAR(150) NOT NULL,
    position        VARCHAR(120) NOT NULL,
    specialization  VARCHAR(150) NOT NULL DEFAULT '',
    department      VARCHAR(150) NOT NULL DEFAULT 'Хирургический блок',
    is_on_duty      BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE mis_users (
    login           VARCHAR(60) PRIMARY KEY,
    password_hash   VARCHAR(255) NOT NULL,
    employee_id     INTEGER NOT NULL REFERENCES employees(id) ON DELETE RESTRICT,
    access_level    VARCHAR(30) NOT NULL CHECK (access_level IN ('coordinator', 'surgeon', 'anesthesiologist', 'department_doctor')),
    last_login      TIMESTAMPTZ NULL
);

CREATE TABLE medications (
    id               SERIAL PRIMARY KEY,
    name             VARCHAR(150) NOT NULL,
    access_level     VARCHAR(30) NOT NULL CHECK (access_level IN ('general', 'restricted', 'narcotic')),
    active_substance VARCHAR(150) NOT NULL,
    category         VARCHAR(100) NOT NULL DEFAULT 'Анестезиология и хирургия',
    stock_quantity   INTEGER NOT NULL DEFAULT 0 CHECK (stock_quantity >= 0),
    unit             VARCHAR(20) NOT NULL DEFAULT 'уп.'
);

CREATE TABLE equipment (
    id                   SERIAL PRIMARY KEY,
    inventory_number     VARCHAR(50) NOT NULL UNIQUE,
    name                 VARCHAR(150) NOT NULL,
    type                 VARCHAR(100) NOT NULL,
    readiness            BOOLEAN NOT NULL DEFAULT TRUE,
    maintenance_due_date DATE NULL
);

CREATE TABLE operating_rooms (
    id           SERIAL PRIMARY KEY,
    name         VARCHAR(120) NOT NULL,
    profile      VARCHAR(120) NOT NULL DEFAULT 'Общая хирургия',
    equipment_id INTEGER NULL REFERENCES equipment(id) ON DELETE SET NULL,
    status       VARCHAR(25) NOT NULL CHECK (status IN ('available', 'reserved', 'occupied', 'sanitation', 'maintenance'))
);

CREATE TABLE surgery_requests (
    id                   SERIAL PRIMARY KEY,
    patient_id           INTEGER NOT NULL REFERENCES patients(id) ON DELETE RESTRICT,
    submitted_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    urgency              VARCHAR(20) NOT NULL CHECK (urgency IN ('emergency', 'urgent', 'planned')),
    status               VARCHAR(25) NOT NULL CHECK (status IN ('new', 'examining', 'ready', 'planned', 'scheduled', 'in_progress', 'completed', 'discharged', 'cancelled')),
    diagnosis            TEXT NOT NULL,
    referral_number      VARCHAR(50) NOT NULL DEFAULT '',
    referring_department VARCHAR(120) NOT NULL DEFAULT 'Хирургическое отделение №1',
    requested_by_id      INTEGER NULL REFERENCES employees(id) ON DELETE SET NULL,
    comment              TEXT NOT NULL DEFAULT ''
);

CREATE TABLE preop_cards (
    id                      SERIAL PRIMARY KEY,
    patient_id              INTEGER NOT NULL REFERENCES patients(id) ON DELETE RESTRICT,
    surgery_request_id      INTEGER NOT NULL UNIQUE REFERENCES surgery_requests(id) ON DELETE CASCADE,
    examinations_prescribed TEXT NOT NULL,
    lab_results             TEXT NOT NULL DEFAULT '',
    surgeon_exam            TEXT NOT NULL DEFAULT '',
    anesthesiologist_exam   TEXT NOT NULL DEFAULT '',
    asa_risk                VARCHAR(20) NOT NULL DEFAULT 'ASA II',
    anesthesia_type         VARCHAR(80) NOT NULL DEFAULT 'ЭТН (общая эндотрахеальная)',
    is_approved             BOOLEAN NOT NULL DEFAULT FALSE,
    approved_at             TIMESTAMPTZ NULL,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE surgery_plans (
    id                      SERIAL PRIMARY KEY,
    employee_id             INTEGER NOT NULL REFERENCES employees(id) ON DELETE RESTRICT,
    patient_id              INTEGER NOT NULL REFERENCES patients(id) ON DELETE RESTRICT,
    surgery_request_id      INTEGER NOT NULL UNIQUE REFERENCES surgery_requests(id) ON DELETE CASCADE,
    preop_card_id           INTEGER NOT NULL REFERENCES preop_cards(id) ON DELETE RESTRICT,
    medication_id           INTEGER NULL REFERENCES medications(id) ON DELETE SET NULL,
    required_equipment_id   INTEGER NULL REFERENCES equipment(id) ON DELETE SET NULL,
    operating_room_id       INTEGER NULL REFERENCES operating_rooms(id) ON DELETE SET NULL,
    surgery_type            VARCHAR(200) NOT NULL,
    urgency                 VARCHAR(20) NOT NULL,
    planned_duration        INTEGER NOT NULL CHECK (planned_duration > 0),
    planned_course          TEXT NOT NULL,
    blood_components_needed VARCHAR(250) NOT NULL DEFAULT '',
    resources_approved      BOOLEAN NOT NULL DEFAULT FALSE,
    informed_consent        BOOLEAN NOT NULL DEFAULT FALSE,
    consent_signed_at       TIMESTAMPTZ NULL,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE schedule_entries (
    id                SERIAL PRIMARY KEY,
    operating_room_id INTEGER NOT NULL REFERENCES operating_rooms(id) ON DELETE RESTRICT,
    surgery_plan_id   INTEGER NULL REFERENCES surgery_plans(id) ON DELETE CASCADE,
    planned_start     TIMESTAMPTZ NOT NULL,
    planned_end       TIMESTAMPTZ NOT NULL,
    is_actual         BOOLEAN NOT NULL DEFAULT TRUE,
    is_published      BOOLEAN NOT NULL DEFAULT FALSE,
    slot_check_note   VARCHAR(255) NOT NULL DEFAULT '',
    CONSTRAINT chk_schedule_end_after_start CHECK (planned_end > planned_start)
);

CREATE TABLE surgery_team_members (
    id                  SERIAL PRIMARY KEY,
    surgery_plan_id     INTEGER NOT NULL REFERENCES surgery_plans(id) ON DELETE CASCADE,
    employee_id         INTEGER NOT NULL REFERENCES employees(id) ON DELETE RESTRICT,
    role_in_team        VARCHAR(30) NOT NULL CHECK (role_in_team IN ('lead_surgeon', 'assistant', 'anesthesiologist', 'scrub_nurse')),
    notified_at         TIMESTAMPTZ NULL,
    confirmation_status VARCHAR(20) NOT NULL DEFAULT 'pending' CHECK (confirmation_status IN ('pending', 'confirmed', 'declined')),
    note                VARCHAR(200) NOT NULL DEFAULT '',
    CONSTRAINT uq_team_member_per_plan UNIQUE (surgery_plan_id, employee_id)
);

CREATE TABLE surgery_protocols (
    id                      SERIAL PRIMARY KEY,
    employee_id             INTEGER NOT NULL REFERENCES employees(id) ON DELETE RESTRICT,
    surgery_plan_id         INTEGER NOT NULL UNIQUE REFERENCES surgery_plans(id) ON DELETE RESTRICT,
    sign_in_passed          BOOLEAN NOT NULL DEFAULT FALSE,
    time_out_passed         BOOLEAN NOT NULL DEFAULT FALSE,
    sign_out_passed         BOOLEAN NOT NULL DEFAULT FALSE,
    anesthesia_notes        TEXT NOT NULL DEFAULT '',
    tactic                  TEXT NOT NULL,
    actual_start            TIMESTAMPTZ NOT NULL,
    actual_end              TIMESTAMPTZ NULL,
    course_description      TEXT NOT NULL,
    blood_loss              VARCHAR(50) NOT NULL DEFAULT '100 мл',
    materials_used          TEXT NOT NULL DEFAULT '',
    special_events          TEXT NOT NULL DEFAULT '',
    transferred_to_recovery BOOLEAN NOT NULL DEFAULT FALSE,
    CONSTRAINT chk_protocol_end_after_start CHECK (actual_end IS NULL OR actual_end >= actual_start)
);

CREATE TABLE observations (
    id                   SERIAL PRIMARY KEY,
    patient_id           INTEGER NOT NULL REFERENCES patients(id) ON DELETE RESTRICT,
    surgery_plan_id      INTEGER NULL REFERENCES surgery_plans(id) ON DELETE SET NULL,
    recorded_by_id       INTEGER NULL REFERENCES employees(id) ON DELETE SET NULL,
    indicator            VARCHAR(120) NOT NULL,
    value                VARCHAR(150) NOT NULL,
    measured_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    period               VARCHAR(25) NOT NULL CHECK (period IN ('preop', 'intraop', 'early_postop', 'late_postop')),
    is_complication      BOOLEAN NOT NULL DEFAULT FALSE,
    complication_grade   VARCHAR(30) NOT NULL DEFAULT '',
    treatment_correction TEXT NOT NULL DEFAULT ''
);

CREATE TABLE discharge_summaries (
    id                  SERIAL PRIMARY KEY,
    patient_id          INTEGER NOT NULL REFERENCES patients(id) ON DELETE RESTRICT,
    surgery_plan_id     INTEGER NULL UNIQUE REFERENCES surgery_plans(id) ON DELETE SET NULL,
    observation_id      INTEGER NULL REFERENCES observations(id) ON DELETE SET NULL,
    final_diagnosis     TEXT NOT NULL,
    discharge_date      DATE NOT NULL,
    discharge_condition VARCHAR(80) NOT NULL,
    recommendations     TEXT NOT NULL,
    doctor_id           INTEGER NOT NULL REFERENCES employees(id) ON DELETE RESTRICT,
    case_closed         BOOLEAN NOT NULL DEFAULT TRUE
);
