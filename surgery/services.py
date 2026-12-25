"""
Сервисный слой ИС планирования и сопровождения хирургических операций:
1. Алгоритм проверки доступности операционной, оборудования и персонала с подбором альтернативных слотов.
2. Аналитические запросы Q01–Q13 для раздела отчётности и статистики.
"""

from datetime import timedelta

from django.db.models import Avg, Count, Max, Q
from django.utils import timezone

from .models import (
    DischargeSummary,
    Employee,
    Equipment,
    Medication,
    Observation,
    OperatingRoom,
    PreopCard,
    ScheduleEntry,
    SurgeryPlan,
    SurgeryProtocol,
    SurgeryRequest,
    SurgeryTeamMember,
)


def check_resource_availability(
    plan: SurgeryPlan,
    operating_room: OperatingRoom,
    planned_start,
    exclude_entry_id=None,
):
    """
    Комплексная проверка доступности операционной, медицинского оборудования и операционной бригады
    на запрашиваемый временной слот с автоматическим подбором альтернатив при конфликте.
    """
    duration = timedelta(minutes=plan.planned_duration or 60)
    planned_end = planned_start + duration

    overlapping_qs = ScheduleEntry.objects.filter(
        is_actual=True,
        planned_start__lt=planned_end,
        planned_end__gt=planned_start,
    ).select_related('operating_room', 'surgery_plan', 'surgery_plan__patient', 'surgery_plan__employee')

    if exclude_entry_id:
        overlapping_qs = overlapping_qs.exclude(pk=exclude_entry_id)

    # 1. Проверка занятости операционной
    room_issues = []
    if operating_room.status == OperatingRoom.Status.MAINTENANCE:
        room_issues.append(f'{operating_room.name} закрыта на техническое обслуживание.')

    room_conflicts = list(overlapping_qs.filter(operating_room=operating_room))
    for conflict in room_conflicts:
        label = conflict.surgery_plan.surgery_type if conflict.surgery_plan else 'Бронь слота'
        room_issues.append(
            f'Операционная занята {conflict.planned_start:%d.%m %H:%M}–{conflict.planned_end:%H:%M} ({label}).'
        )
    room_ok = len(room_issues) == 0

    # 2. Проверка наличия и готовности оборудования и медикаментозного набора
    equipment_issues = []
    if operating_room.equipment and not operating_room.equipment.readiness:
        equipment_issues.append(
            f'Базовый комплекс операционной «{operating_room.equipment.name}» '
            f'[{operating_room.equipment.inventory_number}] не готов (на ТО / неисправен).'
        )
    if plan.required_equipment:
        if not plan.required_equipment.readiness:
            equipment_issues.append(
                f'Требуемое спецоборудование «{plan.required_equipment.name}» '
                f'[{plan.required_equipment.inventory_number}] не готово к использованию.'
            )
        eq_conflicts = overlapping_qs.filter(
            Q(surgery_plan__required_equipment=plan.required_equipment)
            | Q(operating_room__equipment=plan.required_equipment)
        ).exclude(operating_room=operating_room)
        for c in eq_conflicts:
            equipment_issues.append(
                f'Оборудование «{plan.required_equipment.name}» задействовано в {c.operating_room.name} '
                f'({c.planned_start:%H:%M}–{c.planned_end:%H:%M}).'
            )
    if plan.medication and plan.medication.stock_quantity <= 0:
        equipment_issues.append(f'Нулевой остаток препарата/набора «{plan.medication.name}» в оперблоке.')
    equipment_ok = len(equipment_issues) == 0

    # 3. Проверка графика дежурств и занятости членов операционной бригады
    staff_issues = []
    brigade_members = list(plan.team_members.select_related('employee'))
    staff_ids = {plan.employee_id}
    if not plan.employee.is_on_duty:
        staff_issues.append(f'Ведущий хирург {plan.employee.full_name} отсутствует в графике дежурств.')

    for tm in brigade_members:
        staff_ids.add(tm.employee_id)
        if not tm.employee.is_on_duty:
            staff_issues.append(f'{tm.get_role_in_team_display()} {tm.employee.full_name} вне графика дежурств.')
        if tm.confirmation_status == SurgeryTeamMember.Confirmation.DECLINED:
            staff_issues.append(
                f'{tm.get_role_in_team_display()} {tm.employee.full_name} отклонил участие (требуется замена).'
            )

    for conflict in overlapping_qs:
        if not conflict.surgery_plan:
            continue
        other_plan = conflict.surgery_plan
        busy_ids = {other_plan.employee_id} | set(
            other_plan.team_members.values_list('employee_id', flat=True)
        )
        intersect = staff_ids & busy_ids
        if intersect:
            names = ', '.join(
                Employee.objects.filter(id__in=intersect).values_list('full_name', flat=True)
            )
            staff_issues.append(
                f'Конфликт графика персонала ({names}): операция в {conflict.operating_room.name} '
                f'{conflict.planned_start:%H:%M}–{conflict.planned_end:%H:%M}.'
            )
    staff_ok = len(staff_issues) == 0

    all_ok = room_ok and equipment_ok and staff_ok

    # Подбор свободных альтернативных залов или временных окон при конфликте
    alternatives = []
    if not all_ok:
        candidate_rooms = OperatingRoom.objects.exclude(
            status=OperatingRoom.Status.MAINTENANCE
        ).select_related('equipment')

        offsets_hours = [0, 1, 2, 3, 4, 24]
        for h in offsets_hours:
            cand_start = planned_start + timedelta(hours=h)
            cand_end = cand_start + duration
            cand_overlaps = list(
                ScheduleEntry.objects.filter(
                    is_actual=True,
                    planned_start__lt=cand_end,
                    planned_end__gt=cand_start,
                )
                .exclude(pk=exclude_entry_id or -1)
                .select_related('surgery_plan')
            )
            staff_busy = False
            for co in cand_overlaps:
                if co.surgery_plan:
                    b_ids = {co.surgery_plan.employee_id} | set(
                        co.surgery_plan.team_members.values_list('employee_id', flat=True)
                    )
                    if staff_ids & b_ids:
                        staff_busy = True
                        break
            if staff_busy:
                continue

            busy_room_ids = {co.operating_room_id for co in cand_overlaps}
            for cand_room in candidate_rooms:
                if cand_room.id in busy_room_ids:
                    continue
                if cand_room.equipment and not cand_room.equipment.readiness:
                    continue
                alternatives.append({
                    'operating_room': cand_room,
                    'planned_start': cand_start,
                    'planned_end': cand_end,
                })
                if len(alternatives) >= 4:
                    break
            if len(alternatives) >= 4:
                break

    if all_ok:
        summary_note = (
            f'Ресурсы подтверждены: {operating_room.name}, оборудование и бригада свободны '
            f'({planned_start:%d.%m.%Y %H:%M}–{planned_end:%H:%M}).'
        )
    else:
        reasons = room_issues + equipment_issues + staff_issues
        summary_note = 'Конфликт ресурсов: ' + ' '.join(reasons)

    return {
        'is_available': all_ok,
        'planned_start': planned_start,
        'planned_end': planned_end,
        'room_ok': room_ok,
        'room_issues': room_issues,
        'equipment_ok': equipment_ok,
        'equipment_issues': equipment_issues,
        'staff_ok': staff_ok,
        'staff_issues': staff_issues,
        'alternatives': alternatives,
        'summary_note': summary_note[:250],
    }


def _short_fio(full_name: str) -> str:
    parts = (full_name or '').split()
    if len(parts) >= 3:
        return f'{parts[0]} {parts[1][0]}. {parts[2][0]}.'
    if len(parts) == 2:
        return f'{parts[0]} {parts[1][0]}.'
    return full_name


def _short_surgery(title: str, max_len: int = 28) -> str:
    clean = (title or '').split('(')[0].strip()
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 1].rstrip() + '…'


def build_gantt_timeline(target_date=None):
    """
    Формирует данные для визуальной диаграммы расписания оперблока (таймлайн / Гантт)
    по всем операционным залам на 12-часовую дневную смену (08:00 – 20:00),
    автоматически подстраивая окно, если операции назначены на ранние/ночные часы.
    """
    tz = timezone.get_current_timezone()
    now_local = timezone.localtime(timezone.now(), tz)

    if target_date is None:
        # Выбираем ближайшую дату с актуальными слотами (или сегодняшний день)
        next_entry = (
            ScheduleEntry.objects.filter(is_actual=True, planned_end__gte=now_local - timedelta(hours=4))
            .order_by('planned_start')
            .first()
        )
        if next_entry:
            target_date = timezone.localtime(next_entry.planned_start, tz).date()
        else:
            target_date = now_local.date()

    day_entries = list(
        ScheduleEntry.objects.filter(
            is_actual=True,
            planned_start__date=target_date,
        )
        .select_related(
            'operating_room',
            'surgery_plan',
            'surgery_plan__patient',
            'surgery_plan__employee',
            'surgery_plan__surgery_request',
        )
        .order_by('planned_start')
    )

    # Базовое окно смены 08:00 – 20:00 (12 часов); если есть ранние/поздние слоты — сдвигаем окно
    win_start_hour = 8
    if day_entries:
        min_h = min(timezone.localtime(e.planned_start, tz).hour for e in day_entries)
        max_h = max(timezone.localtime(e.planned_end, tz).hour + 1 for e in day_entries)
        if min_h < 8:
            win_start_hour = max(0, (min_h // 2) * 2)
        elif max_h > 20:
            win_start_hour = min(12, ((max_h - 12 + 1) // 2) * 2)

    window_hours = 12
    ticks = []
    for i in range(7):
        h = win_start_hour + i * 2
        pct = (i / 6) * 100
        pos_cls = 'first' if i == 0 else ('last' if i == 6 else '')
        ticks.append({'label': f'{h:02d}:00', 'left_css': f'{pct:.2f}', 'pos_cls': pos_cls})

    win_start_min = win_start_hour * 60
    win_total_min = window_hours * 60

    entries_by_room = {}
    for e in day_entries:
        entries_by_room.setdefault(e.operating_room_id, []).append(e)

    rows = []
    for room in OperatingRoom.objects.select_related('equipment').all():
        raw_name = room.name
        if '(' in raw_name and raw_name.endswith(')'):
            short_title, sub = raw_name.split('(', 1)
            short_title = short_title.strip()
            subtitle = f'({sub}'
        else:
            short_title = raw_name
            subtitle = f'({room.profile})' if room.profile else ''

        room_slots = entries_by_room.get(room.id, [])
        rendered_bars = []
        row_badge = None

        if room.status == OperatingRoom.Status.MAINTENANCE:
            eq_label = room.equipment.inventory_number if room.equipment else 'Плановая проверка'
            rendered_bars.append({
                'left_css': '41.67',
                'width_css': '45.00',
                'caption_left_css': '87.67',
                'style': 'maint',
                'time_text': f'На плановом ТО · Оборудование {eq_label}',
                'caption': '',
                'url': None,
            })
            row_badge = {'text': 'На ТО', 'cls': 'badge-neutral'}
        elif room_slots:
            for slot in room_slots:
                st_loc = timezone.localtime(slot.planned_start, tz)
                en_loc = timezone.localtime(slot.planned_end, tz)
                st_m = st_loc.hour * 60 + st_loc.minute
                en_m = en_loc.hour * 60 + en_loc.minute
                if en_m <= st_m:
                    en_m = st_m + 60

                rel_start = max(0, min(win_total_min - 30, st_m - win_start_min))
                rel_end = max(rel_start + 45, min(win_total_min, en_m - win_start_min))
                left_pct = (rel_start / win_total_min) * 100
                width_pct = ((rel_end - rel_start) / win_total_min) * 100
                width_pct = max(13.0, min(width_pct, 84.0 - left_pct))
                cap_left = left_pct + width_pct + 1.2

                plan = slot.surgery_plan
                if plan:
                    req_status = plan.surgery_request.status
                    if req_status == SurgeryRequest.Status.IN_PROGRESS or plan.urgency == SurgeryRequest.Urgency.URGENT:
                        bar_style = 'urgent'
                    elif plan.urgency == SurgeryRequest.Urgency.EMERGENCY:
                        bar_style = 'emergency'
                    else:
                        bar_style = 'approved'

                    caption = (
                        f'{_short_fio(plan.patient.full_name)} · '
                        f'{_short_surgery(plan.surgery_type)} · '
                        f'{_short_fio(plan.employee.full_name)}'
                    )
                    if req_status == SurgeryRequest.Status.IN_PROGRESS:
                        row_badge = {'text': 'В процессе', 'cls': 'badge-warn'}
                    elif plan.urgency == SurgeryRequest.Urgency.URGENT:
                        row_badge = {'text': 'Срочная', 'cls': 'badge-warn'}
                    else:
                        row_badge = {'text': 'Утверждено', 'cls': 'badge-ok'}
                    url = f'/protocols/plan/{plan.id}/'
                else:
                    bar_style = 'free'
                    caption = 'Резерв операционной'
                    row_badge = {'text': 'Резерв', 'cls': 'badge-neutral'}
                    url = None

                rendered_bars.append({
                    'left_css': f'{left_pct:.2f}',
                    'width_css': f'{width_pct:.2f}',
                    'caption_left_css': f'{cap_left:.2f}',
                    'style': bar_style,
                    'time_text': f'{st_loc:%H:%M} - {en_loc:%H:%M}',
                    'caption': caption,
                    'url': url,
                })
        else:
            is_emergency_room = 'экстрен' in raw_name.lower() or 'неотлож' in room.profile.lower()
            if is_emergency_room:
                rendered_bars.append({
                    'left_css': '1.00',
                    'width_css': '84.50',
                    'caption_left_css': '86.50',
                    'style': 'free',
                    'time_text': 'Свободно · Экстренный резерв',
                    'caption': '',
                    'url': None,
                })
                row_badge = {'text': 'Резерв 24/7', 'cls': 'badge-info'}
            else:
                h_from = win_start_hour + 6
                h_to = win_start_hour + 10
                rendered_bars.append({
                    'left_css': '50.00',
                    'width_css': '33.33',
                    'caption_left_css': '84.50',
                    'style': 'free',
                    'time_text': f'{h_from:02d}:00 - {h_to:02d}:00 · Свободно',
                    'caption': '',
                    'url': None,
                })
                row_badge = {'text': 'Свободна', 'cls': 'badge-neutral'}

        rows.append({
            'room': room,
            'short_title': short_title,
            'subtitle': subtitle,
            'bars': rendered_bars,
            'badge': row_badge,
        })

    return {
        'date': target_date,
        'ticks': ticks,
        'rows': rows,
    }


def get_ranked_request_queue():
    """Формирование ранжированной очереди заявок по приоритету и срочности."""
    qs = SurgeryRequest.objects.select_related('patient', 'requested_by').exclude(
        status__in=[SurgeryRequest.Status.DISCHARGED, SurgeryRequest.Status.CANCELLED]
    )
    return sorted(qs, key=lambda r: (r.priority_rank, r.submitted_at))


def get_analytical_reports():
    """13 аналитических выборок (Q01–Q13) по процессам операционного блока."""
    now = timezone.now()

    # Q01: Ранжированная очередь активных заявок на операцию
    q01_rows = []
    for req in get_ranked_request_queue():
        wait_hours = max(0, int((now - req.submitted_at).total_seconds() // 3600))
        q01_rows.append([
            f'№{req.id}',
            req.patient.full_name,
            req.get_urgency_display(),
            req.diagnosis,
            req.get_status_display(),
            f'{wait_hours} ч.',
        ])

    # Q02: Готовность предоперационных карт и анестезиологический риск ASA
    q02_rows = []
    for card in PreopCard.objects.select_related('patient', 'surgery_request').order_by('-created_at'):
        q02_rows.append([
            f'№{card.id}',
            card.patient.full_name,
            f'Заявка №{card.surgery_request_id}',
            card.asa_risk,
            card.anesthesia_type,
            'Допущен' if card.is_approved else 'На дообследовании',
        ])

    # Q03: Планы операций, статус ИДС и согласования ресурсов
    q03_rows = []
    for plan in SurgeryPlan.objects.select_related('patient', 'employee', 'operating_room'):
        q03_rows.append([
            f'№{plan.id}',
            plan.surgery_type,
            plan.patient.full_name,
            plan.employee.full_name,
            f'{plan.planned_duration} мин.',
            'Подписано' if plan.informed_consent else 'Ожидает',
            'Согласованы' if plan.resources_approved else 'На проверке',
        ])

    # Q04: Актуальное расписание операционного блока
    q04_rows = []
    for entry in ScheduleEntry.objects.filter(is_actual=True).select_related(
        'operating_room', 'surgery_plan', 'surgery_plan__patient', 'surgery_plan__employee'
    ):
        q04_rows.append([
            entry.operating_room.name,
            f'{entry.planned_start:%d.%m.%Y %H:%M} – {entry.planned_end:%H:%M}',
            entry.surgery_plan.surgery_type if entry.surgery_plan else 'Резерв',
            entry.surgery_plan.patient.full_name if entry.surgery_plan else '—',
            entry.surgery_plan.employee.full_name if entry.surgery_plan else '—',
            'Опубликовано' if entry.is_published else 'Проект',
        ])

    # Q05: Состояние операционных и готовность оборудования
    q05_rows = []
    for eq in Equipment.objects.prefetch_related('operating_rooms'):
        rooms = ', '.join(r.name for r in eq.operating_rooms.all()) or 'Мобильный резерв оперблока'
        due_str = f'{eq.maintenance_due_date:%d.%m.%Y}' if eq.maintenance_due_date else '—'
        q05_rows.append([
            eq.inventory_number,
            eq.name,
            eq.type,
            rooms,
            due_str,
            'Исправно (готово)' if eq.readiness else 'Недоступно (ТО/ремонт)',
        ])

    # Q06: Обеспеченность оперблока медикаментами и расходными наборами
    q06_rows = []
    for med in Medication.objects.annotate(plans_count=Count('surgery_plans')):
        state = 'Норма' if med.stock_quantity >= 10 else ('Критично' if med.stock_quantity > 0 else 'Нет в наличии')
        q06_rows.append([
            med.name,
            med.active_substance,
            med.get_access_level_display(),
            f'{med.stock_quantity} {med.unit}',
            med.plans_count,
            state,
        ])

    # Q07: Укомплектованность операционных бригад и подтверждение готовности
    q07_rows = []
    for plan in SurgeryPlan.objects.select_related('patient').prefetch_related('team_members'):
        members = list(plan.team_members.all())
        total_m = len(members)
        confirmed_m = sum(1 for m in members if m.confirmation_status == 'confirmed')
        declined_m = sum(1 for m in members if m.confirmation_status == 'declined')
        q07_rows.append([
            f'План №{plan.id}',
            plan.surgery_type,
            plan.patient.full_name,
            total_m,
            confirmed_m,
            declined_m,
            'Готова' if (total_m >= 3 and confirmed_m == total_m) else 'Требует подтверждения',
        ])

    # Q08: Соблюдение чек-листа хирургической безопасности ВОЗ
    q08_rows = []
    for prot in SurgeryProtocol.objects.select_related('surgery_plan', 'surgery_plan__patient', 'employee'):
        q08_rows.append([
            f'Протокол №{prot.id}',
            prot.surgery_plan.patient.full_name,
            prot.surgery_plan.surgery_type,
            'Да' if prot.sign_in_passed else 'Нет',
            'Да' if prot.time_out_passed else 'Нет',
            'Да' if prot.sign_out_passed else 'Нет',
            'Полный контроль ВОЗ' if (prot.sign_in_passed and prot.time_out_passed and prot.sign_out_passed) else 'Не завершён',
        ])

    # Q09: Сравнение плановой и фактической длительности операций и кровопотери
    q09_rows = []
    for prot in SurgeryProtocol.objects.select_related('surgery_plan', 'employee'):
        planned_min = prot.surgery_plan.planned_duration
        actual_min = prot.actual_duration_minutes
        diff_str = f'{actual_min - planned_min:+d} мин.' if actual_min is not None else 'В процессе'
        q09_rows.append([
            f'№{prot.id}',
            prot.surgery_plan.surgery_type,
            prot.employee.full_name,
            f'{planned_min} мин.',
            f'{actual_min} мин.' if actual_min is not None else 'Идёт операция',
            diff_str,
            prot.blood_loss,
        ])

    # Q10: Сводка послеоперационного мониторинга пациентов за 72 часа
    since_72h = now - timedelta(hours=72)
    q10_rows = []
    obs_summary = (
        Observation.objects.filter(measured_at__gte=since_72h)
        .values('patient__full_name', 'period')
        .annotate(total_records=Count('id'), last_seen=Max('measured_at'))
        .order_by('-last_seen')
    )
    period_labels = dict(Observation.Period.choices)
    for row in obs_summary:
        q10_rows.append([
            row['patient__full_name'],
            period_labels.get(row['period'], row['period']),
            row['total_records'],
            f"{timezone.localtime(row['last_seen']):%d.%m.%Y %H:%M}",
        ])

    # Q11: Выявленные послеоперационные осложнения по Clavien-Dindo
    q11_rows = []
    for obs in Observation.objects.filter(is_complication=True).select_related('patient', 'surgery_plan', 'recorded_by'):
        q11_rows.append([
            f'{timezone.localtime(obs.measured_at):%d.%m.%Y %H:%M}',
            obs.patient.full_name,
            obs.surgery_plan.surgery_type if obs.surgery_plan else '—',
            f'{obs.indicator}: {obs.value}',
            obs.complication_grade or 'Clavien-Dindo I',
            obs.treatment_correction or 'Назначена коррекция терапии',
        ])

    # Q12: Выписные эпикризы и исходы лечения
    q12_rows = []
    for ds in DischargeSummary.objects.select_related('patient', 'doctor', 'surgery_plan'):
        q12_rows.append([
            f'Эпикриз №{ds.id}',
            ds.patient.full_name,
            ds.surgery_plan.surgery_type if ds.surgery_plan else 'Консервативно',
            ds.final_diagnosis,
            f'{ds.discharge_date:%d.%m.%Y}',
            ds.discharge_condition,
            ds.doctor.full_name,
        ])

    # Q13: Анализ загрузки операционных и активности хирургов
    q13_rows = []
    rooms_stats = OperatingRoom.objects.annotate(
        slots_count=Count('schedule_entries', filter=Q(schedule_entries__is_actual=True)),
        plans_count=Count('surgery_plans', distinct=True),
        avg_duration=Avg('surgery_plans__planned_duration'),
    )
    for r in rooms_stats:
        avg_d = f'{round(r.avg_duration)} мин.' if r.avg_duration else '—'
        q13_rows.append([
            r.name,
            r.profile,
            r.get_status_display(),
            r.slots_count,
            r.plans_count,
            avg_d,
        ])

    return [
        {
            'code': 'Q01',
            'category': 'Приём и обследование',
            'title': 'Ранжированная очередь заявок на хирургические операции',
            'headers': ['Заявка', 'Пациент', 'Приоритет / Срочность', 'Диагноз', 'Текущий этап', 'Ожидание'],
            'rows': q01_rows,
        },
        {
            'code': 'Q02',
            'category': 'Приём и обследование',
            'title': 'Готовность предоперационных карт и оценка риска ASA',
            'headers': ['Карта', 'Пациент', 'Основание', 'Класс ASA', 'Вид анестезии', 'Допуск'],
            'rows': q02_rows,
        },
        {
            'code': 'Q03',
            'category': 'Планирование операций',
            'title': 'Планы операций, статус информированного согласия и ресурсов',
            'headers': ['План', 'Операция', 'Пациент', 'Ведущий хирург', 'План. время', 'ИДС', 'Ресурсы'],
            'rows': q03_rows,
        },
        {
            'code': 'Q04',
            'category': 'Ресурсы и расписание',
            'title': 'Актуальное расписание операционного блока',
            'headers': ['Операционная', 'Интервал', 'Вмешательство', 'Пациент', 'Хирург', 'Статус'],
            'rows': q04_rows,
        },
        {
            'code': 'Q05',
            'category': 'Ресурсы и расписание',
            'title': 'Оснащение операционных и готовность оборудования',
            'headers': ['Инв. №', 'Оборудование', 'Тип', 'Закрепление', 'Срок ТО', 'Готовность'],
            'rows': q05_rows,
        },
        {
            'code': 'Q06',
            'category': 'Ресурсы и расписание',
            'title': 'Обеспеченность медикаментами и наборами по уровням допуска',
            'headers': ['Наименование', 'Действующее вещество', 'Уровень допуска', 'Остаток', 'В планах', 'Оценка запаса'],
            'rows': q06_rows,
        },
        {
            'code': 'Q07',
            'category': 'Ресурсы и расписание',
            'title': 'Укомплектованность бригад и подтверждение готовности',
            'headers': ['План', 'Операция', 'Пациент', 'Специалистов', 'Подтвердили', 'Отказы', 'Готовность бригады'],
            'rows': q07_rows,
        },
        {
            'code': 'Q08',
            'category': 'Проведение операций',
            'title': 'Контроль чек-листа хирургической безопасности ВОЗ',
            'headers': ['Протокол', 'Пациент', 'Операция', 'Sign In', 'Time Out', 'Sign Out', 'Итог контроля'],
            'rows': q08_rows,
        },
        {
            'code': 'Q09',
            'category': 'Проведение операций',
            'title': 'Сравнение плановой и фактической длительности операций и кровопотери',
            'headers': ['№', 'Операция', 'Хирург', 'План', 'Факт', 'Отклонение', 'Кровопотеря'],
            'rows': q09_rows,
        },
        {
            'code': 'Q10',
            'category': 'Наблюдение и анализ',
            'title': 'Активность мониторинга пациентов за последние 72 часа',
            'headers': ['Пациент', 'Этап мониторинга', 'Измерений', 'Последняя запись'],
            'rows': q10_rows,
        },
        {
            'code': 'Q11',
            'category': 'Наблюдение и анализ',
            'title': 'Послеоперационные осложнения по классификации Clavien-Dindo',
            'headers': ['Дата и время', 'Пациент', 'Операция', 'Отклонение', 'Степень', 'Коррекция лечения'],
            'rows': q11_rows,
        },
        {
            'code': 'Q12',
            'category': 'Наблюдение и анализ',
            'title': 'Реестр выписных эпикризов и завершённых случаев',
            'headers': ['Документ', 'Пациент', 'Операция', 'Заключительный диагноз', 'Дата выписки', 'Исход', 'Врач'],
            'rows': q12_rows,
        },
        {
            'code': 'Q13',
            'category': 'Наблюдение и анализ',
            'title': 'Загрузка операционных залов и средняя длительность вмешательств',
            'headers': ['Операционная', 'Профиль', 'Текущий статус', 'Активных слотов', 'Всего планов', 'Средняя длит.'],
            'rows': q13_rows,
        },
    ]
