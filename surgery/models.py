"""
Модели базы данных информационной системы планирования и сопровождения хирургических операций.
"""

from datetime import date

from django.contrib.auth.hashers import check_password, make_password
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class Patient(models.Model):
    """Пациент (таблица patients)."""

    class Gender(models.TextChoices):
        MALE = 'М', 'Мужской'
        FEMALE = 'Ж', 'Женский'

    BLOOD_GROUPS = [
        ('O(I) Rh+', 'O(I) Rh+'),
        ('O(I) Rh-', 'O(I) Rh-'),
        ('A(II) Rh+', 'A(II) Rh+'),
        ('A(II) Rh-', 'A(II) Rh-'),
        ('B(III) Rh+', 'B(III) Rh+'),
        ('B(III) Rh-', 'B(III) Rh-'),
        ('AB(IV) Rh+', 'AB(IV) Rh+'),
        ('AB(IV) Rh-', 'AB(IV) Rh-'),
    ]

    full_name = models.CharField('ФИО пациента', max_length=150)
    birth_date = models.DateField('Дата рождения')
    gender = models.CharField('Пол', max_length=10, choices=Gender.choices)
    snils = models.CharField('СНИЛС', max_length=20, unique=True)
    oms_policy = models.CharField('Полис ОМС', max_length=25, unique=True)
    contacts = models.CharField('Контакты', max_length=150)
    blood_group = models.CharField('Группа крови и Rh', max_length=20, choices=BLOOD_GROUPS, default='A(II) Rh+')
    allergies = models.TextField('Аллергоанамнез и сопутствующие заболевания', blank=True, default='Не отягощён')
    created_at = models.DateTimeField('Дата регистрации', default=timezone.now)

    class Meta:
        db_table = 'patients'
        ordering = ['full_name']
        verbose_name = 'Пациент'
        verbose_name_plural = 'Пациенты'

    def __str__(self):
        return f'{self.full_name} ({self.birth_date:%d.%m.%Y})'

    @property
    def age(self):
        today = date.today()
        return today.year - self.birth_date.year - (
            (today.month, today.day) < (self.birth_date.month, self.birth_date.day)
        )


class Employee(models.Model):
    """Сотрудник ЛПУ (таблица employees)."""

    full_name = models.CharField('ФИО сотрудника', max_length=150)
    position = models.CharField('Должность', max_length=120)
    specialization = models.CharField('Специализация / категория', max_length=150, blank=True)
    department = models.CharField('Подразделение', max_length=150, default='Хирургический блок')
    is_on_duty = models.BooleanField('Доступен по графику дежурств', default=True)

    class Meta:
        db_table = 'employees'
        ordering = ['full_name']
        verbose_name = 'Сотрудник'
        verbose_name_plural = 'Сотрудники'

    def __str__(self):
        return f'{self.full_name} — {self.position}'


class MisUser(models.Model):
    """Пользователь МИС (таблица mis_users, логин — первичный ключ)."""

    class Role(models.TextChoices):
        COORDINATOR = 'coordinator', 'Координатор оперблока'
        SURGEON = 'surgeon', 'Хирург'
        ANESTHESIOLOGIST = 'anesthesiologist', 'Анестезиолог-реаниматолог'
        DEPARTMENT_DOCTOR = 'department_doctor', 'Врач отделения'

    login = models.CharField('Логин', max_length=60, primary_key=True)
    password_hash = models.CharField('Хэш пароля', max_length=255)
    employee = models.ForeignKey(
        Employee,
        on_delete=models.PROTECT,
        related_name='mis_accounts',
        verbose_name='Сотрудник',
    )
    access_level = models.CharField(
        'Уровень доступа',
        max_length=30,
        choices=Role.choices,
        default=Role.DEPARTMENT_DOCTOR,
    )
    last_login = models.DateTimeField('Последний вход', null=True, blank=True)

    class Meta:
        db_table = 'mis_users'
        ordering = ['login']
        verbose_name = 'Пользователь МИС'
        verbose_name_plural = 'Пользователи МИС'

    def __str__(self):
        return f'{self.login} ({self.get_access_level_display()})'

    def set_password(self, raw_password: str):
        self.password_hash = make_password(raw_password)

    def check_password(self, raw_password: str) -> bool:
        return check_password(raw_password, self.password_hash)


class Medication(models.Model):
    """Медикаменты и расходные материалы оперблока (таблица medications)."""

    class AccessLevel(models.TextChoices):
        GENERAL = 'general', 'Общий список'
        RESTRICTED = 'restricted', 'Предметно-количественный учёт (ПКУ)'
        NARCOTIC = 'narcotic', 'Наркотические и психотропные средства (Список II/III)'

    name = models.CharField('Название', max_length=150)
    access_level = models.CharField(
        'Уровень допуска',
        max_length=30,
        choices=AccessLevel.choices,
        default=AccessLevel.GENERAL,
    )
    active_substance = models.CharField('Действующее вещество', max_length=150)
    category = models.CharField('Фармакологическая группа / тип', max_length=100, default='Анестезиология и хирургия')
    stock_quantity = models.PositiveIntegerField('Остаток в оперблоке', default=20)
    unit = models.CharField('Ед. изм.', max_length=20, default='уп.')

    class Meta:
        db_table = 'medications'
        ordering = ['name']
        verbose_name = 'Медикамент / материал'
        verbose_name_plural = 'Медикаменты и материалы'

    def __str__(self):
        return f'{self.name} ({self.active_substance})'


class Equipment(models.Model):
    """Оборудование операционного блока (таблица equipment)."""

    inventory_number = models.CharField('Инвентарный номер', max_length=50, unique=True)
    name = models.CharField('Наименование', max_length=150)
    type = models.CharField('Тип оборудования', max_length=100)
    readiness = models.BooleanField('Готовность к использованию', default=True)
    maintenance_due_date = models.DateField('Дата очередного ТО / поверки', null=True, blank=True)

    class Meta:
        db_table = 'equipment'
        ordering = ['inventory_number']
        verbose_name = 'Оборудование'
        verbose_name_plural = 'Оборудование'

    def __str__(self):
        state = 'Готово' if self.readiness else 'Неисправно / ТО'
        return f'{self.name} [{self.inventory_number}] — {state}'


class OperatingRoom(models.Model):
    """Операционная (таблица operating_rooms)."""

    class Status(models.TextChoices):
        AVAILABLE = 'available', 'Свободна'
        RESERVED = 'reserved', 'Забронирована в расписании'
        OCCUPIED = 'occupied', 'Идёт операция'
        SANITATION = 'sanitation', 'Санитарная обработка'
        MAINTENANCE = 'maintenance', 'На техническом обслуживании'

    name = models.CharField('Наименование операционной', max_length=120)
    profile = models.CharField('Хирургический профиль', max_length=120, default='Общая хирургия')
    equipment = models.ForeignKey(
        Equipment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='operating_rooms',
        verbose_name='Базовый аппаратный комплекс',
    )
    status = models.CharField(
        'Текущий статус',
        max_length=25,
        choices=Status.choices,
        default=Status.AVAILABLE,
    )

    class Meta:
        db_table = 'operating_rooms'
        ordering = ['id']
        verbose_name = 'Операционная'
        verbose_name_plural = 'Операционные'

    def __str__(self):
        return f'{self.name} ({self.get_status_display()})'


class SurgeryRequest(models.Model):
    """Заявка / направление на операцию (таблица surgery_requests)."""

    class Urgency(models.TextChoices):
        EMERGENCY = 'emergency', 'Экстренная (до 2 ч)'
        URGENT = 'urgent', 'Срочная (до 24–48 ч)'
        PLANNED = 'planned', 'Плановая'

    class Status(models.TextChoices):
        NEW = 'new', 'Новая заявка'
        EXAMINING = 'examining', 'Предоперационное обследование'
        READY = 'ready', 'Обследован (готов к планированию)'
        PLANNED = 'planned', 'План операции сформирован'
        SCHEDULED = 'scheduled', 'Включена в расписание'
        IN_PROGRESS = 'in_progress', 'В операционной'
        COMPLETED = 'completed', 'Прооперирован (наблюдение)'
        DISCHARGED = 'discharged', 'Выписан (случай закрыт)'
        CANCELLED = 'cancelled', 'Отменена / Противопоказания'

    patient = models.ForeignKey(
        Patient,
        on_delete=models.PROTECT,
        related_name='surgery_requests',
        verbose_name='Пациент',
    )
    submitted_at = models.DateTimeField('Дата подачи заявки', default=timezone.now)
    urgency = models.CharField(
        'Срочность',
        max_length=20,
        choices=Urgency.choices,
        default=Urgency.PLANNED,
    )
    status = models.CharField(
        'Статус',
        max_length=25,
        choices=Status.choices,
        default=Status.NEW,
    )
    diagnosis = models.TextField('Клинический диагноз (МКБ-10)')
    referral_number = models.CharField('Номер направления', max_length=50, blank=True)
    referring_department = models.CharField('Направившее отделение', max_length=120, default='Хирургическое отделение №1')
    requested_by = models.ForeignKey(
        Employee,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='submitted_requests',
        verbose_name='Направивший врач',
    )
    comment = models.TextField('Примечание / клиническое обоснование', blank=True)

    class Meta:
        db_table = 'surgery_requests'
        ordering = ['-submitted_at']
        verbose_name = 'Заявка на операцию'
        verbose_name_plural = 'Заявки на операцию'

    def __str__(self):
        return f'Заявка №{self.id} — {self.patient.full_name} ({self.get_urgency_display()})'

    @property
    def priority_rank(self) -> int:
        order = {
            self.Urgency.EMERGENCY: 1,
            self.Urgency.URGENT: 2,
            self.Urgency.PLANNED: 3,
        }
        return order.get(self.urgency, 4)


class PreopCard(models.Model):
    """Предоперационная карта пациента (таблица preop_cards)."""

    ASA_CHOICES = [
        ('ASA I', 'ASA I — Здоровый пациент'),
        ('ASA II', 'ASA II — Лёгкое системное заболевание'),
        ('ASA III', 'ASA III — Тяжёлое системное заболевание'),
        ('ASA IV', 'ASA IV — Угрожающее жизни заболевание'),
        ('ASA V', 'ASA V — Морибундный пациент (экстренно)'),
    ]

    ANESTHESIA_CHOICES = [
        ('ЭТН (общая эндотрахеальная)', 'ЭТН (общая эндотрахеальная)'),
        ('ТВВА (тотальная внутривенная)', 'ТВВА (тотальная внутривенная)'),
        ('Спинальная анестезия', 'Спинальная анестезия'),
        ('Эпидуральная анестезия', 'Эпидуральная анестезия'),
        ('Проводниковая / местная', 'Проводниковая / местная'),
    ]

    patient = models.ForeignKey(
        Patient,
        on_delete=models.PROTECT,
        related_name='preop_cards',
        verbose_name='Пациент',
    )
    surgery_request = models.OneToOneField(
        SurgeryRequest,
        on_delete=models.CASCADE,
        related_name='preop_card',
        verbose_name='Заявка на операцию',
    )
    examinations_prescribed = models.TextField(
        'Лист назначений предоперационного обследования',
        default='ОАК, ОАМ, биохимия крови, коагулограмма, группа крови и Rh, ЭКГ, рентгенография ОГК',
    )
    lab_results = models.TextField(
        'Результаты лабораторных и инструментальных исследований',
        blank=True,
    )
    surgeon_exam = models.TextField('Заключение и осмотр хирурга (показания и противопоказания)', blank=True)
    anesthesiologist_exam = models.TextField('Заключение и осмотр анестезиолога', blank=True)
    asa_risk = models.CharField('Риск по шкале ASA', max_length=20, choices=ASA_CHOICES, default='ASA II')
    anesthesia_type = models.CharField(
        'Планируемый вид анестезии',
        max_length=80,
        choices=ANESTHESIA_CHOICES,
        default='ЭТН (общая эндотрахеальная)',
    )
    is_approved = models.BooleanField('Допуск к операции подтверждён', default=False)
    approved_at = models.DateTimeField('Дата утверждения карты', null=True, blank=True)
    created_at = models.DateTimeField('Дата создания', default=timezone.now)

    class Meta:
        db_table = 'preop_cards'
        ordering = ['-created_at']
        verbose_name = 'Предоперационная карта'
        verbose_name_plural = 'Предоперационные карты'

    def __str__(self):
        return f'Предоп. карта №{self.id} — {self.patient.full_name}'


class SurgeryPlan(models.Model):
    """План хирургической операции и заявка на ресурсы (таблица surgery_plans)."""

    employee = models.ForeignKey(
        Employee,
        on_delete=models.PROTECT,
        related_name='led_surgery_plans',
        verbose_name='Ответственный хирург',
    )
    patient = models.ForeignKey(
        Patient,
        on_delete=models.PROTECT,
        related_name='surgery_plans',
        verbose_name='Пациент',
    )
    surgery_request = models.OneToOneField(
        SurgeryRequest,
        on_delete=models.CASCADE,
        related_name='surgery_plan',
        verbose_name='Заявка на операцию',
    )
    preop_card = models.ForeignKey(
        PreopCard,
        on_delete=models.PROTECT,
        related_name='surgery_plans',
        verbose_name='Предоперационная карта',
    )
    medication = models.ForeignKey(
        Medication,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='surgery_plans',
        verbose_name='Базовый медикаментозный / анестезиологический набор',
    )
    required_equipment = models.ForeignKey(
        Equipment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='requiring_plans',
        verbose_name='Требуемое спецоборудование',
    )
    operating_room = models.ForeignKey(
        OperatingRoom,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='surgery_plans',
        verbose_name='Планируемая операционная',
    )
    surgery_type = models.CharField('Вид и наименование операции', max_length=200)
    urgency = models.CharField(
        'Срочность',
        max_length=20,
        choices=SurgeryRequest.Urgency.choices,
        default=SurgeryRequest.Urgency.PLANNED,
    )
    planned_duration = models.PositiveIntegerField('Плановая длительность (мин.)', default=90)
    planned_course = models.TextField('Объём, методика и планируемый ход операции')
    blood_components_needed = models.CharField(
        'Потребность в крови и расходных материалах',
        max_length=250,
        blank=True,
        default='Резерв СЗП / ЭМ не требуется, стандартный шовный набор',
    )
    resources_approved = models.BooleanField('Потребность в ресурсах согласована', default=False)
    informed_consent = models.BooleanField('Информированное согласие пациента получено', default=False)
    consent_signed_at = models.DateTimeField('Дата подписания ИДС', null=True, blank=True)
    created_at = models.DateTimeField('Дата формирования плана', default=timezone.now)

    class Meta:
        db_table = 'surgery_plans'
        ordering = ['-created_at']
        verbose_name = 'План операции'
        verbose_name_plural = 'Планы операций'
        constraints = [
            models.CheckConstraint(
                check=Q(planned_duration__gt=0),
                name='chk_surgery_plan_duration_positive',
            ),
        ]

    def __str__(self):
        return f'План №{self.id}: {self.surgery_type} ({self.patient.full_name})'


class ScheduleEntry(models.Model):
    """Запись расписания операционного блока (таблица schedule_entries)."""

    operating_room = models.ForeignKey(
        OperatingRoom,
        on_delete=models.PROTECT,
        related_name='schedule_entries',
        verbose_name='Операционная',
    )
    surgery_plan = models.ForeignKey(
        SurgeryPlan,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='schedule_entries',
        verbose_name='План операции',
    )
    planned_start = models.DateTimeField('Плановое начало')
    planned_end = models.DateTimeField('Плановое окончание')
    is_actual = models.BooleanField('Актуальна', default=True)
    is_published = models.BooleanField('Утверждено и опубликовано', default=False)
    slot_check_note = models.CharField(
        'Результат проверки доступности ресурсов',
        max_length=255,
        blank=True,
    )

    class Meta:
        db_table = 'schedule_entries'
        ordering = ['planned_start']
        verbose_name = 'Запись расписания'
        verbose_name_plural = 'Расписание операций'
        constraints = [
            models.CheckConstraint(
                check=Q(planned_end__gt=F('planned_start')),
                name='chk_schedule_end_after_start',
            ),
        ]

    def __str__(self):
        return f'{self.operating_room.name}: {self.planned_start:%d.%m.%Y %H:%M}–{self.planned_end:%H:%M}'


class SurgeryTeamMember(models.Model):
    """Участник операционной бригады (таблица surgery_team_members)."""

    class TeamRole(models.TextChoices):
        LEAD_SURGEON = 'lead_surgeon', 'Оперирующий хирург'
        ASSISTANT = 'assistant', 'Ассистент хирурга'
        ANESTHESIOLOGIST = 'anesthesiologist', 'Анестезиолог-реаниматолог'
        SCRUB_NURSE = 'scrub_nurse', 'Операционная медсестра'

    class Confirmation(models.TextChoices):
        PENDING = 'pending', 'Ожидает подтверждения'
        CONFIRMED = 'confirmed', 'Готовность подтверждена'
        DECLINED = 'declined', 'Отказ / Требуется замена'

    surgery_plan = models.ForeignKey(
        SurgeryPlan,
        on_delete=models.CASCADE,
        related_name='team_members',
        verbose_name='План операции',
    )
    employee = models.ForeignKey(
        Employee,
        on_delete=models.PROTECT,
        related_name='brigade_assignments',
        verbose_name='Сотрудник',
    )
    role_in_team = models.CharField('Роль в бригаде', max_length=30, choices=TeamRole.choices)
    notified_at = models.DateTimeField('Оповещение отправлено', null=True, blank=True)
    confirmation_status = models.CharField(
        'Статус подтверждения',
        max_length=20,
        choices=Confirmation.choices,
        default=Confirmation.PENDING,
    )
    note = models.CharField('Комментарий (причина отказа / замены)', max_length=200, blank=True)

    class Meta:
        db_table = 'surgery_team_members'
        ordering = ['id']
        verbose_name = 'Участник операционной бригады'
        verbose_name_plural = 'Составы операционных бригад'
        constraints = [
            models.UniqueConstraint(
                fields=['surgery_plan', 'employee'],
                name='uq_team_member_per_plan',
            ),
        ]

    def __str__(self):
        return f'{self.get_role_in_team_display()}: {self.employee.full_name}'


class SurgeryProtocol(models.Model):
    """Протокол хирургической операции и чек-лист безопасности ВОЗ (таблица surgery_protocols)."""

    employee = models.ForeignKey(
        Employee,
        on_delete=models.PROTECT,
        related_name='authored_protocols',
        verbose_name='Оперировавший хирург',
    )
    surgery_plan = models.OneToOneField(
        SurgeryPlan,
        on_delete=models.PROTECT,
        related_name='protocol',
        verbose_name='План операции',
    )
    sign_in_passed = models.BooleanField(
        'Чек-лист ВОЗ «Sign in» (до индукции анестезии)',
        default=False,
    )
    time_out_passed = models.BooleanField(
        'Чек-лист ВОЗ «Time out» (перед разрезом кожи)',
        default=False,
    )
    sign_out_passed = models.BooleanField(
        'Чек-лист ВОЗ «Sign out» (сверка инструментов и материалов)',
        default=False,
    )
    anesthesia_notes = models.TextField(
        'Анестезиологическая карта: индукция, интубация, обеспечение',
        blank=True,
    )
    tactic = models.TextField('Реализованная хирургическая тактика и доступ')
    actual_start = models.DateTimeField('Фактическое начало операции')
    actual_end = models.DateTimeField('Фактическое окончание операции', null=True, blank=True)
    course_description = models.TextField('Описание хода операции')
    blood_loss = models.CharField('Объём кровопотери (мл)', max_length=50, default='100 мл')
    materials_used = models.TextField('Учёт израсходованных медикаментов и материалов', blank=True)
    special_events = models.TextField('Особые интраоперационные события', blank=True, default='Без особенностей')
    transferred_to_recovery = models.BooleanField(
        'Пациент переведён в палату послеоперационного наблюдения',
        default=False,
    )

    class Meta:
        db_table = 'surgery_protocols'
        ordering = ['-actual_start']
        verbose_name = 'Протокол операции'
        verbose_name_plural = 'Протоколы операций'
        constraints = [
            models.CheckConstraint(
                check=Q(actual_end__isnull=True) | Q(actual_end__gte=F('actual_start')),
                name='chk_protocol_end_after_start',
            ),
        ]

    def __str__(self):
        return f'Протокол №{self.id} — {self.surgery_plan.surgery_type}'

    @property
    def actual_duration_minutes(self):
        if self.actual_start and self.actual_end:
            delta = self.actual_end - self.actual_start
            return int(delta.total_seconds() // 60)
        return None


class Observation(models.Model):
    """Наблюдение и мониторинг пациента (таблица observations)."""

    class Period(models.TextChoices):
        PREOP = 'preop', 'Предоперационный'
        INTRAOP = 'intraop', 'Интраоперационный мониторинг'
        EARLY_POSTOP = 'early_postop', 'Ранний послеоперационный (палата пробуждения)'
        LATE_POSTOP = 'late_postop', 'Поздний послеоперационный (профильное отделение)'

    COMPLICATION_GRADES = [
        ('', 'Без осложнений'),
        ('Clavien-Dindo I', 'Clavien-Dindo I — Отклонение без фарм./хирург. вмешательства'),
        ('Clavien-Dindo II', 'Clavien-Dindo II — Медикаментозная коррекция / гемотрансфузия'),
        ('Clavien-Dindo IIIa', 'Clavien-Dindo IIIa — Вмешательство без общей анестезии'),
        ('Clavien-Dindo IIIb', 'Clavien-Dindo IIIb — Повторное вмешательство под общей анестезией'),
        ('Clavien-Dindo IV', 'Clavien-Dindo IV — Жизнеугрожающее осложнение (ОРИТ)'),
    ]

    patient = models.ForeignKey(
        Patient,
        on_delete=models.PROTECT,
        related_name='observations',
        verbose_name='Пациент',
    )
    surgery_plan = models.ForeignKey(
        SurgeryPlan,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='observations',
        verbose_name='Операция',
    )
    recorded_by = models.ForeignKey(
        Employee,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='recorded_observations',
        verbose_name='Зафиксировал сотрудник',
    )
    indicator = models.CharField('Показатель (АД, ЧСС, SpO2, t°C, ВАШ, состояние шва)', max_length=120)
    value = models.CharField('Значение', max_length=150)
    measured_at = models.DateTimeField('Время измерения', default=timezone.now)
    period = models.CharField(
        'Период наблюдения',
        max_length=25,
        choices=Period.choices,
        default=Period.EARLY_POSTOP,
    )
    is_complication = models.BooleanField('Выявлено осложнение / критическое отклонение', default=False)
    complication_grade = models.CharField(
        'Классификация осложнения',
        max_length=30,
        choices=COMPLICATION_GRADES,
        blank=True,
        default='',
    )
    treatment_correction = models.TextField('Назначения, перевязки и коррекция лечения', blank=True)

    class Meta:
        db_table = 'observations'
        ordering = ['-measured_at']
        verbose_name = 'Запись наблюдения'
        verbose_name_plural = 'Журнал наблюдений'

    def __str__(self):
        return f'{self.patient.full_name}: {self.indicator} = {self.value}'


class DischargeSummary(models.Model):
    """Выписной эпикриз (таблица discharge_summaries)."""

    CONDITION_CHOICES = [
        ('Выздоровление', 'Выздоровление'),
        ('Улучшение (на амбулаторное долечивание)', 'Улучшение (на амбулаторное долечивание)'),
        ('Перевод в реабилитационное отделение', 'Перевод в реабилитационное отделение'),
    ]

    patient = models.ForeignKey(
        Patient,
        on_delete=models.PROTECT,
        related_name='discharge_summaries',
        verbose_name='Пациент',
    )
    surgery_plan = models.OneToOneField(
        SurgeryPlan,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='discharge_summary',
        verbose_name='Проведённая операция',
    )
    observation = models.ForeignKey(
        Observation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='discharge_summaries',
        verbose_name='Контрольное наблюдение при выписке',
    )
    final_diagnosis = models.TextField('Заключительный клинический диагноз')
    discharge_date = models.DateField('Дата выписки', default=date.today)
    discharge_condition = models.CharField(
        'Исход госпитализации',
        max_length=80,
        choices=CONDITION_CHOICES,
        default='Улучшение (на амбулаторное долечивание)',
    )
    recommendations = models.TextField('Рекомендации на амбулаторный этап')
    doctor = models.ForeignKey(
        Employee,
        on_delete=models.PROTECT,
        related_name='signed_discharges',
        verbose_name='Лечащий врач / хирург',
    )
    case_closed = models.BooleanField('История болезни закрыта', default=True)

    class Meta:
        db_table = 'discharge_summaries'
        ordering = ['-discharge_date', '-id']
        verbose_name = 'Выписной эпикриз'
        verbose_name_plural = 'Выписные эпикризы'

    def __str__(self):
        return f'Эпикриз №{self.id} — {self.patient.full_name} ({self.discharge_date:%d.%m.%Y})'
