from django.contrib import admin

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


@admin.register(Patient)
class PatientAdmin(admin.ModelAdmin):
    list_display = ('id', 'full_name', 'birth_date', 'gender', 'blood_group', 'snils', 'oms_policy')
    search_fields = ('full_name', 'snils', 'oms_policy')
    list_filter = ('gender', 'blood_group')


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = ('id', 'full_name', 'position', 'department', 'is_on_duty')
    list_filter = ('position', 'department', 'is_on_duty')
    search_fields = ('full_name', 'position')


@admin.register(MisUser)
class MisUserAdmin(admin.ModelAdmin):
    list_display = ('login', 'employee', 'access_level', 'last_login')
    list_filter = ('access_level',)
    search_fields = ('login', 'employee__full_name')


@admin.register(Medication)
class MedicationAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'active_substance', 'access_level', 'stock_quantity', 'unit')
    list_filter = ('access_level', 'category')
    search_fields = ('name', 'active_substance')


@admin.register(Equipment)
class EquipmentAdmin(admin.ModelAdmin):
    list_display = ('id', 'inventory_number', 'name', 'type', 'readiness', 'maintenance_due_date')
    list_filter = ('readiness', 'type')
    search_fields = ('inventory_number', 'name')


@admin.register(OperatingRoom)
class OperatingRoomAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'profile', 'equipment', 'status')
    list_filter = ('status', 'profile')


@admin.register(SurgeryRequest)
class SurgeryRequestAdmin(admin.ModelAdmin):
    list_display = ('id', 'patient', 'urgency', 'status', 'submitted_at', 'referring_department')
    list_filter = ('urgency', 'status')
    search_fields = ('patient__full_name', 'diagnosis', 'referral_number')


@admin.register(PreopCard)
class PreopCardAdmin(admin.ModelAdmin):
    list_display = ('id', 'patient', 'surgery_request', 'asa_risk', 'anesthesia_type', 'is_approved')
    list_filter = ('asa_risk', 'is_approved')


class SurgeryTeamMemberInline(admin.TabularInline):
    model = SurgeryTeamMember
    extra = 1


@admin.register(SurgeryPlan)
class SurgeryPlanAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'surgery_type',
        'patient',
        'employee',
        'urgency',
        'planned_duration',
        'informed_consent',
        'resources_approved',
    )
    list_filter = ('urgency', 'informed_consent', 'resources_approved')
    inlines = [SurgeryTeamMemberInline]


@admin.register(ScheduleEntry)
class ScheduleEntryAdmin(admin.ModelAdmin):
    list_display = ('id', 'operating_room', 'surgery_plan', 'planned_start', 'planned_end', 'is_actual', 'is_published')
    list_filter = ('operating_room', 'is_actual', 'is_published')


@admin.register(SurgeryTeamMember)
class SurgeryTeamMemberAdmin(admin.ModelAdmin):
    list_display = ('id', 'surgery_plan', 'employee', 'role_in_team', 'confirmation_status', 'notified_at')
    list_filter = ('role_in_team', 'confirmation_status')


@admin.register(SurgeryProtocol)
class SurgeryProtocolAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'surgery_plan',
        'employee',
        'actual_start',
        'actual_end',
        'sign_in_passed',
        'time_out_passed',
        'sign_out_passed',
    )


@admin.register(Observation)
class ObservationAdmin(admin.ModelAdmin):
    list_display = ('id', 'patient', 'period', 'indicator', 'value', 'is_complication', 'complication_grade', 'measured_at')
    list_filter = ('period', 'is_complication', 'complication_grade')


@admin.register(DischargeSummary)
class DischargeSummaryAdmin(admin.ModelAdmin):
    list_display = ('id', 'patient', 'doctor', 'discharge_date', 'discharge_condition', 'case_closed')
    list_filter = ('case_closed', 'discharge_condition')
