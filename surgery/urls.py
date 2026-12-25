from django.urls import path

from . import views

urlpatterns = [
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('', views.dashboard, name='dashboard'),
    # Приём и обследование
    path('patients/', views.patient_list, name='patient_list'),
    path('patients/<int:patient_id>/', views.patient_detail, name='patient_detail'),
    path('requests/', views.request_list, name='request_list'),
    path('preop/', views.preop_list, name='preop_list'),
    path('preop/<int:card_id>/', views.preop_detail, name='preop_detail'),
    # Планирование операций и информированное согласие
    path('plans/', views.plan_list, name='plan_list'),
    path('plans/<int:plan_id>/', views.plan_detail, name='plan_detail'),
    path('plans/<int:plan_id>/consent/', views.sign_consent, name='sign_consent'),
    path('plans/<int:plan_id>/approve-resources/', views.approve_plan_resources, name='approve_plan_resources'),
    path('plans/<int:plan_id>/team/add/', views.add_team_member, name='add_team_member'),
    path('plans/<int:plan_id>/team/notify/', views.notify_brigade, name='notify_brigade'),
    path('team/<int:member_id>/respond/', views.respond_team_assignment, name='respond_team_assignment'),
    # Расписание и ресурсы
    path('schedule/', views.schedule_view, name='schedule_view'),
    path('schedule/quick-book/', views.quick_book_alternative, name='quick_book_alternative'),
    path('resources/', views.resources_view, name='resources_view'),
    path('resources/equipment/<int:eq_id>/toggle/', views.toggle_equipment_readiness, name='toggle_equipment_readiness'),
    path('resources/room/<int:room_id>/status/', views.update_room_status, name='update_room_status'),
    # Проведение операций, чек-лист ВОЗ и протоколы
    path('protocols/', views.protocol_list, name='protocol_list'),
    path('protocols/plan/<int:plan_id>/', views.surgery_execution, name='surgery_execution'),
    # Послеоперационное наблюдение, осложнения, выписка, отчёты
    path('observations/', views.observation_list, name='observation_list'),
    path('discharges/', views.discharge_list, name='discharge_list'),
    path('reports/', views.reports_view, name='reports_view'),
]
