from django.urls import path

from . import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("my/", views.my_programs, name="my_programs"),
    path("my/dates/", views.my_dates, name="my_dates"),
    path("my/assignments/<int:pk>/pull-out/", views.pull_out, name="pull_out"),
    path("assignments/<int:pk>/remove/", views.remove_assignment, name="remove_assignment"),
    path("assignments/<int:pk>/keep/", views.keep_assignment, name="keep_assignment"),
    path("plan/", views.plan, name="plan"),
    path("nurture/", views.nurture_home, name="nurture_home"),
    path("ishangas/", views.ishangas, name="ishangas"),
    path("ishangas/message/", views.hand_message, name="hand_message"),
    path("teachers/<int:pk>/note/", views.add_note, name="add_note"),
    path("teachers/<int:pk>/active/", views.set_active, name="set_active"),
    path("teachers/<int:pk>/experienced/", views.toggle_experienced, name="toggle_experienced"),
    path("assignments/<int:pk>/attendance/", views.toggle_attendance, name="toggle_attendance"),
    path("my/profile/", views.my_profile, name="my_profile"),
    path("plan/suggest/", views.plan_suggest, name="plan_suggest"),
    path("plan/send/", views.plan_send, name="plan_send"),
    path("sign-in/", views.request_sign_in, name="request_sign_in"),
    path("sign-in/<str:uid>/<str:token>/", views.sign_in, name="sign_in"),
    path("programs/", views.program_list, name="program_list"),
    path("programs/add/", views.add_programs, name="add_programs"),
    path("programs/<int:pk>/", views.program_detail, name="program_detail"),
    path("programs/<int:pk>/brief/", views.circulate_brief, name="circulate_brief"),
    path("programs/<int:pk>/cancel/", views.cancel_program, name="cancel_program"),
    path("programs/<int:pk>/close/", views.close_program, name="close_program"),
    path("programs/<int:pk>/details/", views.program_local, name="program_local"),
    path("programs/<int:pk>/send/", views.send_program, name="send_program"),
    path("programs/<int:pk>/seats/add/", views.add_seat, name="add_seat"),
    path("seats/<int:pk>/remove/", views.remove_seat, name="remove_seat"),
    path("brief-lines/<int:pk>/record/", views.record_brief_answer, name="record_brief_answer"),
    path("stages/<int:pk>/toggle/", views.toggle_stage, name="toggle_stage"),
    path("teachers/", views.teacher_list, name="teacher_list"),
    path("teachers/<int:pk>/", views.teacher_detail, name="teacher_detail"),
    path("teachers/<int:pk>/connect-telegram/", views.connect_telegram, name="connect_telegram"),
    path("staffing/", views.staffing, name="staffing"),
    path("slots/<int:pk>/", views.slot_detail, name="slot_detail"),
    path("slots/<int:pk>/invite/", views.invite, name="invite"),
    path("slots/<int:pk>/shortlist/", views.build_shortlist, name="build_shortlist"),
    path("invitations/<int:pk>/withdraw/", views.withdraw_invitation, name="withdraw_invitation"),
    path("invitations/<int:pk>/reply/", views.record_reply, name="record_reply"),
    path("notifications/", views.notification_log, name="notification_log"),
    path("settings/", views.settings_page, name="settings_page"),
    path("settings/messages/", views.message_templates, name="message_templates"),
    path(
        "settings/messages/<str:kind>/<str:channel>/",
        views.message_template_edit,
        name="message_template_edit",
    ),
    # No login: the token in the path is the teacher's authorisation. See the view.
    # Kept on its own prefix so it can never be shadowed by the coordinator routes above.
    path(
        "reply/<str:token>/<str:decision>/",
        views.invitation_response,
        name="invitation_response",
    ),
    path(
        "reconfirm/<str:token>/<str:decision>/",
        views.reconfirm_response,
        name="reconfirm_response",
    ),
    path(
        "brief/<str:token>/<str:decision>/",
        views.brief_response,
        name="brief_response",
    ),
    # Telegram posts here. The secret is part of the path, so an unknown URL 403s
    # before anything is parsed.
    path("telegram/<str:secret>/", views.telegram_webhook, name="telegram_webhook"),
]
