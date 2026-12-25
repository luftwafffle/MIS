"""
Команда наполнения базы данных учебным демонстрационным набором данных.
Все даты вычисляются относительно текущего дня/времени, чтобы расписание,
мониторинг за 72 часа и аналитические отчёты были актуальны в любой день запуска.
"""

from datetime import date, timedelta

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from surgery.models import (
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


class Command(BaseCommand):
    help = 'Наполняет БД МИС демонстрационными данными для всех разделов операционного блока.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--if-empty',
            action='store_true',
            help='Выполнить наполнение только если таблица patients пуста.',
        )
        parser.add_argument(
            '--reset',
            action='store_true',
            help='Очистить существующие данные МИС перед наполнением.',
        )

    @transaction.atomic
    def handle(self, *args, **options):
        if options['if_empty'] and Patient.objects.exists():
            self.stdout.write(self.style.NOTICE('База данных уже содержит данные — пропуск seed_mis.'))
            return

        if options['reset']:
            DischargeSummary.objects.all().delete()
            Observation.objects.all().delete()
            SurgeryProtocol.objects.all().delete()
            ScheduleEntry.objects.all().delete()
            SurgeryTeamMember.objects.all().delete()
            SurgeryPlan.objects.all().delete()
            PreopCard.objects.all().delete()
            SurgeryRequest.objects.all().delete()
            OperatingRoom.objects.all().delete()
            Equipment.objects.all().delete()
            Medication.objects.all().delete()
            MisUser.objects.all().delete()
            Employee.objects.all().delete()
            Patient.objects.all().delete()

        if Patient.objects.exists():
            self.stdout.write(self.style.WARNING('Данные уже присутствуют. Используйте --reset для пересоздания.'))
            return

        now_raw = timezone.now()
        tz = timezone.get_current_timezone()
        now = now_raw.replace(minute=0, second=0, microsecond=0)
        today = timezone.localtime(now_raw, tz).date()
        # Следующий операционный день с дневными слотами 08:00..20:00 для наглядного таймлайна Гантта
        op_day_base = timezone.make_aware(
            timezone.datetime.combine(today + timedelta(days=1), timezone.datetime.min.time()),
            tz,
        )

        # 1. Django superuser для /admin/
        if not User.objects.filter(username='admin').exists():
            User.objects.create_superuser('admin', 'admin@mis.local', 'admin123')

        # 2. Сотрудники ЛПУ (10 специалистов)
        emp_coord = Employee.objects.create(
            full_name='Громов Сергей Викторович',
            position='Координатор операционного блока',
            specialization='Организация здравоохранения, высшая категория',
            department='Операционный блок',
            is_on_duty=True,
        )
        emp_surg1 = Employee.objects.create(
            full_name='Белов Андрей Николаевич',
            position='Ведущий хирург',
            specialization='Абдоминальная и эндовидеохирургия, д.м.н.',
            department='Хирургическое отделение №1',
            is_on_duty=True,
        )
        emp_surg2 = Employee.objects.create(
            full_name='Ковалёва Елена Дмитриевна',
            position='Врач-хирург',
            specialization='Гепатобилиарная и неотложная хирургия, к.м.н.',
            department='Хирургическое отделение №1',
            is_on_duty=True,
        )
        emp_surg3 = Employee.objects.create(
            full_name='Тарасов Максим Игоревич',
            position='Хирург-травматолог',
            specialization='Травматология и эндопротезирование, высшая категория',
            department='Травматолого-ортопедическое отделение',
            is_on_duty=True,
        )
        emp_surg_off = Employee.objects.create(
            full_name='Орлов Денис Павлович',
            position='Сосудистый хирург',
            specialization='Сердечно-сосудистая хирургия',
            department='Отделение сосудистой хирургии',
            is_on_duty=False,
        )
        emp_anesth1 = Employee.objects.create(
            full_name='Соколова Ирина Владимировна',
            position='Врач анестезиолог-реаниматолог',
            specialization='Анестезиология и ИТ, высшая категория',
            department='ОАР №1',
            is_on_duty=True,
        )
        emp_anesth2 = Employee.objects.create(
            full_name='Мельников Артём Олегович',
            position='Врач анестезиолог-реаниматолог',
            specialization='Регионарная анестезия и мониторинг',
            department='ОАР №1',
            is_on_duty=True,
        )
        emp_nurse1 = Employee.objects.create(
            full_name='Захарова Наталья Юрьевна',
            position='Старшая операционная медсестра',
            specialization='Операционное дело, высшая категория',
            department='Операционный блок',
            is_on_duty=True,
        )
        emp_nurse2 = Employee.objects.create(
            full_name='Кузьмина Алина Сергеевна',
            position='Операционная медсестра',
            specialization='Эндоскопические вмешательства',
            department='Операционный блок',
            is_on_duty=True,
        )
        emp_doc1 = Employee.objects.create(
            full_name='Морозова Ольга Алексеевна',
            position='Лечащий врач хирургического отделения',
            specialization='Общая хирургия',
            department='Хирургическое отделение №1',
            is_on_duty=True,
        )

        # 3. Пользователи МИС (таблица mis_users, единый тестовый пароль mis2026)
        accounts_spec = [
            ('coordinator', emp_coord, MisUser.Role.COORDINATOR),
            ('surgeon1', emp_surg1, MisUser.Role.SURGEON),
            ('surgeon2', emp_surg2, MisUser.Role.SURGEON),
            ('surgeon3', emp_surg3, MisUser.Role.SURGEON),
            ('anesth1', emp_anesth1, MisUser.Role.ANESTHESIOLOGIST),
            ('anesth2', emp_anesth2, MisUser.Role.ANESTHESIOLOGIST),
            ('doctor1', emp_doc1, MisUser.Role.DEPARTMENT_DOCTOR),
        ]
        for login, emp, role in accounts_spec:
            u = MisUser(login=login, employee=emp, access_level=role, last_login=now - timedelta(hours=3))
            u.set_password('mis2026')
            u.save()

        # 4. Оборудование оперблока (6 единиц, включая 1 на ТО)
        eq1 = Equipment.objects.create(
            inventory_number='EQ-OR-1001',
            name='Наркозно-дыхательный аппарат Dräger Perseus A500',
            type='Анестезиологический комплекс',
            readiness=True,
            maintenance_due_date=today + timedelta(days=150),
        )
        eq2 = Equipment.objects.create(
            inventory_number='EQ-OR-1002',
            name='Эндовидеохирургическая стойка Karl Storz Rubina 4K',
            type='Эндоскопическое оборудование',
            readiness=True,
            maintenance_due_date=today + timedelta(days=95),
        )
        eq3 = Equipment.objects.create(
            inventory_number='EQ-OR-1003',
            name='Передвижная рентгеновская С-дуга Siemens Cios Alpha',
            type='Интраоперационная визуализация',
            readiness=True,
            maintenance_due_date=today + timedelta(days=60),
        )
        eq4 = Equipment.objects.create(
            inventory_number='EQ-OR-1004',
            name='Электрохирургический блок Medtronic Valleylab FT10',
            type='Коагуляционное оборудование',
            readiness=True,
            maintenance_due_date=today + timedelta(days=180),
        )
        eq5 = Equipment.objects.create(
            inventory_number='EQ-OR-1005',
            name='Аппарат реинфузии крови Haemonetics Cell Saver Elite+',
            type='Трансфузиологическое оборудование',
            readiness=True,
            maintenance_due_date=today + timedelta(days=45),
        )
        eq_broken = Equipment.objects.create(
            inventory_number='EQ-OR-1006',
            name='Ультразвуковой гармонический скальпель Ethicon GEN11',
            type='УЗ-диссектор',
            readiness=False,
            maintenance_due_date=today - timedelta(days=5),
        )

        # 5. Операционные залы (5 залов)
        room1 = OperatingRoom.objects.create(
            name='Операционная №1 (Плановая абдоминальная)',
            profile='Абдоминальная хирургия',
            equipment=eq1,
            status=OperatingRoom.Status.AVAILABLE,
        )
        room2 = OperatingRoom.objects.create(
            name='Операционная №2 (Эндовидеохирургия)',
            profile='Малоинвазивная хирургия',
            equipment=eq2,
            status=OperatingRoom.Status.RESERVED,
        )
        room3 = OperatingRoom.objects.create(
            name='Операционная №3 (Травматология и ортопедия)',
            profile='Травматология и остеосинтез',
            equipment=eq3,
            status=OperatingRoom.Status.AVAILABLE,
        )
        room4 = OperatingRoom.objects.create(
            name='Операционная №4 (Экстренная круглосуточная)',
            profile='Неотложная хирургия',
            equipment=eq4,
            status=OperatingRoom.Status.AVAILABLE,
        )
        OperatingRoom.objects.create(
            name='Операционная №5 (Ангиохирургия)',
            profile='Сосудистая хирургия',
            equipment=eq_broken,
            status=OperatingRoom.Status.MAINTENANCE,
        )

        # 6. Медикаменты и расходные наборы (8 позиций)
        med_etn = Medication.objects.create(
            name='Анестезиологический набор ЭТН (Севофлуран + Пропофол + Рокуроний)',
            access_level=Medication.AccessLevel.RESTRICTED,
            active_substance='Севофлуран / Пропофол / Рокурония бромид',
            category='Ингаляционная и в/в анестезия',
            stock_quantity=28,
            unit='компл.',
        )
        med_fent = Medication.objects.create(
            name='Фентанил 0,05 мг/мл (интраоперационная анальгезия)',
            access_level=Medication.AccessLevel.NARCOTIC,
            active_substance='Фентанил',
            category='Наркотические анальгетики',
            stock_quantity=35,
            unit='амп.',
        )
        med_spin = Medication.objects.create(
            name='Набор спинальной анестезии (Бупивакаин хэви 0,5% + игла Pencan)',
            access_level=Medication.AccessLevel.RESTRICTED,
            active_substance='Бупивакаин',
            category='Регионарная анестезия',
            stock_quantity=19,
            unit='компл.',
        )
        med_ab = Medication.objects.create(
            name='Цефазолин 2,0 г (периоперационная антибиотикопрофилактика)',
            access_level=Medication.AccessLevel.GENERAL,
            active_substance='Цефазолин',
            category='Антибактериальные препараты',
            stock_quantity=64,
            unit='фл.',
        )
        med_lap = Medication.objects.create(
            name='Уклад лапароскопический (троакары 5/10 мм, клипсы Hem-o-lok, Викрил)',
            access_level=Medication.AccessLevel.GENERAL,
            active_substance='Расходный хирургический материал',
            category='Хирургические расходные наборы',
            stock_quantity=14,
            unit='набор',
        )
        Medication.objects.create(
            name='Транексамовая кислота 50 мг/мл (гемостатический резерв)',
            access_level=Medication.AccessLevel.GENERAL,
            active_substance='Транексамовая кислота',
            category='Гемостатики',
            stock_quantity=8,
            unit='уп.',
        )

        # 7. Пациенты (8 пациентов на разных этапах хирургического маршрута)
        patients_data = [
            ('Смирнов Павел Константинович', date(1972, 4, 15), 'М', '142-558-901 24', '7700001245789012', '+7 (916) 410-22-15', 'A(II) Rh+', 'Гипертоническая болезнь II ст., аллергии отрицает'),
            ('Калинина Марина Сергеевна', date(1985, 9, 23), 'Ж', '138-912-405 11', '7700009834120045', '+7 (926) 518-04-39', 'O(I) Rh+', 'Аллергия на пенициллины (крапивница)'),
            ('Воронцов Илья Андреевич', date(1996, 1, 11), 'М', '165-302-774 88', '7700005561209873', '+7 (903) 741-99-02', 'B(III) Rh+', 'Не отягощён'),
            ('Демидова Галина Петровна', date(1958, 11, 4), 'Ж', '119-845-230 57', '7700003190456721', '+7 (915) 233-68-40', 'A(II) Rh-', 'Сахарный диабет 2 типа (компенсированный), ИМТ 31'),
            ('Абрамов Руслан Тимурович', date(1979, 7, 19), 'М', '151-609-318 42', '7700008472310954', '+7 (985) 602-17-83', 'AB(IV) Rh+', 'Не отягощён'),
            ('Николаева Вера Михайловна', date(1967, 3, 29), 'Ж', '127-440-819 63', '7700006712394810', '+7 (925) 890-45-12', 'O(I) Rh-', 'Варикозная болезнь н/к'),
            ('Федотов Кирилл Евгеньевич', date(1989, 12, 8), 'М', '173-210-654 09', '7700004901283746', '+7 (905) 114-76-58', 'A(II) Rh+', 'Бронхиальная астма ремиссия'),
            ('Лазарева Татьяна Игоревна', date(1992, 6, 17), 'Ж', '184-775-120 95', '7700002389014567', '+7 (916) 908-33-21', 'B(III) Rh+', 'Не отягощён'),
        ]
        patients = [
            Patient.objects.create(
                full_name=fn,
                birth_date=bd,
                gender=g,
                snils=sn,
                oms_policy=oms,
                contacts=cnt,
                blood_group=bg,
                allergies=alg,
                created_at=now - timedelta(days=idx + 1),
            )
            for idx, (fn, bd, g, sn, oms, cnt, bg, alg) in enumerate(patients_data)
        ]

        # --- Случай 1: Полностью завершённый случай + выписной эпикриз ---
        req1 = SurgeryRequest.objects.create(
            patient=patients[0],
            submitted_at=now - timedelta(days=6),
            urgency=SurgeryRequest.Urgency.PLANNED,
            status=SurgeryRequest.Status.DISCHARGED,
            diagnosis='K80.1 Калькулёзный холецистит в стадии ремиссии',
            referral_number='НАП-2026-0841',
            referring_department='Хирургическое отделение №1',
            requested_by=emp_doc1,
        )
        card1 = PreopCard.objects.create(
            patient=patients[0],
            surgery_request=req1,
            lab_results='Hb 144 г/л, лейкоциты 6.4×10⁹/л, билирубин 16 мкмоль/л, МНО 1.02, ЭКГ — синусовый ритм 72 уд/мин.',
            surgeon_exam='Показана плановая лапароскопическая холецистэктомия. Противопоказаний нет.',
            anesthesiologist_exam='Дыхательные пути Mallampati I, гемодинамика стабильная, АД 130/80.',
            asa_risk='ASA II',
            anesthesia_type='ЭТН (общая эндотрахеальная)',
            is_approved=True,
            approved_at=now - timedelta(days=5),
        )
        plan1 = SurgeryPlan.objects.create(
            employee=emp_surg1,
            patient=patients[0],
            surgery_request=req1,
            preop_card=card1,
            medication=med_lap,
            required_equipment=eq2,
            operating_room=room2,
            surgery_type='Лапароскопическая холецистэктомия',
            urgency=SurgeryRequest.Urgency.PLANNED,
            planned_duration=75,
            planned_course='Четырёхпортовый доступ, выделение элементов треугольника Кало, клипирование пузырного протока и артерии.',
            informed_consent=True,
            consent_signed_at=now - timedelta(days=5),
            resources_approved=True,
        )
        for emp, role in [
            (emp_surg1, SurgeryTeamMember.TeamRole.LEAD_SURGEON),
            (emp_surg2, SurgeryTeamMember.TeamRole.ASSISTANT),
            (emp_anesth1, SurgeryTeamMember.TeamRole.ANESTHESIOLOGIST),
            (emp_nurse1, SurgeryTeamMember.TeamRole.SCRUB_NURSE),
        ]:
            SurgeryTeamMember.objects.create(
                surgery_plan=plan1,
                employee=emp,
                role_in_team=role,
                notified_at=now - timedelta(days=5),
                confirmation_status=SurgeryTeamMember.Confirmation.CONFIRMED,
            )
        ScheduleEntry.objects.create(
            operating_room=room2,
            surgery_plan=plan1,
            planned_start=now - timedelta(days=4, hours=2),
            planned_end=now - timedelta(days=4, hours=0, minutes=45),
            is_actual=False,
            is_published=True,
            slot_check_note='Операция проведена по графику.',
        )
        SurgeryProtocol.objects.create(
            employee=emp_surg1,
            surgery_plan=plan1,
            sign_in_passed=True,
            time_out_passed=True,
            sign_out_passed=True,
            anesthesia_notes='Индукция пропофол 160 мг, фентанил 0.2 мг, рокуроний 50 мг. ИВЛ, севофлуран 1.8 об%.',
            tactic='Стандартная 4-троакарная лапароскопическая холецистэктомия.',
            actual_start=now - timedelta(days=4, hours=2),
            actual_end=now - timedelta(days=4, hours=0, minutes=50),
            course_description='Желчный пузырь 9×4 см, конкременты до 14 мм. Пузырный проток и артерия раздельно клипированы Hem-o-lok. Гемостаз сухой.',
            blood_loss='50 мл',
            materials_used='Уклад лапароскопический — 1 шт., клипсы Hem-o-lok — 4 шт., Цефазолин 2 г.',
            transferred_to_recovery=True,
        )
        obs1_final = Observation.objects.create(
            patient=patients[0],
            surgery_plan=plan1,
            recorded_by=emp_doc1,
            indicator='Контрольный осмотр перед выпиской: t°C / швы / ВАШ',
            value='36.6 °C, раны чистые, заживление первичным натяжением, боль 1/10',
            measured_at=now - timedelta(days=1),
            period=Observation.Period.LATE_POSTOP,
        )
        DischargeSummary.objects.create(
            patient=patients[0],
            surgery_plan=plan1,
            observation=obs1_final,
            final_diagnosis='K80.1 Хронический калькулёзный холецистит. Состояние после ЛХЭ.',
            discharge_date=today - timedelta(days=1),
            discharge_condition='Выздоровление',
            recommendations='Щадящая диета (стол №5) 1 месяц, ограничение физ. нагрузок 4 недели, снятие швов на 8-е сутки у хирурга поликлиники.',
            doctor=emp_surg1,
            case_closed=True,
        )

        # --- Случай 2: Экстренная проведённая операция + п/о наблюдение с осложнением Clavien-Dindo II ---
        req2 = SurgeryRequest.objects.create(
            patient=patients[2],
            submitted_at=now - timedelta(days=2),
            urgency=SurgeryRequest.Urgency.EMERGENCY,
            status=SurgeryRequest.Status.COMPLETED,
            diagnosis='K35.8 Острый флегмонозный аппендицит',
            referral_number='ЭКСТ-2026-0192',
            referring_department='Приёмное отделение скорой помощи',
            requested_by=emp_surg2,
        )
        card2 = PreopCard.objects.create(
            patient=patients[2],
            surgery_request=req2,
            lab_results='Лейкоциты 15.8×10⁹/л, СРБ 64 мг/л, УЗИ брюшной полости: утолщение аппендикса до 11 мм.',
            surgeon_exam='Симптомы Кохера и Щёткина-Блюмберга положительные. Показана экстренная лапароскопическая аппендэктомия.',
            anesthesiologist_exam='Пациент соматически здоров, экстренный риск ASA IE.',
            asa_risk='ASA I',
            anesthesia_type='ЭТН (общая эндотрахеальная)',
            is_approved=True,
            approved_at=now - timedelta(days=2),
        )
        plan2 = SurgeryPlan.objects.create(
            employee=emp_surg2,
            patient=patients[2],
            surgery_request=req2,
            preop_card=card2,
            medication=med_etn,
            required_equipment=eq4,
            operating_room=room4,
            surgery_type='Экстренная лапароскопическая аппендэктомия',
            urgency=SurgeryRequest.Urgency.EMERGENCY,
            planned_duration=60,
            planned_course='Диагностическая лапароскопия, мобилизация брыжейки отростка биполярной коагуляцией, петли Редера, санация малого таза.',
            informed_consent=True,
            consent_signed_at=now - timedelta(days=2),
            resources_approved=True,
        )
        for emp, role in [
            (emp_surg2, SurgeryTeamMember.TeamRole.LEAD_SURGEON),
            (emp_anesth2, SurgeryTeamMember.TeamRole.ANESTHESIOLOGIST),
            (emp_nurse2, SurgeryTeamMember.TeamRole.SCRUB_NURSE),
        ]:
            SurgeryTeamMember.objects.create(
                surgery_plan=plan2,
                employee=emp,
                role_in_team=role,
                notified_at=now - timedelta(days=2),
                confirmation_status=SurgeryTeamMember.Confirmation.CONFIRMED,
            )
        SurgeryProtocol.objects.create(
            employee=emp_surg2,
            surgery_plan=plan2,
            sign_in_passed=True,
            time_out_passed=True,
            sign_out_passed=True,
            anesthesia_notes='Быстрая последовательная индукция (RSI), интубация с первой попытки, SpO2 99%.',
            tactic='Трёхпортовая лапароскопическая аппендэктомия с дренированием малого таза.',
            actual_start=now - timedelta(days=1, hours=20),
            actual_end=now - timedelta(days=1, hours=18, minutes=55),
            course_description='Червеобразный отросток флегмонозно изменён, покрыт фибрином, выпот серозный 40 мл. Отросток пересечён между лигатурами.',
            blood_loss='40 мл',
            materials_used='Анестезиологический набор ЭТН, эндопетли PDS — 2 шт.',
            transferred_to_recovery=True,
        )
        Observation.objects.create(
            patient=patients[2],
            surgery_plan=plan2,
            recorded_by=emp_anesth2,
            indicator='АД / ЧСС / SpO2 в палате пробуждения',
            value='122/76 мм рт. ст., ЧСС 78 уд/мин, SpO2 98%',
            measured_at=now - timedelta(hours=36),
            period=Observation.Period.EARLY_POSTOP,
        )
        Observation.objects.create(
            patient=patients[2],
            surgery_plan=plan2,
            recorded_by=emp_surg2,
            indicator='Температура тела и инфильтрат в области умбиликального порта',
            value='38.2 °C, локальная гиперемия краёв раны до 1.5 см',
            measured_at=now - timedelta(hours=8),
            period=Observation.Period.LATE_POSTOP,
            is_complication=True,
            complication_grade='Clavien-Dindo II',
            treatment_correction='Смена антибактериальной терапии на Амоксиклав 1.2 г в/в 3 р/сут, перевязка с антисептиком, УЗИ-контроль.',
        )

        # --- Случай 3: В актуальном расписании на сегодня +3 часа ---
        req3 = SurgeryRequest.objects.create(
            patient=patients[1],
            submitted_at=now - timedelta(days=3),
            urgency=SurgeryRequest.Urgency.PLANNED,
            status=SurgeryRequest.Status.SCHEDULED,
            diagnosis='K40.9 Правосторонняя косая паховая грыжа (учитывать аллергию на пенициллины!)',
            referral_number='НАП-2026-0890',
            referring_department='Хирургическое отделение №1',
            requested_by=emp_doc1,
        )
        card3 = PreopCard.objects.create(
            patient=patients[1],
            surgery_request=req3,
            lab_results='ОАК, Б/Х, коагулограмма без отклонений. ЭКГ — норма. Тест на аллергию отмечен в карте.',
            surgeon_exam='Грыжевое выпячивание 5×4 см, вправимое. Показана лапароскопическая герниопластика TAPP.',
            anesthesiologist_exam='ASA I. С учётом аллергии на пенициллины для профилактики рекомендован Ципрофлоксацин / Ванкомицин.',
            asa_risk='ASA I',
            anesthesia_type='ЭТН (общая эндотрахеальная)',
            is_approved=True,
            approved_at=now - timedelta(days=2),
        )
        plan3 = SurgeryPlan.objects.create(
            employee=emp_surg1,
            patient=patients[1],
            surgery_request=req3,
            preop_card=card3,
            medication=med_lap,
            required_equipment=eq2,
            operating_room=room2,
            surgery_type='Лапароскопическая герниопластика (TAPP) сетчатым имплантом',
            urgency=SurgeryRequest.Urgency.PLANNED,
            planned_duration=90,
            planned_course='Трансабдоминальная преперитонеальная пластика правого пахового промежутка полипропиленовой сеткой 15×10 см.',
            informed_consent=True,
            consent_signed_at=now - timedelta(days=1),
            resources_approved=True,
        )
        for emp, role in [
            (emp_surg1, SurgeryTeamMember.TeamRole.LEAD_SURGEON),
            (emp_anesth1, SurgeryTeamMember.TeamRole.ANESTHESIOLOGIST),
            (emp_nurse2, SurgeryTeamMember.TeamRole.SCRUB_NURSE),
        ]:
            SurgeryTeamMember.objects.create(
                surgery_plan=plan3,
                employee=emp,
                role_in_team=role,
                notified_at=now - timedelta(hours=18),
                confirmation_status=SurgeryTeamMember.Confirmation.CONFIRMED,
            )
        ScheduleEntry.objects.create(
            operating_room=room2,
            surgery_plan=plan3,
            planned_start=op_day_base + timedelta(hours=10),
            planned_end=op_day_base + timedelta(hours=11, minutes=30),
            is_actual=True,
            is_published=True,
            slot_check_note='Ресурсы подтверждены: Операционная №2, стойка 4K и бригада свободны.',
        )

        # --- Случай 4: В расписании на завтра (травматология, С-дуга + спинальная анестезия) ---
        req4 = SurgeryRequest.objects.create(
            patient=patients[3],
            submitted_at=now - timedelta(days=2),
            urgency=SurgeryRequest.Urgency.URGENT,
            status=SurgeryRequest.Status.SCHEDULED,
            diagnosis='S72.0 Закрытый субкапитальный перелом шейки левой бедренной кости со смещением',
            referral_number='СРОЧ-2026-0315',
            referring_department='Травматолого-ортопедическое отделение',
            requested_by=emp_surg3,
        )
        card4 = PreopCard.objects.create(
            patient=patients[3],
            surgery_request=req4,
            lab_results='Hb 118 г/л, глюкоза 6.4 ммоль/л, Д-димер 620 нг/мл, ЭхоКГ: ФВ 58%, УЗДГ вен н/к — проходимы.',
            surgeon_exam='Показано срочное тотальное эндопротезирование левого тазобедренного сустава в пределах 48 ч.',
            anesthesiologist_exam='СД 2 типа компенсирован, риск ASA III. Оптимальна спинальная анестезия + седация.',
            asa_risk='ASA III',
            anesthesia_type='Спинальная анестезия',
            is_approved=True,
            approved_at=now - timedelta(days=1),
        )
        plan4 = SurgeryPlan.objects.create(
            employee=emp_surg3,
            patient=patients[3],
            surgery_request=req4,
            preop_card=card4,
            medication=med_spin,
            required_equipment=eq3,
            operating_room=room3,
            surgery_type='Тотальное эндопротезирование левого тазобедренного сустава',
            urgency=SurgeryRequest.Urgency.URGENT,
            planned_duration=120,
            planned_course='Переднебоковой доступ Хардинга, резекция шейки бедра, установка бесцементных компонентов под контролем ЭОП (С-дуги).',
            blood_components_needed='Заказан резерв ЭМ A(II) Rh- 2 дозы + аппарат Cell Saver',
            informed_consent=True,
            consent_signed_at=now - timedelta(hours=20),
            resources_approved=True,
        )
        for emp, role, conf in [
            (emp_surg3, SurgeryTeamMember.TeamRole.LEAD_SURGEON, SurgeryTeamMember.Confirmation.CONFIRMED),
            (emp_anesth2, SurgeryTeamMember.TeamRole.ANESTHESIOLOGIST, SurgeryTeamMember.Confirmation.CONFIRMED),
            (emp_nurse1, SurgeryTeamMember.TeamRole.SCRUB_NURSE, SurgeryTeamMember.Confirmation.PENDING),
        ]:
            SurgeryTeamMember.objects.create(
                surgery_plan=plan4,
                employee=emp,
                role_in_team=role,
                notified_at=now - timedelta(hours=10),
                confirmation_status=conf,
            )
        ScheduleEntry.objects.create(
            operating_room=room3,
            surgery_plan=plan4,
            planned_start=op_day_base + timedelta(hours=8, minutes=30),
            planned_end=op_day_base + timedelta(hours=10, minutes=30),
            is_actual=True,
            is_published=True,
            slot_check_note='Ресурсы подтверждены: Операционная №3 и С-дуга Siemens зарезервированы.',
        )

        # --- Случай 5: План сформирован, ожидает включения в расписание ---
        req5 = SurgeryRequest.objects.create(
            patient=patients[4],
            submitted_at=now - timedelta(days=1, hours=6),
            urgency=SurgeryRequest.Urgency.PLANNED,
            status=SurgeryRequest.Status.PLANNED,
            diagnosis='K43.9 Послеоперационная вентральная грыжа передней брюшной стенки W2',
            referral_number='НАП-2026-0912',
            referring_department='Хирургическое отделение №1',
            requested_by=emp_doc1,
        )
        card5 = PreopCard.objects.create(
            patient=patients[4],
            surgery_request=req5,
            lab_results='КТ брюшной полости: грыжевые ворота 7×6 см. ФВД, ЭКГ и лабораторный минимум в норме.',
            surgeon_exam='Показана ретромускулярная аллопластика по методике Sublay.',
            anesthesiologist_exam='ASA II, противопоказаний к общей анестезии нет.',
            asa_risk='ASA II',
            anesthesia_type='ЭТН (общая эндотрахеальная)',
            is_approved=True,
            approved_at=now - timedelta(hours=14),
        )
        plan5 = SurgeryPlan.objects.create(
            employee=emp_surg1,
            patient=patients[4],
            surgery_request=req5,
            preop_card=card5,
            medication=med_etn,
            required_equipment=eq4,
            operating_room=room1,
            surgery_type='Реконструктивная герниопластика передней брюшной стенки (Sublay)',
            urgency=SurgeryRequest.Urgency.PLANNED,
            planned_duration=110,
            planned_course='Иссечение старого рубца, препаровка ретромускулярного пространства, фиксация композитной сетки.',
            informed_consent=True,
            consent_signed_at=now - timedelta(hours=6),
            resources_approved=False,
        )
        SurgeryTeamMember.objects.create(
            surgery_plan=plan5,
            employee=emp_surg1,
            role_in_team=SurgeryTeamMember.TeamRole.LEAD_SURGEON,
            notified_at=now - timedelta(hours=6),
            confirmation_status=SurgeryTeamMember.Confirmation.CONFIRMED,
        )
        SurgeryTeamMember.objects.create(
            surgery_plan=plan5,
            employee=emp_anesth1,
            role_in_team=SurgeryTeamMember.TeamRole.ANESTHESIOLOGIST,
            notified_at=now - timedelta(hours=6),
            confirmation_status=SurgeryTeamMember.Confirmation.PENDING,
        )

        # --- Случай 6: Обследован и допущен, ожидает составления плана операции ---
        req6 = SurgeryRequest.objects.create(
            patient=patients[5],
            submitted_at=now - timedelta(hours=20),
            urgency=SurgeryRequest.Urgency.PLANNED,
            status=SurgeryRequest.Status.READY,
            diagnosis='I83.9 Варикозная болезнь вен нижних конечностей, ХВН С3 по CEAP',
            referral_number='НАП-2026-0925',
            referring_department='Хирургическое отделение №1',
            requested_by=emp_doc1,
        )
        PreopCard.objects.create(
            patient=patients[5],
            surgery_request=req6,
            lab_results='Дуплексное сканирование вен: несостоятельность остиального клапана БПВ справа. Коагулограмма норма.',
            surgeon_exam='Показана эндовазальная лазерная коагуляция (ЭВЛК) БПВ + минифлебэктомия.',
            anesthesiologist_exam='ASA II, рекомендована проводниковая / тумесцентная анестезия.',
            asa_risk='ASA II',
            anesthesia_type='Проводниковая / местная',
            is_approved=True,
            approved_at=now - timedelta(hours=4),
        )

        # --- Случай 7: На этапе предоперационного обследования (ожидает осмотра анестезиолога) ---
        req7 = SurgeryRequest.objects.create(
            patient=patients[6],
            submitted_at=now - timedelta(hours=5),
            urgency=SurgeryRequest.Urgency.URGENT,
            status=SurgeryRequest.Status.EXAMINING,
            diagnosis='K56.5 Спаечная тонкокишечная непроходимость (частичная)',
            referral_number='СРОЧ-2026-0340',
            referring_department='Хирургическое отделение №1',
            requested_by=emp_surg2,
        )
        PreopCard.objects.create(
            patient=patients[6],
            surgery_request=req7,
            lab_results='Рентгенография ОБП с барием: задержка пассажа, единичные чаши Клойбера. К+ 3.7 ммоль/л.',
            surgeon_exam='При отсутствии эффекта от консервативной терапии в течение 6 ч показан лапароскопический адгезиолизис.',
            anesthesiologist_exam='',
            asa_risk='ASA II',
            anesthesia_type='ЭТН (общая эндотрахеальная)',
            is_approved=False,
        )

        # Дополнительные наблюдения для журнала мониторинга
        Observation.objects.create(
            patient=patients[0],
            surgery_plan=plan1,
            recorded_by=emp_anesth1,
            indicator='Интраоперационная капнография EtCO2 и АД',
            value='EtCO2 36 мм рт. ст., АД 118/74 мм рт. ст., ЧСС 68/мин',
            measured_at=now - timedelta(days=4, hours=1),
            period=Observation.Period.INTRAOP,
        )
        Observation.objects.create(
            patient=patients[2],
            surgery_plan=plan2,
            recorded_by=emp_doc1,
            indicator='Повторная термометрия после начала антибиотикотерапии',
            value='37.1 °C, гиперемия уменьшилась, дренаж удалён',
            measured_at=now - timedelta(hours=2),
            period=Observation.Period.LATE_POSTOP,
            treatment_correction='Положительная динамика на фоне коррекции терапии.',
        )

        self.stdout.write(
            self.style.SUCCESS(
                'Демонстрационные данные МИС успешно загружены (8 пациентов, 10 сотрудников, 7 заявок, 5 планов, 2 протокола, выписка).'
            )
        )
