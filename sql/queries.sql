-- ============================================================================
-- SQL-ЗАПРОСЫ К БАЗЕ ДАННЫХ ИС ПЛАНИРОВАНИЯ И СОПРОВОЖДЕНИЯ
-- ХИРУРГИЧЕСКИХ ОПЕРАЦИЙ (СУБД PostgreSQL 16, БД surgery_mis)
-- ============================================================================

-- Q01: Ранжированная очередь активных заявок на операцию по приоритету
SELECT
    sr.id                                                 AS "№ заявки",
    p.full_name                                           AS "Пациент",
    CASE sr.urgency
        WHEN 'emergency' THEN '1 — Экстренная'
        WHEN 'urgent'    THEN '2 — Срочная'
        ELSE                  '3 — Плановая'
    END                                                   AS "Приоритет",
    sr.diagnosis                                          AS "Диагноз (МКБ-10)",
    sr.status                                             AS "Статус",
    ROUND(EXTRACT(EPOCH FROM (NOW() - sr.submitted_at)) / 3600) AS "Ожидание, ч"
FROM surgery_requests sr
JOIN patients p ON p.id = sr.patient_id
WHERE sr.status NOT IN ('discharged', 'cancelled')
ORDER BY
    CASE sr.urgency WHEN 'emergency' THEN 1 WHEN 'urgent' THEN 2 ELSE 3 END,
    sr.submitted_at;


-- Q02: Готовность предоперационных карт и анестезиологический риск ASA
SELECT
    pc.id                                                 AS "№ карты",
    p.full_name                                           AS "Пациент",
    pc.surgery_request_id                                 AS "№ заявки",
    pc.asa_risk                                           AS "Класс риска ASA",
    pc.anesthesia_type                                    AS "Вид анестезии",
    CASE WHEN pc.is_approved THEN 'Допущен' ELSE 'На обследовании' END AS "Допуск"
FROM preop_cards pc
JOIN patients p ON p.id = pc.patient_id
ORDER BY pc.is_approved ASC, pc.created_at DESC;


-- Q03: Планы операций, статус информированного согласия (ИДС) и ресурсов
SELECT
    sp.id                                                 AS "№ плана",
    sp.surgery_type                                       AS "Операция",
    p.full_name                                           AS "Пациент",
    e.full_name                                           AS "Ведущий хирург",
    sp.planned_duration                                   AS "Длительность, мин",
    CASE WHEN sp.informed_consent   THEN 'Подписано'   ELSE 'Нет' END AS "ИДС",
    CASE WHEN sp.resources_approved THEN 'Согласованы' ELSE 'На проверке' END AS "Ресурсы"
FROM surgery_plans sp
JOIN patients  p ON p.id = sp.patient_id
JOIN employees e ON e.id = sp.employee_id
ORDER BY sp.created_at DESC;


-- Q04: Актуальное расписание операционного блока
SELECT
    orr.name                                              AS "Операционная",
    TO_CHAR(se.planned_start, 'DD.MM.YYYY HH24:MI')       AS "Плановое начало",
    TO_CHAR(se.planned_end,   'DD.MM.YYYY HH24:MI')       AS "Плановое окончание",
    sp.surgery_type                                       AS "Вмешательство",
    p.full_name                                           AS "Пациент",
    e.full_name                                           AS "Хирург",
    CASE WHEN se.is_published THEN 'Опубликовано' ELSE 'Проект' END AS "Статус"
FROM schedule_entries se
JOIN operating_rooms orr ON orr.id = se.operating_room_id
LEFT JOIN surgery_plans sp ON sp.id = se.surgery_plan_id
LEFT JOIN patients p       ON p.id = sp.patient_id
LEFT JOIN employees e      ON e.id = sp.employee_id
WHERE se.is_actual = TRUE
ORDER BY se.planned_start;


-- Q05: Состояние операционных и готовность оборудования
SELECT
    eq.inventory_number                                   AS "Инв. номер",
    eq.name                                               AS "Оборудование",
    eq.type                                               AS "Тип",
    COALESCE(orr.name, 'Мобильный резерв')                AS "Операционная",
    TO_CHAR(eq.maintenance_due_date, 'DD.MM.YYYY')        AS "Срок ТО",
    CASE WHEN eq.readiness THEN 'Готово' ELSE 'Неисправно / ТО' END AS "Готовность"
FROM equipment eq
LEFT JOIN operating_rooms orr ON orr.equipment_id = eq.id
ORDER BY eq.readiness ASC, eq.inventory_number;


-- Q06: Обеспеченность оперблока медикаментами и расходными материалами
SELECT
    m.name                                                AS "Наименование",
    m.active_substance                                    AS "Действующее вещество",
    m.access_level                                        AS "Уровень допуска",
    m.stock_quantity                                      AS "Остаток",
    m.unit                                                AS "Ед. изм.",
    COUNT(sp.id)                                          AS "Задействовано в планах"
FROM medications m
LEFT JOIN surgery_plans sp ON sp.medication_id = m.id
GROUP BY m.id, m.name, m.active_substance, m.access_level, m.stock_quantity, m.unit
ORDER BY m.stock_quantity ASC;


-- Q07: Укомплектованность операционных бригад и подтверждение готовности
SELECT
    sp.id                                                 AS "№ плана",
    sp.surgery_type                                       AS "Операция",
    COUNT(stm.id)                                         AS "Членов бригады",
    COUNT(stm.id) FILTER (WHERE stm.confirmation_status = 'confirmed') AS "Подтвердили",
    COUNT(stm.id) FILTER (WHERE stm.confirmation_status = 'declined')  AS "Отказы"
FROM surgery_plans sp
LEFT JOIN surgery_team_members stm ON stm.surgery_plan_id = sp.id
GROUP BY sp.id, sp.surgery_type
ORDER BY sp.id;


-- Q08: Контроль соблюдения чек-листа хирургической безопасности ВОЗ
SELECT
    pr.id                                                 AS "№ протокола",
    p.full_name                                           AS "Пациент",
    sp.surgery_type                                       AS "Операция",
    pr.sign_in_passed                                     AS "Sign In",
    pr.time_out_passed                                    AS "Time Out",
    pr.sign_out_passed                                    AS "Sign Out",
    (pr.sign_in_passed AND pr.time_out_passed AND pr.sign_out_passed) AS "Полный контроль ВОЗ"
FROM surgery_protocols pr
JOIN surgery_plans sp ON sp.id = pr.surgery_plan_id
JOIN patients p       ON p.id = sp.patient_id
ORDER BY pr.actual_start DESC;


-- Q09: Сравнение плановой и фактической длительности операций и кровопотери
SELECT
    pr.id                                                 AS "№ протокола",
    sp.surgery_type                                       AS "Операция",
    e.full_name                                           AS "Хирург",
    sp.planned_duration                                   AS "План, мин",
    ROUND(EXTRACT(EPOCH FROM (pr.actual_end - pr.actual_start)) / 60) AS "Факт, мин",
    ROUND(EXTRACT(EPOCH FROM (pr.actual_end - pr.actual_start)) / 60) - sp.planned_duration AS "Отклонение, мин",
    pr.blood_loss                                         AS "Кровопотеря"
FROM surgery_protocols pr
JOIN surgery_plans sp ON sp.id = pr.surgery_plan_id
JOIN employees e      ON e.id = pr.employee_id
WHERE pr.actual_end IS NOT NULL
ORDER BY pr.actual_start DESC;


-- Q10: Активность мониторинга пациентов за последние 72 часа
SELECT
    p.full_name                                           AS "Пациент",
    o.period                                              AS "Период наблюдения",
    COUNT(o.id)                                           AS "Записей мониторинга",
    TO_CHAR(MAX(o.measured_at), 'DD.MM.YYYY HH24:MI')     AS "Последнее измерение"
FROM observations o
JOIN patients p ON p.id = o.patient_id
WHERE o.measured_at >= NOW() - INTERVAL '72 hours'
GROUP BY p.id, p.full_name, o.period
ORDER BY MAX(o.measured_at) DESC;


-- Q11: Послеоперационные осложнения по классификации Clavien-Dindo
SELECT
    TO_CHAR(o.measured_at, 'DD.MM.YYYY HH24:MI')          AS "Время выявления",
    p.full_name                                           AS "Пациент",
    sp.surgery_type                                       AS "Операция",
    o.indicator || ': ' || o.value                        AS "Показатель",
    o.complication_grade                                  AS "Степень Clavien-Dindo",
    o.treatment_correction                                AS "Коррекция лечения"
FROM observations o
JOIN patients p            ON p.id = o.patient_id
LEFT JOIN surgery_plans sp ON sp.id = o.surgery_plan_id
WHERE o.is_complication = TRUE
ORDER BY o.measured_at DESC;


-- Q12: Реестр выписных эпикризов и исходов лечения
SELECT
    ds.id                                                 AS "№ эпикриза",
    p.full_name                                           AS "Пациент",
    sp.surgery_type                                       AS "Выполненная операция",
    ds.final_diagnosis                                    AS "Заключительный диагноз",
    TO_CHAR(ds.discharge_date, 'DD.MM.YYYY')              AS "Дата выписки",
    ds.discharge_condition                                AS "Исход",
    e.full_name                                           AS "Лечащий врач"
FROM discharge_summaries ds
JOIN patients p            ON p.id = ds.patient_id
JOIN employees e           ON e.id = ds.doctor_id
LEFT JOIN surgery_plans sp ON sp.id = ds.surgery_plan_id
ORDER BY ds.discharge_date DESC;


-- Q13: Сводная статистика загрузки операционных залов
SELECT
    orr.name                                              AS "Операционная",
    orr.profile                                           AS "Профиль",
    orr.status                                            AS "Текущий статус",
    COUNT(DISTINCT se.id) FILTER (WHERE se.is_actual)     AS "Активных слотов",
    COUNT(DISTINCT sp.id)                                 AS "Всего планов",
    ROUND(AVG(sp.planned_duration), 1)                    AS "Средняя длительность, мин"
FROM operating_rooms orr
LEFT JOIN schedule_entries se ON se.operating_room_id = orr.id
LEFT JOIN surgery_plans sp    ON sp.operating_room_id = orr.id
GROUP BY orr.id, orr.name, orr.profile, orr.status
ORDER BY orr.id;
