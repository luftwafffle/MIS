"""
Автоматические тесты бизнес-логики, клинических ограничений, проверки доступности ресурсов
и разграничения доступа по ролям в ИС планирования и сопровождения хирургических операций.
"""

from datetime import date, timedelta

from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .forms import PreopCardForm, SurgeryProtocolForm
from .models import (
    Employee,
    Equipment,
    Medication,
    Observation,
    OperatingRoom,
    Patient,
    PreopCard,
    ScheduleEntry,
    SurgeryPlan,
    SurgeryRequest,
)
from .services import check_resource_availability, get_analytical_reports


class SurgicalMisWorkflowTests(TestCase):
    def setUp(self):
        call_command('seed_mis')
        self.client = Client()

    def _login_as(self, login: str, password: str = 'mis2026'):
        resp = self.client.post(reverse('login'), {'login': login, 'password': password})
        self.assertEqual(resp.status_code, 302)

    def test_preop_approval_requires_lab_and_both_exams(self):
        """Утверждение допуска в предоп. карте невозможно без анализов, осмотра хирурга и анестезиолога."""
        unapproved_card = PreopCard.objects.filter(is_approved=False).first()
        self.assertIsNotNone(unapproved_card)

        form = PreopCardForm(
            data={
                'examinations_prescribed': unapproved_card.examinations_prescribed,
                'lab_results': unapproved_card.lab_results,
                'surgeon_exam': unapproved_card.surgeon_exam,
                'anesthesiologist_exam': '',
                'asa_risk': 'ASA II',
                'anesthesia_type': 'ЭТН (общая эндотрахеальная)',
                'is_approved': True,
            },
            instance=unapproved_card,
        )
        self.assertFalse(form.is_valid())

        form_ok = PreopCardForm(
            data={
                'examinations_prescribed': unapproved_card.examinations_prescribed,
                'lab_results': 'ОАК и биохимия в норме',
                'surgeon_exam': 'Показано оперативное лечение',
                'anesthesiologist_exam': 'Допущен, риск ASA II',
                'asa_risk': 'ASA II',
                'anesthesia_type': 'ЭТН (общая эндотрахеальная)',
                'is_approved': True,
            },
            instance=unapproved_card,
        )
        self.assertTrue(form_ok.is_valid())

    def test_resource_availability_detects_conflicts_and_offers_alternatives(self):
        """Проверка доступности выявляет занятость зала/неисправность оборудования/конфликт бригады и предлагает альтернативы."""
        existing_entry = ScheduleEntry.objects.filter(is_actual=True, surgery_plan__isnull=False).first()
        self.assertIsNotNone(existing_entry)

        unscheduled_plan = SurgeryPlan.objects.filter(schedule_entries__isnull=True).first()
        self.assertIsNotNone(unscheduled_plan)

        conflict_res = check_resource_availability(
            plan=unscheduled_plan,
            operating_room=existing_entry.operating_room,
            planned_start=existing_entry.planned_start,
        )
        self.assertFalse(conflict_res['is_available'])
        self.assertFalse(conflict_res['room_ok'])
        self.assertTrue(len(conflict_res['alternatives']) >= 1)

        maint_room = OperatingRoom.objects.filter(status=OperatingRoom.Status.MAINTENANCE).first()
        free_time = existing_entry.planned_start + timedelta(days=5)
        maint_res = check_resource_availability(
            plan=unscheduled_plan,
            operating_room=maint_room,
            planned_start=free_time,
        )
        self.assertFalse(maint_res['is_available'])
        self.assertFalse(maint_res['room_ok'])
        self.assertFalse(maint_res['equipment_ok'])

        alt = conflict_res['alternatives'][0]
        ok_res = check_resource_availability(
            plan=unscheduled_plan,
            operating_room=alt['operating_room'],
            planned_start=alt['planned_start'],
        )
        self.assertTrue(ok_res['is_available'])

    def test_who_safety_checklist_enforced_before_transfer_and_stock_deducted(self):
        """Нельзя завершить операцию без всех 3 этапов чек-листа ВОЗ (Sign In, Time Out, Sign Out); при завершении списывается материал."""
        plan = SurgeryPlan.objects.filter(protocol__isnull=True).first()
        self.assertIsNotNone(plan)
        initial_stock = plan.medication.stock_quantity
        now = timezone.localtime(timezone.now()).replace(second=0, microsecond=0)

        bad_form = SurgeryProtocolForm(
            data={
                'employee': plan.employee_id,
                'sign_in_passed': True,
                'time_out_passed': True,
                'sign_out_passed': False,
                'tactic': 'Лапаротомия',
                'actual_start': (now - timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M'),
                'actual_end': now.strftime('%Y-%m-%dT%H:%M'),
                'course_description': 'Ход операции без осложнений',
                'blood_loss': '80 мл',
                'transferred_to_recovery': True,
            }
        )
        self.assertFalse(bad_form.is_valid())

        self._login_as('surgeon1')
        resp = self.client.post(
            reverse('surgery_execution', args=[plan.id]),
            data={
                'employee': plan.employee_id,
                'sign_in_passed': 'on',
                'time_out_passed': 'on',
                'sign_out_passed': 'on',
                'anesthesia_notes': 'ЭТН стабильно',
                'tactic': plan.planned_course,
                'actual_start': (now - timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M'),
                'actual_end': now.strftime('%Y-%m-%dT%H:%M'),
                'course_description': 'Выполнена пластика и гемостаз.',
                'blood_loss': '90 мл',
                'materials_used': '1 комплект',
                'special_events': 'Нет',
                'transferred_to_recovery': 'on',
            },
        )
        self.assertEqual(resp.status_code, 302)
        plan.refresh_from_db()
        plan.medication.refresh_from_db()
        self.assertTrue(hasattr(plan, 'protocol'))
        self.assertEqual(plan.surgery_request.status, SurgeryRequest.Status.COMPLETED)
        self.assertEqual(plan.medication.stock_quantity, initial_stock - 1)

    def test_role_based_access_control(self):
        """Разграничение доступа — врач отделения не может менять готовность оборудования."""
        self._login_as('doctor1')
        eq = Equipment.objects.first()
        initial_readiness = eq.readiness
        resp = self.client.post(reverse('toggle_equipment_readiness', args=[eq.id]))
        self.assertEqual(resp.status_code, 302)
        eq.refresh_from_db()
        self.assertEqual(eq.readiness, initial_readiness)

    def test_all_13_analytical_reports_and_pages_render(self):
        """Все 13 аналитических отчётов и все страницы веб-интерфейса открываются со статусом 200."""
        reports = get_analytical_reports()
        self.assertEqual(len(reports), 13)

        self._login_as('coordinator')
        for url_name in [
            'dashboard',
            'patient_list',
            'request_list',
            'preop_list',
            'plan_list',
            'schedule_view',
            'resources_view',
            'protocol_list',
            'observation_list',
            'discharge_list',
            'reports_view',
        ]:
            resp = self.client.get(reverse(url_name))
            self.assertEqual(resp.status_code, 200, f'Страница {url_name} вернула код {resp.status_code}')

        patient = Patient.objects.first()
        card = PreopCard.objects.first()
        plan = SurgeryPlan.objects.first()
        for detail_url in [
            reverse('patient_detail', args=[patient.id]),
            reverse('preop_detail', args=[card.id]),
            reverse('plan_detail', args=[plan.id]),
            reverse('surgery_execution', args=[plan.id]),
        ]:
            resp = self.client.get(detail_url)
            self.assertEqual(resp.status_code, 200, f'Детальная страница {detail_url} вернула код {resp.status_code}')

    def test_full_end_to_end_patient_journey(self):
        """Сквозной клинический маршрут от регистрации пациента до выписного эпикриза."""
        self._login_as('coordinator')

        resp = self.client.post(
            reverse('patient_list'),
            data={
                'full_name': 'Тестов Виктор Петрович',
                'birth_date': '1980-05-20',
                'gender': 'М',
                'blood_group': 'O(I) Rh+',
                'snils': '999-888-777 66',
                'oms_policy': '7799887766554433',
                'contacts': '+7 (999) 000-11-22',
                'allergies': 'Не отягощён',
            },
        )
        self.assertEqual(resp.status_code, 302)
        new_patient = Patient.objects.get(snils='999-888-777 66')

        resp = self.client.post(
            reverse('request_list'),
            data={
                'patient': new_patient.id,
                'urgency': 'planned',
                'diagnosis': 'K80.2 Камни желчного пузыря без холецистита',
                'referral_number': 'ТЕСТ-001',
                'referring_department': 'Хирургическое отделение №1',
                'comment': 'Плановая госпитализация',
            },
        )
        self.assertEqual(resp.status_code, 302)
        sreq = SurgeryRequest.objects.get(patient=new_patient)
        card = sreq.preop_card

        resp = self.client.post(
            reverse('preop_detail', args=[card.id]),
            data={
                'examinations_prescribed': card.examinations_prescribed,
                'lab_results': 'Все показатели в пределах референса',
                'surgeon_exam': 'Показана плановая ЛХЭ',
                'anesthesiologist_exam': 'Риск ASA I, ЭТН',
                'asa_risk': 'ASA I',
                'anesthesia_type': 'ЭТН (общая эндотрахеальная)',
                'is_approved': 'on',
            },
        )
        self.assertEqual(resp.status_code, 302)
        card.refresh_from_db()
        self.assertTrue(card.is_approved)

        surgeon = Employee.objects.filter(position__icontains='хирург').first()
        room = OperatingRoom.objects.filter(status=OperatingRoom.Status.AVAILABLE).first()
        med = Medication.objects.first()
        resp = self.client.post(
            reverse('plan_list'),
            data={
                'surgery_request': sreq.id,
                'employee': surgeon.id,
                'surgery_type': 'Плановая лапароскопическая холецистэктомия',
                'urgency': 'planned',
                'planned_duration': 60,
                'operating_room': room.id,
                'required_equipment': '',
                'medication': med.id,
                'blood_components_needed': 'Не требуется',
                'planned_course': 'Стандартный доступ',
                'informed_consent': 'on',
                'resources_approved': 'on',
            },
        )
        self.assertEqual(resp.status_code, 302)
        plan = SurgeryPlan.objects.get(surgery_request=sreq)

        slot_dt = (timezone.localtime(timezone.now()) + timedelta(days=3)).replace(hour=10, minute=0)
        resp = self.client.post(
            reverse('schedule_view'),
            data={
                'surgery_plan': plan.id,
                'operating_room': room.id,
                'planned_start': slot_dt.strftime('%Y-%m-%dT%H:%M'),
                'action': 'book',
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(ScheduleEntry.objects.filter(surgery_plan=plan, is_actual=True).exists())

        resp = self.client.post(
            reverse('observation_list'),
            data={
                'patient': new_patient.id,
                'surgery_plan': plan.id,
                'period': 'early_postop',
                'indicator': 'Болевой синдром по ВАШ',
                'value': '5 баллов',
                'is_complication': 'on',
                'complication_grade': 'Clavien-Dindo I',
                'treatment_correction': 'Кеторолак 30 мг в/м',
            },
        )
        self.assertEqual(resp.status_code, 302)
        obs = Observation.objects.filter(patient=new_patient).first()
        self.assertIsNotNone(obs)

        resp = self.client.post(
            reverse('discharge_list'),
            data={
                'patient': new_patient.id,
                'surgery_plan': plan.id,
                'observation': obs.id,
                'final_diagnosis': 'K80.2 Выздоровление после ЛХЭ',
                'discharge_date': date.today().isoformat(),
                'discharge_condition': 'Выздоровление',
                'recommendations': 'Диета №5',
                'doctor': surgeon.id,
                'case_closed': 'on',
            },
        )
        self.assertEqual(resp.status_code, 302)
        sreq.refresh_from_db()
        self.assertEqual(sreq.status, SurgeryRequest.Status.DISCHARGED)
