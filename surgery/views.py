"""
Представления (views) ИС планирования и сопровождения хирургических операций.
"""

from datetime import timedelta

from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_POST

from .forms import (
    DischargeSummaryForm,
    EmployeeForm,
    EquipmentForm,
    MedicationForm,
    ObservationForm,
    OperatingRoomForm,
    PatientForm,
    PreopCardForm,
    ScheduleSlotCheckForm,
    SurgeryPlanForm,
    SurgeryProtocolForm,
    SurgeryRequestForm,
    TeamMemberForm,
)
from .middleware import mis_login_required, mis_role_required
from .models import (
    DischargeSummary,
    Employee,
    Equipment,
    Medication,
    MisUser,
    Observation,
    OperatingRoom,
    Patient,
    PreopCard,
    ScheduleEntry,
    SurgeryPlan,
    SurgeryProtocol,
    SurgeryRequest,
    SurgeryTeamMember,
)
from .services import (
    build_gantt_timeline,
    check_resource_availability,
    get_analytical_reports,
    get_ranked_request_queue,
)


# -------------------- Авторизация и Дашборд --------------------


def login_view(request):
    if getattr(request, 'mis_user', None):
        return redirect('dashboard')

    error = None
    if request.method == 'POST':
        login = (request.POST.get('login') or '').strip()
        password = request.POST.get('password') or ''
        user = MisUser.objects.select_related('employee').filter(login=login).first()
        if user and user.check_password(password):
            user.last_login = timezone.now()
            user.save(update_fields=['last_login'])
            request.session['mis_user_login'] = user.login
            if request.POST.get('remember_me'):
                request.session.set_expiry(60 * 60 * 24 * 30)
            next_url = request.GET.get('next') or '/'
            return redirect(next_url)
        error = 'Неверный логин или пароль пользователя МИС.'

    demo_accounts = MisUser.objects.select_related('employee').order_by('access_level', 'login')
    return render(request, 'surgery/login.html', {'error': error, 'demo_accounts': demo_accounts})


def logout_view(request):
    request.session.pop('mis_user_login', None)
    return redirect('login')


@mis_login_required
def dashboard(request):
    now = timezone.now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    tomorrow_end = today_start + timedelta(days=2)

    stats = {
        'patients_total': Patient.objects.count(),
        'active_requests': SurgeryRequest.objects.exclude(
            status__in=[SurgeryRequest.Status.DISCHARGED, SurgeryRequest.Status.CANCELLED]
        ).count(),
        'emergency_requests': SurgeryRequest.objects.filter(
            urgency__in=[SurgeryRequest.Urgency.EMERGENCY, SurgeryRequest.Urgency.URGENT]
        ).exclude(status__in=[SurgeryRequest.Status.DISCHARGED, SurgeryRequest.Status.CANCELLED]).count(),
        'pending_preop': PreopCard.objects.filter(is_approved=False).count(),
        'scheduled_slots': ScheduleEntry.objects.filter(is_actual=True).count(),
        'rooms_available': OperatingRoom.objects.filter(status=OperatingRoom.Status.AVAILABLE).count(),
        'rooms_total': OperatingRoom.objects.count(),
        'equipment_faulty': Equipment.objects.filter(readiness=False).count(),
        'complications_count': Observation.objects.filter(is_complication=True).count(),
        'completed_protocols': SurgeryProtocol.objects.count(),
    }

    upcoming_schedule = (
        ScheduleEntry.objects.filter(is_actual=True, planned_end__gte=today_start, planned_start__lte=tomorrow_end)
        .select_related('operating_room', 'surgery_plan', 'surgery_plan__patient', 'surgery_plan__employee')
        .order_by('planned_start')[:8]
    )
    recent_requests = (
        SurgeryRequest.objects.select_related('patient', 'requested_by')
        .order_by('-submitted_at')[:6]
    )
    my_assignments = (
        SurgeryTeamMember.objects.filter(employee=request.mis_user.employee)
        .select_related('surgery_plan', 'surgery_plan__patient')
        .order_by('-id')[:6]
    )
    gantt = build_gantt_timeline()

    return render(
        request,
        'surgery/dashboard.html',
        {
            'stats': stats,
            'gantt': gantt,
            'upcoming_schedule': upcoming_schedule,
            'recent_requests': recent_requests,
            'my_assignments': my_assignments,
        },
    )


# -------------------- Приём и предоперационное обследование --------------------


@mis_login_required
def patient_list(request):
    query = (request.GET.get('q') or '').strip()
    patients = Patient.objects.annotate(requests_count=Count('surgery_requests'))
    if query:
        patients = patients.filter(
            Q(full_name__icontains=query)
            | Q(snils__icontains=query)
            | Q(oms_policy__icontains=query)
        )

    form = PatientForm(request.POST or None)
    if request.method == 'POST':
        if request.mis_user.access_level not in ('coordinator', 'surgeon', 'department_doctor'):
            messages.error(request, 'Регистрация пациентов недоступна для вашей роли.')
            return redirect('patient_list')
        if form.is_valid():
            patient = form.save()
            messages.success(request, f'Карта пациента «{patient.full_name}» успешно зарегистрирована и верифицирована.')
            return redirect('patient_detail', patient_id=patient.id)

    return render(
        request,
        'surgery/patients.html',
        {'patients': patients, 'form': form, 'query': query},
    )


@mis_login_required
def patient_detail(request, patient_id):
    patient = get_object_or_404(Patient, pk=patient_id)
    requests_qs = patient.surgery_requests.select_related('requested_by').order_by('-submitted_at')
    preop_cards = patient.preop_cards.select_related('surgery_request').order_by('-created_at')
    plans = patient.surgery_plans.select_related('employee', 'operating_room').order_by('-created_at')
    observations = patient.observations.select_related('recorded_by', 'surgery_plan').order_by('-measured_at')[:20]
    discharges = patient.discharge_summaries.select_related('doctor', 'surgery_plan')

    return render(
        request,
        'surgery/patient_detail.html',
        {
            'patient': patient,
            'requests_list': requests_qs,
            'preop_cards': preop_cards,
            'plans': plans,
            'observations': observations,
            'discharges': discharges,
        },
    )


@mis_login_required
def request_list(request):
    status_filter = request.GET.get('status', '')
    urgency_filter = request.GET.get('urgency', '')

    qs = SurgeryRequest.objects.select_related('patient', 'requested_by', 'preop_card')
    if status_filter:
        qs = qs.filter(status=status_filter)
    if urgency_filter:
        qs = qs.filter(urgency=urgency_filter)

    initial = {}
    if request.GET.get('patient'):
        initial['patient'] = request.GET.get('patient')

    form = SurgeryRequestForm(request.POST or None, initial=initial)
    if request.method == 'POST':
        if request.mis_user.access_level not in ('coordinator', 'surgeon', 'department_doctor'):
            messages.error(request, 'Подача заявки на операцию недоступна для вашей роли.')
            return redirect('request_list')
        if form.is_valid():
            with transaction.atomic():
                sreq = form.save(commit=False)
                sreq.requested_by = request.mis_user.employee
                sreq.status = SurgeryRequest.Status.EXAMINING
                sreq.save()
                PreopCard.objects.create(
                    patient=sreq.patient,
                    surgery_request=sreq,
                )
            messages.success(
                request,
                f'Заявка №{sreq.id} зарегистрирована, сформированы лист назначений и предоперационная карта.',
            )
            return redirect('preop_detail', card_id=sreq.preop_card.id)

    return render(
        request,
        'surgery/requests.html',
        {
            'requests_list': qs,
            'form': form,
            'status_filter': status_filter,
            'urgency_filter': urgency_filter,
            'status_choices': SurgeryRequest.Status.choices,
            'urgency_choices': SurgeryRequest.Urgency.choices,
        },
    )


@mis_login_required
def preop_list(request):
    filter_state = request.GET.get('state', '')
    cards = PreopCard.objects.select_related('patient', 'surgery_request').order_by('is_approved', '-created_at')
    if filter_state == 'pending':
        cards = cards.filter(is_approved=False)
    elif filter_state == 'approved':
        cards = cards.filter(is_approved=True)

    return render(
        request,
        'surgery/preop_list.html',
        {'cards': cards, 'filter_state': filter_state},
    )


@mis_login_required
def preop_detail(request, card_id):
    card = get_object_or_404(
        PreopCard.objects.select_related('patient', 'surgery_request'),
        pk=card_id,
    )
    was_approved = card.is_approved
    form = PreopCardForm(request.POST or None, instance=card)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            updated = form.save(commit=False)
            if updated.is_approved and not was_approved:
                updated.approved_at = timezone.now()
                if card.surgery_request.status in (SurgeryRequest.Status.NEW, SurgeryRequest.Status.EXAMINING):
                    card.surgery_request.status = SurgeryRequest.Status.READY
                    card.surgery_request.save(update_fields=['status'])
            elif not updated.is_approved:
                updated.approved_at = None
            updated.save()
        messages.success(request, f'Предоперационная карта №{card.id} сохранена.')
        return redirect('preop_detail', card_id=card.id)

    return render(
        request,
        'surgery/preop_detail.html',
        {'card': card, 'form': form},
    )


# -------------------- Планирование операции и информированное согласие --------------------


@mis_login_required
def plan_list(request):
    plans = (
        SurgeryPlan.objects.select_related(
            'patient',
            'employee',
            'surgery_request',
            'preop_card',
            'operating_room',
            'medication',
            'required_equipment',
        )
        .prefetch_related('team_members__employee', 'schedule_entries')
        .order_by('-created_at')
    )

    initial = {}
    req_id = request.GET.get('request_id')
    if req_id:
        req_obj = SurgeryRequest.objects.filter(pk=req_id).select_related('patient').first()
        if req_obj:
            initial['surgery_request'] = req_obj
            initial['urgency'] = req_obj.urgency
            initial['employee'] = request.mis_user.employee

    form = SurgeryPlanForm(request.POST or None, initial=initial)
    if request.method == 'POST':
        if request.mis_user.access_level not in ('coordinator', 'surgeon'):
            messages.error(request, 'Формирование плана операции доступно только хирургу или координатору оперблока.')
            return redirect('plan_list')
        if form.is_valid():
            with transaction.atomic():
                plan = form.save(commit=False)
                plan.patient = plan.surgery_request.patient
                plan.preop_card = plan.surgery_request.preop_card
                if plan.informed_consent:
                    plan.consent_signed_at = timezone.now()
                plan.save()

                plan.surgery_request.status = SurgeryRequest.Status.PLANNED
                plan.surgery_request.save(update_fields=['status'])

                SurgeryTeamMember.objects.get_or_create(
                    surgery_plan=plan,
                    employee=plan.employee,
                    defaults={
                        'role_in_team': SurgeryTeamMember.TeamRole.LEAD_SURGEON,
                        'confirmation_status': SurgeryTeamMember.Confirmation.CONFIRMED,
                        'notified_at': timezone.now(),
                    },
                )
            messages.success(
                request,
                f'План операции №{plan.id} сформирован, заявка на ресурсы передана в операционный блок.',
            )
            return redirect('plan_detail', plan_id=plan.id)

    return render(
        request,
        'surgery/plans.html',
        {'plans': plans, 'form': form},
    )


@mis_login_required
def plan_detail(request, plan_id):
    plan = get_object_or_404(
        SurgeryPlan.objects.select_related(
            'patient',
            'employee',
            'surgery_request',
            'preop_card',
            'operating_room',
            'medication',
            'required_equipment',
        ).prefetch_related('team_members__employee', 'schedule_entries__operating_room'),
        pk=plan_id,
    )
    team_form = TeamMemberForm()
    return render(
        request,
        'surgery/plan_detail.html',
        {'plan': plan, 'team_form': team_form},
    )


@mis_role_required('coordinator', 'surgeon')
@require_POST
def sign_consent(request, plan_id):
    plan = get_object_or_404(SurgeryPlan, pk=plan_id)
    plan.informed_consent = True
    plan.consent_signed_at = timezone.now()
    plan.save(update_fields=['informed_consent', 'consent_signed_at'])
    messages.success(request, f'Информированное добровольное согласие пациента включено в план №{plan.id}.')
    return redirect('plan_detail', plan_id=plan.id)


@mis_role_required('coordinator')
@require_POST
def approve_plan_resources(request, plan_id):
    plan = get_object_or_404(SurgeryPlan, pk=plan_id)
    plan.resources_approved = True
    plan.save(update_fields=['resources_approved'])
    messages.success(request, f'Потребность в ресурсах по плану №{plan.id} согласована координатором оперблока.')
    return redirect('plan_detail', plan_id=plan.id)


# -------------------- Ресурсы, Расписание и Операционные бригады --------------------


@mis_login_required
def schedule_view(request):
    entries = (
        ScheduleEntry.objects.filter(is_actual=True)
        .select_related(
            'operating_room',
            'surgery_plan',
            'surgery_plan__patient',
            'surgery_plan__employee',
        )
        .prefetch_related('surgery_plan__team_members__employee')
        .order_by('planned_start')
    )
    ranked_queue = get_ranked_request_queue()
    check_result = None

    initial = {}
    if request.GET.get('plan_id'):
        plan_obj = SurgeryPlan.objects.filter(pk=request.GET.get('plan_id')).first()
        if plan_obj:
            initial['surgery_plan'] = plan_obj
            if plan_obj.operating_room_id:
                initial['operating_room'] = plan_obj.operating_room
    default_start = (timezone.localtime(timezone.now()) + timedelta(hours=2)).replace(minute=0, second=0, microsecond=0)
    initial.setdefault('planned_start', default_start.strftime('%Y-%m-%dT%H:%M'))

    form = ScheduleSlotCheckForm(request.POST or None, initial=initial)

    if request.method == 'POST' and form.is_valid():
        if request.mis_user.access_level != 'coordinator':
            messages.error(request, 'Составление и утверждение расписания оперблока выполняет координатор.')
            return redirect('schedule_view')

        plan = form.cleaned_data['surgery_plan']
        room = form.cleaned_data['operating_room']
        planned_start = form.cleaned_data['planned_start']
        action = request.POST.get('action', 'check')

        check_result = check_resource_availability(plan, room, planned_start)

        if action == 'book':
            if not plan.informed_consent and plan.urgency == SurgeryRequest.Urgency.PLANNED:
                messages.error(
                    request,
                    'Нельзя включить плановую операцию в расписание без подписанного информированного согласия пациента.',
                )
            elif not check_result['is_available']:
                messages.error(
                    request,
                    'Бронирование отклонено из-за конфликта ресурсов: выберите предложенный альтернативный слот или операционную.',
                )
            else:
                with transaction.atomic():
                    ScheduleEntry.objects.filter(surgery_plan=plan, is_actual=True).update(is_actual=False)
                    entry = ScheduleEntry.objects.create(
                        operating_room=room,
                        surgery_plan=plan,
                        planned_start=check_result['planned_start'],
                        planned_end=check_result['planned_end'],
                        is_actual=True,
                        is_published=True,
                        slot_check_note=check_result['summary_note'],
                    )
                    plan.operating_room = room
                    plan.resources_approved = True
                    plan.save(update_fields=['operating_room', 'resources_approved'])

                    plan.surgery_request.status = SurgeryRequest.Status.SCHEDULED
                    plan.surgery_request.save(update_fields=['status'])

                    if room.status == OperatingRoom.Status.AVAILABLE:
                        room.status = OperatingRoom.Status.RESERVED
                        room.save(update_fields=['status'])

                messages.success(
                    request,
                    f'Слот расписания №{entry.id} успешно утверждён и опубликован!',
                )
                return redirect('schedule_view')

    return render(
        request,
        'surgery/schedule.html',
        {
            'entries': entries,
            'ranked_queue': ranked_queue,
            'form': form,
            'check_result': check_result,
            'rooms': OperatingRoom.objects.select_related('equipment').all(),
        },
    )


@mis_role_required('coordinator')
@require_POST
def quick_book_alternative(request):
    """Быстрое назначение свободного альтернативного слота."""
    plan = get_object_or_404(SurgeryPlan, pk=request.POST.get('plan_id'))
    room = get_object_or_404(OperatingRoom, pk=request.POST.get('room_id'))
    dt_raw = request.POST.get('planned_start')
    planned_start = parse_datetime(dt_raw)
    if planned_start and timezone.is_naive(planned_start):
        planned_start = timezone.make_aware(planned_start, timezone.get_current_timezone())

    result = check_resource_availability(plan, room, planned_start)
    if not result['is_available']:
        messages.error(request, result['summary_note'])
        return redirect('schedule_view')

    with transaction.atomic():
        ScheduleEntry.objects.filter(surgery_plan=plan, is_actual=True).update(is_actual=False)
        ScheduleEntry.objects.create(
            operating_room=room,
            surgery_plan=plan,
            planned_start=result['planned_start'],
            planned_end=result['planned_end'],
            is_actual=True,
            is_published=True,
            slot_check_note=f'Назначен альтернативный слот: {result["summary_note"]}'[:250],
        )
        plan.operating_room = room
        plan.resources_approved = True
        plan.save(update_fields=['operating_room', 'resources_approved'])
        plan.surgery_request.status = SurgeryRequest.Status.SCHEDULED
        plan.surgery_request.save(update_fields=['status'])

    messages.success(request, f'Альтернативный слот в «{room.name}» успешно назначен и опубликован.')
    return redirect('schedule_view')


@mis_role_required('coordinator', 'surgeon')
@require_POST
def add_team_member(request, plan_id):
    plan = get_object_or_404(SurgeryPlan, pk=plan_id)
    form = TeamMemberForm(request.POST)
    if form.is_valid():
        try:
            with transaction.atomic():
                tm = form.save(commit=False)
                tm.surgery_plan = plan
                tm.notified_at = timezone.now()
                tm.save()
            messages.success(
                request,
                f'{tm.employee.full_name} включён в операционную бригаду и оповещён.',
            )
        except IntegrityError:
            messages.error(request, 'Данный сотрудник уже включён в состав бригады для этой операции.')
    else:
        messages.error(request, 'Проверьте корректность данных участника бригады.')
    return redirect('plan_detail', plan_id=plan.id)


@mis_role_required('coordinator')
@require_POST
def notify_brigade(request, plan_id):
    plan = get_object_or_404(SurgeryPlan, pk=plan_id)
    now = timezone.now()
    updated = plan.team_members.update(notified_at=now)
    plan.schedule_entries.filter(is_actual=True).update(is_published=True)
    messages.success(
        request,
        f'Оповещения разосланы {updated} участникам бригады, расписание опубликовано.',
    )
    return redirect('plan_detail', plan_id=plan.id)


@mis_login_required
@require_POST
def respond_team_assignment(request, member_id):
    tm = get_object_or_404(SurgeryTeamMember.objects.select_related('surgery_plan', 'employee'), pk=member_id)
    if request.mis_user.access_level != 'coordinator' and tm.employee_id != request.mis_user.employee_id:
        messages.error(request, 'Подтвердить участие может только сам назначенный специалист или координатор.')
        return redirect('plan_detail', plan_id=tm.surgery_plan_id)

    decision = request.POST.get('decision')
    note = (request.POST.get('note') or '').strip()
    if decision == 'confirm':
        tm.confirmation_status = SurgeryTeamMember.Confirmation.CONFIRMED
        tm.note = note or 'Готовность подтверждена'
        tm.save(update_fields=['confirmation_status', 'note'])
        messages.success(request, f'Участие {tm.employee.full_name} в бригаде подтверждено.')
    elif decision == 'decline':
        tm.confirmation_status = SurgeryTeamMember.Confirmation.DECLINED
        tm.note = note or 'Запрошена замена специалиста'
        tm.save(update_fields=['confirmation_status', 'note'])
        messages.warning(request, f'Зафиксирован отказ {tm.employee.full_name}; координатору требуется назначить замену.')

    next_url = request.POST.get('next')
    if next_url:
        return redirect(next_url)
    return redirect('plan_detail', plan_id=tm.surgery_plan_id)


# -------------------- Проведение операции, Чек-лист ВОЗ и Протокол --------------------


@mis_login_required
def protocol_list(request):
    protocols = SurgeryProtocol.objects.select_related(
        'surgery_plan',
        'surgery_plan__patient',
        'surgery_plan__operating_room',
        'employee',
    ).order_by('-actual_start')

    ready_plans = SurgeryPlan.objects.filter(
        protocol__isnull=True
    ).select_related('patient', 'employee', 'operating_room')

    return render(
        request,
        'surgery/protocols.html',
        {'protocols': protocols, 'ready_plans': ready_plans},
    )


@mis_role_required('coordinator', 'surgeon', 'anesthesiologist')
def surgery_execution(request, plan_id):
    """Рабочее место операционной: чек-лист ВОЗ Sign In / Time Out / Sign Out и протокол операции."""
    plan = get_object_or_404(
        SurgeryPlan.objects.select_related(
            'patient',
            'employee',
            'operating_room',
            'medication',
            'preop_card',
            'surgery_request',
        ).prefetch_related('team_members__employee'),
        pk=plan_id,
    )
    protocol = getattr(plan, 'protocol', None)
    was_transferred = protocol.transferred_to_recovery if protocol else False

    initial = {}
    if not protocol:
        now_local = timezone.localtime(timezone.now()).replace(second=0, microsecond=0)
        initial = {
            'employee': plan.employee,
            'tactic': plan.planned_course,
            'actual_start': now_local.strftime('%Y-%m-%dT%H:%M'),
            'anesthesia_notes': f'{plan.preop_card.anesthesia_type}, риск {plan.preop_card.asa_risk}. Индукция и мониторинг стабильны.',
            'materials_used': f'{plan.medication.name} (1 {plan.medication.unit})' if plan.medication else 'Стандартный хирургический уклад',
        }

    form = SurgeryProtocolForm(request.POST or None, instance=protocol, initial=initial)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            prot = form.save(commit=False)
            prot.surgery_plan = plan
            prot.save()

            if prot.transferred_to_recovery:
                plan.surgery_request.status = SurgeryRequest.Status.COMPLETED
                plan.surgery_request.save(update_fields=['status'])
                if plan.operating_room:
                    plan.operating_room.status = OperatingRoom.Status.SANITATION
                    plan.operating_room.save(update_fields=['status'])
                if not was_transferred and plan.medication and plan.medication.stock_quantity > 0:
                    plan.medication.stock_quantity -= 1
                    plan.medication.save(update_fields=['stock_quantity'])
                messages.success(
                    request,
                    f'Протокол операции №{prot.id} оформлен, материалы учтены, пациент переведён в палату послеоперационного наблюдения.',
                )
            else:
                plan.surgery_request.status = SurgeryRequest.Status.IN_PROGRESS
                plan.surgery_request.save(update_fields=['status'])
                if plan.operating_room:
                    plan.operating_room.status = OperatingRoom.Status.OCCUPIED
                    plan.operating_room.save(update_fields=['status'])
                messages.success(
                    request,
                    f'Данные о ходе операции и этапах чек-листа ВОЗ сохранены (протокол №{prot.id}).',
                )
        return redirect('surgery_execution', plan_id=plan.id)

    intraop_observations = Observation.objects.filter(
        patient=plan.patient,
        surgery_plan=plan,
    ).select_related('recorded_by').order_by('-measured_at')[:10]

    return render(
        request,
        'surgery/surgery_execution.html',
        {
            'plan': plan,
            'protocol': protocol,
            'form': form,
            'intraop_observations': intraop_observations,
        },
    )


# -------------------- Послеоперационное наблюдение, Осложнения и Выписка --------------------


@mis_login_required
def observation_list(request):
    only_complications = request.GET.get('complications') == '1'
    period_filter = request.GET.get('period', '')

    qs = Observation.objects.select_related('patient', 'surgery_plan', 'recorded_by')
    if only_complications:
        qs = qs.filter(is_complication=True)
    if period_filter:
        qs = qs.filter(period=period_filter)

    initial = {}
    if request.GET.get('patient_id'):
        initial['patient'] = request.GET.get('patient_id')
    if request.GET.get('plan_id'):
        initial['surgery_plan'] = request.GET.get('plan_id')

    form = ObservationForm(request.POST or None, initial=initial)
    if request.method == 'POST' and form.is_valid():
        obs = form.save(commit=False)
        obs.recorded_by = request.mis_user.employee
        obs.save()
        if obs.is_complication:
            messages.warning(
                request,
                f'Зафиксировано послеоперационное осложнение ({obs.complication_grade}) и назначена коррекция лечения.',
            )
        else:
            messages.success(request, 'Показатели состояния пациента сохранены в журнале наблюдений.')
        return redirect('observation_list')

    return render(
        request,
        'surgery/observations.html',
        {
            'observations': qs[:100],
            'form': form,
            'only_complications': only_complications,
            'period_filter': period_filter,
            'period_choices': Observation.Period.choices,
        },
    )


@mis_login_required
def discharge_list(request):
    discharges = DischargeSummary.objects.select_related(
        'patient',
        'doctor',
        'surgery_plan',
        'observation',
    )

    initial = {'doctor': request.mis_user.employee}
    if request.GET.get('plan_id'):
        p = SurgeryPlan.objects.filter(pk=request.GET.get('plan_id')).select_related('patient', 'surgery_request').first()
        if p:
            initial['patient'] = p.patient
            initial['surgery_plan'] = p
            initial['final_diagnosis'] = f'{p.surgery_request.diagnosis}. Состояние после операции: {p.surgery_type}.'

    form = DischargeSummaryForm(request.POST or None, initial=initial)
    if request.method == 'POST':
        if request.mis_user.access_level not in ('coordinator', 'surgeon', 'department_doctor'):
            messages.error(request, 'Оформление выписного эпикриза недоступно для вашей роли.')
            return redirect('discharge_list')
        if form.is_valid():
            with transaction.atomic():
                ds = form.save()
                if ds.case_closed and ds.surgery_plan and ds.surgery_plan.surgery_request:
                    ds.surgery_plan.surgery_request.status = SurgeryRequest.Status.DISCHARGED
                    ds.surgery_plan.surgery_request.save(update_fields=['status'])
            messages.success(
                request,
                f'Выписной эпикриз №{ds.id} оформлен, история болезни пациента «{ds.patient.full_name}» закрыта.',
            )
            return redirect('discharge_list')

    return render(
        request,
        'surgery/discharges.html',
        {'discharges': discharges, 'form': form},
    )


# -------------------- Справочники ресурсов оперблока --------------------


@mis_login_required
def resources_view(request):
    rooms = OperatingRoom.objects.select_related('equipment').all()
    equipment_list = Equipment.objects.all()
    medications = Medication.objects.all()
    employees = Employee.objects.prefetch_related('mis_accounts').all()

    room_form = OperatingRoomForm()
    eq_form = EquipmentForm()
    med_form = MedicationForm()
    emp_form = EmployeeForm()

    if request.method == 'POST':
        if request.mis_user.access_level != 'coordinator':
            messages.error(request, 'Ведение справочников ресурсов оперблока доступно только координатору.')
            return redirect('resources_view')

        form_type = request.POST.get('form_type')
        if form_type == 'room':
            room_form = OperatingRoomForm(request.POST)
            if room_form.is_valid():
                room_form.save()
                messages.success(request, 'Операционная добавлена в реестр оперблока.')
                return redirect('resources_view')
        elif form_type == 'equipment':
            eq_form = EquipmentForm(request.POST)
            if eq_form.is_valid():
                eq_form.save()
                messages.success(request, 'Оборудование зарегистрировано в реестре.')
                return redirect('resources_view')
        elif form_type == 'medication':
            med_form = MedicationForm(request.POST)
            if med_form.is_valid():
                med_form.save()
                messages.success(request, 'Медикамент / расходный набор добавлен в справочник.')
                return redirect('resources_view')
        elif form_type == 'employee':
            emp_form = EmployeeForm(request.POST)
            if emp_form.is_valid():
                emp_form.save()
                messages.success(request, 'Сотрудник добавлен в штат оперблока.')
                return redirect('resources_view')

    return render(
        request,
        'surgery/resources.html',
        {
            'rooms': rooms,
            'equipment_list': equipment_list,
            'medications': medications,
            'employees': employees,
            'room_form': room_form,
            'eq_form': eq_form,
            'med_form': med_form,
            'emp_form': emp_form,
        },
    )


@mis_role_required('coordinator')
@require_POST
def toggle_equipment_readiness(request, eq_id):
    eq = get_object_or_404(Equipment, pk=eq_id)
    eq.readiness = not eq.readiness
    eq.save(update_fields=['readiness'])
    state = 'готово к работе' if eq.readiness else 'переведено на ТО / ремонт'
    messages.info(request, f'Оборудование «{eq.name}» [{eq.inventory_number}]: {state}.')
    return redirect('resources_view')


@mis_role_required('coordinator')
@require_POST
def update_room_status(request, room_id):
    room = get_object_or_404(OperatingRoom, pk=room_id)
    new_status = request.POST.get('status')
    if new_status in dict(OperatingRoom.Status.choices):
        room.status = new_status
        room.save(update_fields=['status'])
        messages.success(request, f'Статус «{room.name}» обновлён: {room.get_status_display()}.')
    return redirect('resources_view')


# -------------------- Отчёты и статистика (Q01–Q13) --------------------


@mis_login_required
def reports_view(request):
    reports = get_analytical_reports()
    selected_code = request.GET.get('q', '')
    if selected_code:
        reports_filtered = [r for r in reports if r['code'] == selected_code]
    else:
        reports_filtered = reports

    return render(
        request,
        'surgery/reports.html',
        {
            'all_reports': reports,
            'reports': reports_filtered,
            'selected_code': selected_code,
        },
    )
