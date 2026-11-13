from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path

from . import permissions
from .room_import import (
    PdfImportError,
    RoomImportFormSet,
    RoomPdfUploadForm,
    apply_room_import,
    initial_rows,
    mark_existing,
    parse_rooms_from_pdf,
)
from .models import (
    Programme,
    Room,
    StaffProgrammeAssignment,
    TimetableRequest,
    TimetableRequestHistory,
)


@admin.register(Programme)
class ProgrammeAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'is_active', 'created_at')
    list_filter = ('is_active',)
    search_fields = ('code', 'name')


@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'building', 'capacity', 'is_active')
    list_filter = ('is_active', 'building')
    search_fields = ('code', 'name', 'building')
    change_list_template = 'admin/timetable_requests/room/change_list.html'

    def get_urls(self):
        custom_urls = [
            path(
                'import-pdf/',
                self.admin_site.admin_view(self.import_pdf_view),
                name='timetable_requests_room_import_pdf',
            ),
        ]
        return custom_urls + super().get_urls()

    def import_pdf_view(self, request):
        """Upload a UniTime room timetable PDF, review the rooms found, then import."""
        if not (self.has_add_permission(request) and self.has_change_permission(request)):
            raise PermissionDenied

        context = {
            **self.admin_site.each_context(request),
            'opts': self.model._meta,
            'title': 'Import rooms from PDF',
        }
        changelist_url = 'admin:timetable_requests_room_changelist'

        if request.method == 'POST' and 'confirm' in request.POST:
            # Step 2: the reviewed rows are submitted back.
            formset = RoomImportFormSet(request.POST, prefix='rooms')
            if formset.is_valid():
                created, updated = apply_room_import(formset)
                if created or updated:
                    self.message_user(
                        request,
                        f'Imported rooms: {created} created, {updated} updated.',
                        level=messages.SUCCESS,
                    )
                else:
                    self.message_user(request, 'No rooms were ticked, so nothing was imported.', level=messages.WARNING)
                return redirect(changelist_url)
            mark_existing(formset)
            context['formset'] = formset

        elif request.method == 'POST':
            # Step 1: read the uploaded PDF and show a preview.
            upload_form = RoomPdfUploadForm(request.POST, request.FILES)
            if upload_form.is_valid():
                try:
                    parsed = parse_rooms_from_pdf(upload_form.cleaned_data['pdf'])
                except PdfImportError as exc:
                    upload_form.add_error('pdf', str(exc))
                else:
                    formset = RoomImportFormSet(initial=initial_rows(parsed), prefix='rooms')
                    mark_existing(formset)
                    context['formset'] = formset
            context['upload_form'] = upload_form

        if 'formset' not in context:
            context.setdefault('upload_form', RoomPdfUploadForm())

        return TemplateResponse(request, 'admin/timetable_requests/room/import_pdf.html', context)


@admin.register(StaffProgrammeAssignment)
class StaffProgrammeAssignmentAdmin(admin.ModelAdmin):
    list_display = ('user', 'programme', 'role', 'is_active', 'assigned_by', 'assigned_at')
    list_filter = ('role', 'is_active', 'programme')
    search_fields = ('user__username', 'user__first_name', 'user__last_name', 'programme__name')
    autocomplete_fields = ('user', 'programme', 'assigned_by')
    list_select_related = ('user', 'programme', 'assigned_by')


class TimetableRequestHistoryInline(admin.TabularInline):
    """Read-only timeline shown at the bottom of each request."""

    model = TimetableRequestHistory
    extra = 0
    can_delete = False
    fields = ('created_at', 'action', 'old_status', 'new_status', 'performed_by', 'note')
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(TimetableRequest)
class TimetableRequestAdmin(admin.ModelAdmin):
    list_display = (
        'title_or_subject',
        'request_type',
        'programme',
        'requester',
        'status',
        'lecture_date',
        'submitted_at',
    )
    list_filter = ('status', 'request_type', 'programme', 'lecture_date')
    search_fields = (
        'title_or_subject',
        'course_code',
        'course_name',
        'requester__username',
        'requester__first_name',
        'requester__last_name',
    )
    date_hierarchy = 'submitted_at'
    list_select_related = ('programme', 'requester')
    autocomplete_fields = (
        'programme',
        'requester',
        'original_room',
        'preferred_alternative_room',
        'alternative_room_selected',
    )
    inlines = [TimetableRequestHistoryInline]

    fieldsets = (
        ('Request', {
            'fields': ('programme', 'requester', 'request_type', 'status', 'title_or_subject', 'reason'),
        }),
        ('Lecture', {
            'fields': (
                'course_code', 'course_name',
                'lecture_date', 'lecture_start_time', 'lecture_end_time',
                'original_room', 'preferred_alternative_room',
            ),
        }),
        ('Proposed slot', {
            'fields': ('proposed_date', 'proposed_start_time', 'proposed_end_time'),
        }),
        ('Review', {
            'fields': ('review_notes', 'reviewed_by', 'reviewed_at',
                       'alternative_room_selected', 'alternative_room_notes'),
        }),
        ('Approval', {
            'fields': ('approved_by', 'approved_at'),
        }),
        ('UniTime confirmation', {
            'fields': ('unitime_confirmed_by', 'unitime_confirmed_at', 'unitime_confirmation_note'),
        }),
        ('Timestamps', {
            'fields': ('submitted_at', 'created_at', 'updated_at'),
        }),
    )

    # Fields that only the workflow methods may change.
    workflow_fields = (
        'status',
        'reviewed_by', 'reviewed_at',
        'approved_by', 'approved_at',
        'unitime_confirmed_by', 'unitime_confirmed_at',
        'submitted_at', 'created_at', 'updated_at',
    )

    def get_readonly_fields(self, request, obj=None):
        readonly = list(self.workflow_fields)
        if obj is not None:
            # The requester and programme should not change after submission.
            readonly += ['requester', 'programme']
        return readonly

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if request.user.is_superuser:
            return queryset
        # Staff only see requests they submitted or review.
        return queryset.filter(pk__in=permissions.visible_requests(request.user).values('pk'))

    # -- actions: these call the model's workflow methods ------------------

    actions = ('action_start_review', 'action_approve', 'action_reject', 'action_confirm_in_unitime')

    def _apply(self, request, queryset, operation, success_label):
        """Run `operation(obj)` for each selected request, reporting per-request errors."""
        done = 0
        for obj in queryset:
            try:
                operation(obj)
                done += 1
            except ValidationError as exc:
                self.message_user(request, f'"{obj}": {" ".join(exc.messages)}', level=messages.ERROR)
            except PermissionDenied as exc:
                detail = str(exc) or 'You do not have permission to do that.'
                self.message_user(request, f'"{obj}": {detail}', level=messages.ERROR)
        if done:
            self.message_user(request, f'{done} request(s) {success_label}.', level=messages.SUCCESS)

    @admin.action(description='Start review of selected requests')
    def action_start_review(self, request, queryset):
        self._apply(request, queryset, lambda obj: obj.start_review(request.user), 'moved to review')

    @admin.action(description='Approve selected requests')
    def action_approve(self, request, queryset):
        self._apply(request, queryset, lambda obj: obj.approve(request.user), 'approved')

    @admin.action(description='Reject selected requests (uses the saved review notes)')
    def action_reject(self, request, queryset):
        self._apply(
            request, queryset, lambda obj: obj.reject(request.user, note=obj.review_notes), 'rejected'
        )

    @admin.action(description='Confirm selected requests as updated in UniTime')
    def action_confirm_in_unitime(self, request, queryset):
        self._apply(
            request, queryset, lambda obj: obj.confirm_in_unitime(request.user), 'confirmed in UniTime'
        )


@admin.register(TimetableRequestHistory)
class TimetableRequestHistoryAdmin(admin.ModelAdmin):
    """Audit log: view only."""

    list_display = ('created_at', 'request', 'action', 'old_status', 'new_status', 'performed_by')
    list_filter = ('action', 'new_status')
    search_fields = ('request__title_or_subject', 'performed_by__username', 'note')
    date_hierarchy = 'created_at'
    list_select_related = ('request', 'performed_by')

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if request.user.is_superuser:
            return queryset
        return queryset.filter(request__in=permissions.visible_requests(request.user).values('pk'))

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False