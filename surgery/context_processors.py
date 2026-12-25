"""Контекстный процессор боковой навигации и счётчиков для всех шаблонов МИС."""

from .models import (
    DischargeSummary,
    Equipment,
    Observation,
    OperatingRoom,
    PreopCard,
    ScheduleEntry,
    SurgeryPlan,
    SurgeryProtocol,
    SurgeryRequest,
)


def mis_navigation(request):
    user = getattr(request, 'mis_user', None)
    if not user:
        return {'mis_user': None}

    role = user.access_level
    counts = {
        'new_requests': SurgeryRequest.objects.filter(
            status__in=[SurgeryRequest.Status.NEW, SurgeryRequest.Status.EXAMINING]
        ).count(),
        'pending_preop': PreopCard.objects.filter(is_approved=False).count(),
        'unscheduled_plans': SurgeryPlan.objects.filter(
            schedule_entries__isnull=True
        ).distinct().count(),
        'active_schedule': ScheduleEntry.objects.filter(is_actual=True).count(),
        'active_surgeries': SurgeryRequest.objects.filter(
            status=SurgeryRequest.Status.IN_PROGRESS
        ).count(),
        'complications_count': Observation.objects.filter(is_complication=True).count(),
        'broken_equipment': Equipment.objects.filter(readiness=False).count(),
        'rooms_total': OperatingRoom.objects.count(),
        'protocols_total': SurgeryProtocol.objects.count(),
        'discharges_total': DischargeSummary.objects.count(),
    }

    return {
        'mis_user': user,
        'mis_role': role,
        'nav_counts': counts,
        'can_manage_resources': role == 'coordinator',
        'can_plan_surgery': role in ('coordinator', 'surgeon'),
        'can_anesthesia': role in ('coordinator', 'anesthesiologist'),
        'can_operate': role in ('coordinator', 'surgeon', 'anesthesiologist'),
        'can_discharge': role in ('coordinator', 'surgeon', 'department_doctor'),
    }
