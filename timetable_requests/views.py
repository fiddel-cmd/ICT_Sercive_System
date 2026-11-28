from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .forms import ReviewNoteForm, SelectRoomForm

from . import permissions
from .forms import TimetableRequestForm
from .models import TimetableRequest


def request_home(request):
    return render(request, 'timetable_requests/home.html', {})


@login_required
def post_login_router(request):
    """Where LOGIN_REDIRECT_URL sends everyone; sorts them to their own landing page."""
    return redirect(permissions.landing_url_name(request.user))


@login_required
def request_create(request):
    # Users who are not lecturers on any programme cannot submit requests.
    if not permissions.submittable_programmes(request.user).exists():
        return render(request, 'timetable_requests/request_form.html', {'form': None}, status=403)

    if request.method == 'POST':
        form = TimetableRequestForm(request.POST, user=request.user)
        if form.is_valid():
            timetable_request = form.save(commit=False)
            # The requester always comes from the session, never from submitted data.
            timetable_request.requester = request.user
            timetable_request.save()
            messages.success(request, 'Your timetable request has been submitted for review.')
            return redirect('timetable_request_list')
    else:
        form = TimetableRequestForm(user=request.user)

    return render(request, 'timetable_requests/request_form.html', {'form': form})


@login_required
def request_list(request):
    """The logged-in user's own requests, newest first."""
    requests_qs = TimetableRequest.objects.filter(requester=request.user).select_related('programme')
    return render(request, 'timetable_requests/request_list.html', {'timetable_requests': requests_qs})


@login_required
@require_POST
def request_cancel(request, pk):
    # Filtering on requester means other people's requests simply return 404.
    timetable_request = get_object_or_404(TimetableRequest, pk=pk, requester=request.user)
    try:
        timetable_request.cancel(request.user)
    except ValidationError as exc:
        messages.error(request, ' '.join(exc.messages))
    except PermissionDenied as exc:
        messages.error(request, str(exc) or 'You cannot cancel this request.')
    else:
        messages.success(request, 'Your request has been cancelled.')
    return redirect('timetable_request_list')


# ---------------------------------------------------------------------------
# Detail page and review queue
# ---------------------------------------------------------------------------

@login_required
def request_detail(request, pk):
    """Full detail for one request, with its history and the actions this user may take."""
    timetable_request = get_object_or_404(
        TimetableRequest.objects.select_related('programme', 'requester').prefetch_related('history'),
        pk=pk,
    )
    if not permissions.can_view(request.user, timetable_request):
        raise Http404

    context = {
        'timetable_request': timetable_request,
        'history': timetable_request.history.select_related('performed_by'),
        'can_review': permissions.can_review(request.user, timetable_request),
        'can_confirm': permissions.can_confirm_in_unitime(request.user, timetable_request),
        'can_cancel': permissions.can_cancel(request.user, timetable_request),
        'reject_form': ReviewNoteForm(),
        'clarify_form': ReviewNoteForm(),
        'room_form': SelectRoomForm(),
    }
    return render(request, 'timetable_requests/request_detail.html', context)


@login_required
def review_queue(request):
    """Requests in programmes this user reviews, optionally filtered by status."""
    queryset = permissions.reviewable_requests(request.user).select_related('programme', 'requester')

    status = request.GET.get('status', '')
    if status:
        queryset = queryset.filter(status=status)

    return render(
        request,
        'timetable_requests/review_queue.html',
        {
            'timetable_requests': queryset,
            'status_choices': TimetableRequest.STATUS_CHOICES,
            'selected_status': status,
        },
    )


def _handle_workflow_action(request, pk, operation):
    """Shared plumbing for every POST-only review action below."""
    timetable_request = get_object_or_404(TimetableRequest, pk=pk)
    try:
        operation(timetable_request)
    except ValidationError as exc:
        messages.error(request, ' '.join(exc.messages))
    except PermissionDenied as exc:
        messages.error(request, str(exc) or 'You cannot perform that action.')
    else:
        messages.success(request, 'Request updated.')
    return redirect('timetable_request_detail', pk=pk)


@login_required
@require_POST
def request_start_review(request, pk):
    return _handle_workflow_action(request, pk, lambda obj: obj.start_review(request.user))


@login_required
@require_POST
def request_approve(request, pk):
    return _handle_workflow_action(request, pk, lambda obj: obj.approve(request.user))


@login_required
@require_POST
def request_reject(request, pk):
    form = ReviewNoteForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Please provide a reason for rejecting this request.')
        return redirect('timetable_request_detail', pk=pk)
    return _handle_workflow_action(
        request, pk, lambda obj: obj.reject(request.user, note=form.cleaned_data['note'])
    )


@login_required
@require_POST
def request_clarify(request, pk):
    form = ReviewNoteForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Please explain what clarification is needed.')
        return redirect('timetable_request_detail', pk=pk)
    return _handle_workflow_action(
        request, pk, lambda obj: obj.request_clarification(request.user, note=form.cleaned_data['note'])
    )


@login_required
@require_POST
def request_receive_clarification(request, pk):
    form = ReviewNoteForm(request.POST)
    note = form.cleaned_data['note'] if form.is_valid() else ''
    return _handle_workflow_action(
        request, pk, lambda obj: obj.receive_clarification(request.user, note=note)
    )


@login_required
@require_POST
def request_select_room(request, pk):
    form = SelectRoomForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Please choose a room.')
        return redirect('timetable_request_detail', pk=pk)
    return _handle_workflow_action(
        request,
        pk,
        lambda obj: obj.select_alternative_room(
            form.cleaned_data['room'], request.user, notes=form.cleaned_data['notes']
        ),
    )


@login_required
@require_POST
def request_confirm_in_unitime(request, pk):
    return _handle_workflow_action(request, pk, lambda obj: obj.confirm_in_unitime(request.user))