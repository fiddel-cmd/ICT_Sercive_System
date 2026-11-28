from django.urls import path, include

from . import views

urlpatterns = [
    path('', views.request_home, name='timetable_request_home'),
    path('start/', views.post_login_router, name='post_login_router'),
    path('accounts/', include('django.contrib.auth.urls')),
    path('new/', views.request_create, name='timetable_request_create'),
    path('mine/', views.request_list, name='timetable_request_list'),
    path('<int:pk>/cancel/', views.request_cancel, name='timetable_request_cancel'),

    path('<int:pk>/', views.request_detail, name='timetable_request_detail'),
    path('review/', views.review_queue, name='timetable_review_queue'),
    path('<int:pk>/start-review/', views.request_start_review, name='timetable_request_start_review'),
    path('<int:pk>/approve/', views.request_approve, name='timetable_request_approve'),
    path('<int:pk>/reject/', views.request_reject, name='timetable_request_reject'),
    path('<int:pk>/clarify/', views.request_clarify, name='timetable_request_clarify'),
    path(
        '<int:pk>/receive-clarification/',
        views.request_receive_clarification,
        name='timetable_request_receive_clarification',
    ),
    path('<int:pk>/select-room/', views.request_select_room, name='timetable_request_select_room'),
    path(
        '<int:pk>/confirm-unitime/',
        views.request_confirm_in_unitime,
        name='timetable_request_confirm_in_unitime',
    ),
]