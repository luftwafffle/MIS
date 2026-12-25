"""Формы ввода и валидации данных всех разделов МИС."""

from django import forms
from django.core.exceptions import ValidationError

from .models import (
    DischargeSummary,
    Employee,
    Equipment,
    Medication,
    Observation,
    OperatingRoom,
    Patient,
    PreopCard,
    SurgeryPlan,
    SurgeryProtocol,
    SurgeryRequest,
    SurgeryTeamMember,
)


class StyledFormMixin:
    """Единообразное оформление полей форм."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                widget.attrs.setdefault('class', 'form-checkbox')
            else:
                widget.attrs.setdefault('class', 'form-control')


class PatientForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Patient
        fields = [
            'full_name',
            'birth_date',
            'gender',
            'blood_group',
            'snils',
            'oms_policy',
            'contacts',
            'allergies',
        ]
        widgets = {
            'birth_date': forms.DateInput(attrs={'type': 'date'}),
            'allergies': forms.Textarea(attrs={'rows': 2}),
        }


class SurgeryRequestForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = SurgeryRequest
        fields = [
            'patient',
            'urgency',
            'diagnosis',
            'referral_number',
            'referring_department',
            'comment',
        ]
        widgets = {
            'diagnosis': forms.Textarea(attrs={'rows': 2, 'placeholder': 'Например: K80.1 Калькулёзный холецистит'}),
            'comment': forms.Textarea(attrs={'rows': 2}),
        }


class PreopCardForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = PreopCard
        fields = [
            'examinations_prescribed',
            'lab_results',
            'surgeon_exam',
            'anesthesiologist_exam',
            'asa_risk',
            'anesthesia_type',
            'is_approved',
        ]
        widgets = {
            'examinations_prescribed': forms.Textarea(attrs={'rows': 2}),
            'lab_results': forms.Textarea(attrs={'rows': 3}),
            'surgeon_exam': forms.Textarea(attrs={'rows': 3}),
            'anesthesiologist_exam': forms.Textarea(attrs={'rows': 3}),
        }

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('is_approved'):
            if not (cleaned.get('lab_results') or '').strip():
                raise ValidationError('Нельзя утвердить допуск к операции без заполненных результатов обследования.')
            if not (cleaned.get('surgeon_exam') or '').strip():
                raise ValidationError('Нельзя утвердить предоперационную карту без заключения хирурга.')
            if not (cleaned.get('anesthesiologist_exam') or '').strip():
                raise ValidationError('Нельзя утвердить предоперационную карту без осмотра анестезиолога.')
        return cleaned


class SurgeryPlanForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = SurgeryPlan
        fields = [
            'surgery_request',
            'employee',
            'surgery_type',
            'urgency',
            'planned_duration',
            'operating_room',
            'required_equipment',
            'medication',
            'blood_components_needed',
            'planned_course',
            'informed_consent',
            'resources_approved',
        ]
        widgets = {
            'planned_course': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['employee'].queryset = Employee.objects.filter(
            position__icontains='хирург'
        ) | Employee.objects.all()
        if not self.instance.pk:
            self.fields['surgery_request'].queryset = SurgeryRequest.objects.filter(
                surgery_plan__isnull=True
            ).exclude(status=SurgeryRequest.Status.CANCELLED).select_related('patient')

    def clean(self):
        cleaned = super().clean()
        req = cleaned.get('surgery_request') or self.instance.surgery_request
        if req:
            card = getattr(req, 'preop_card', None)
            if not card:
                raise ValidationError('Для заявки ещё не создана предоперационная карта.')
            if not card.is_approved and req.urgency != SurgeryRequest.Urgency.EMERGENCY:
                raise ValidationError(
                    'Для плановой или срочной операции необходимо сначала утвердить допуск в предоперационной карте.'
                )
        duration = cleaned.get('planned_duration')
        if duration is not None and duration <= 0:
            raise ValidationError('Плановая длительность операции должна быть положительной.')
        return cleaned


class ScheduleSlotCheckForm(StyledFormMixin, forms.Form):
    surgery_plan = forms.ModelChoiceField(
        label='План операции',
        queryset=SurgeryPlan.objects.select_related('patient', 'employee').all(),
    )
    operating_room = forms.ModelChoiceField(
        label='Операционная',
        queryset=OperatingRoom.objects.all(),
    )
    planned_start = forms.DateTimeField(
        label='Плановое начало операции',
        widget=forms.DateTimeInput(attrs={'type': 'datetime-local'}, format='%Y-%m-%dT%H:%M'),
        input_formats=['%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M'],
    )


class TeamMemberForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = SurgeryTeamMember
        fields = ['employee', 'role_in_team', 'note']


class SurgeryProtocolForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = SurgeryProtocol
        fields = [
            'employee',
            'sign_in_passed',
            'anesthesia_notes',
            'time_out_passed',
            'tactic',
            'actual_start',
            'actual_end',
            'course_description',
            'blood_loss',
            'materials_used',
            'special_events',
            'sign_out_passed',
            'transferred_to_recovery',
        ]
        widgets = {
            'actual_start': forms.DateTimeInput(attrs={'type': 'datetime-local'}, format='%Y-%m-%dT%H:%M'),
            'actual_end': forms.DateTimeInput(attrs={'type': 'datetime-local'}, format='%Y-%m-%dT%H:%M'),
            'anesthesia_notes': forms.Textarea(attrs={'rows': 2}),
            'tactic': forms.Textarea(attrs={'rows': 2}),
            'course_description': forms.Textarea(attrs={'rows': 4}),
            'materials_used': forms.Textarea(attrs={'rows': 2}),
            'special_events': forms.Textarea(attrs={'rows': 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['actual_start'].input_formats = ['%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M']
        self.fields['actual_end'].input_formats = ['%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M']

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get('actual_start')
        end = cleaned.get('actual_end')
        if start and end and end < start:
            raise ValidationError('Фактическое окончание операции не может быть раньше её начала.')
        if cleaned.get('transferred_to_recovery'):
            if not (cleaned.get('sign_in_passed') and cleaned.get('time_out_passed') and cleaned.get('sign_out_passed')):
                raise ValidationError(
                    'Завершение операции и перевод пациента в палату пробуждения невозможны без прохождения всех этапов чек-листа ВОЗ: Sign In, Time Out и Sign Out.'
                )
            if not end:
                raise ValidationError('Укажите фактическое время окончания операции перед переводом пациента.')
        return cleaned


class ObservationForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Observation
        fields = [
            'patient',
            'surgery_plan',
            'period',
            'indicator',
            'value',
            'is_complication',
            'complication_grade',
            'treatment_correction',
        ]
        widgets = {
            'treatment_correction': forms.Textarea(attrs={'rows': 2}),
        }

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('is_complication') and not cleaned.get('complication_grade'):
            raise ValidationError('При фиксации осложнения укажите его класс по шкале Clavien-Dindo.')
        return cleaned


class DischargeSummaryForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = DischargeSummary
        fields = [
            'patient',
            'surgery_plan',
            'observation',
            'final_diagnosis',
            'discharge_date',
            'discharge_condition',
            'recommendations',
            'doctor',
            'case_closed',
        ]
        widgets = {
            'discharge_date': forms.DateInput(attrs={'type': 'date'}),
            'final_diagnosis': forms.Textarea(attrs={'rows': 2}),
            'recommendations': forms.Textarea(attrs={'rows': 3}),
        }


class OperatingRoomForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = OperatingRoom
        fields = ['name', 'profile', 'equipment', 'status']


class EquipmentForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Equipment
        fields = ['inventory_number', 'name', 'type', 'readiness', 'maintenance_due_date']
        widgets = {
            'maintenance_due_date': forms.DateInput(attrs={'type': 'date'}),
        }


class MedicationForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Medication
        fields = ['name', 'active_substance', 'category', 'access_level', 'stock_quantity', 'unit']


class EmployeeForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Employee
        fields = ['full_name', 'position', 'specialization', 'department', 'is_on_duty']
