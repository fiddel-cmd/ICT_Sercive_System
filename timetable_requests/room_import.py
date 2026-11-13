"""Import rooms from a UniTime "room timetable" PDF export.

The export lists each room as two lines at the top of its section:

    CB LT 1
    (150, 40.00)

The first number is the room's capacity. Everything else in the PDF (the weekly
grid and scheduled classes) is ignored here.

The parser only reads text-based PDFs. A scanned PDF has no text to read.
"""

import re
from dataclasses import dataclass

from django import forms
from django.db import transaction
from django.forms import BaseFormSet, formset_factory

from .models import Room

# Matches the "(capacity, second number)" line under each room's name.
HEADER_RE = re.compile(r'^\(\s*(\d+)\s*,\s*(\d+(?:\.\d+)?)\s*\)$')

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB


class PdfImportError(Exception):
    """Raised with a user-friendly message when a PDF can't be turned into rooms."""


@dataclass
class ParsedRoom:
    code: str
    building: str
    name: str
    capacity: int
    page: int


def split_label(label):
    """'CB LT 1' -> ('CB', 'LT 1'). Two-word labels such as 'Hall A' have no building."""
    tokens = label.split()
    if len(tokens) >= 3:
        return tokens[0], ' '.join(tokens[1:])
    return '', label


def parse_rooms_from_pdf(file_obj):
    """Return a list of ParsedRoom found in a UniTime room timetable PDF."""
    from pypdf import PdfReader

    try:
        reader = PdfReader(file_obj)
        if reader.is_encrypted:
            raise PdfImportError('This PDF is password-protected. Export an unprotected copy and try again.')
        page_texts = [(page.extract_text() or '') for page in reader.pages]
    except PdfImportError:
        raise
    except Exception as exc:  # pypdf raises several unrelated exception types on bad files
        raise PdfImportError('This file could not be read as a PDF.') from exc

    if not any(text.strip() for text in page_texts):
        raise PdfImportError(
            'No selectable text found. This looks like a scanned PDF. '
            'Please export the room timetable directly from UniTime instead.'
        )

    rooms, seen = [], set()
    for page_number, text in enumerate(page_texts, start=1):
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        for index, line in enumerate(lines):
            if index == 0 or not HEADER_RE.match(line):
                continue
            label = ' '.join(lines[index - 1].split())
            if not label or len(label) > 50:
                continue
            key = label.casefold()
            if key in seen:
                continue
            seen.add(key)
            building, name = split_label(label)
            rooms.append(
                ParsedRoom(
                    code=label,
                    building=building,
                    name=name,
                    capacity=int(HEADER_RE.match(line).group(1)),
                    page=page_number,
                )
            )

    if not rooms:
        raise PdfImportError(
            'No rooms were found. Is this a UniTime room timetable export? '
            'Each room should appear as its name followed by a line like "(150, 40.00)".'
        )
    return rooms


# ---------------------------------------------------------------------------
# Forms
# ---------------------------------------------------------------------------

class RoomPdfUploadForm(forms.Form):
    pdf = forms.FileField(label='UniTime room timetable (PDF)')

    def clean_pdf(self):
        upload = self.cleaned_data['pdf']
        if not upload.name.lower().endswith('.pdf'):
            raise forms.ValidationError('Please upload a .pdf file.')
        if upload.size > MAX_UPLOAD_BYTES:
            raise forms.ValidationError('That file is larger than 10 MB.')
        if upload.read(5) != b'%PDF-':
            raise forms.ValidationError('That file does not look like a PDF.')
        upload.seek(0)
        return upload


class RoomImportRowForm(forms.Form):
    include = forms.BooleanField(required=False)
    code = forms.CharField(max_length=50)
    name = forms.CharField(max_length=200, required=False)
    building = forms.CharField(max_length=200, required=False)
    capacity = forms.IntegerField(min_value=0, required=False)


class BaseRoomImportFormSet(BaseFormSet):
    def clean(self):
        super().clean()
        if any(form.errors for form in self.forms):
            return
        codes = [
            form.cleaned_data['code'].casefold()
            for form in self.forms
            if form.cleaned_data.get('include')
        ]
        if len(codes) != len(set(codes)):
            raise forms.ValidationError('Two ticked rows have the same room code. Each code must be unique.')


RoomImportFormSet = formset_factory(
    RoomImportRowForm, formset=BaseRoomImportFormSet, extra=0, max_num=2000, absolute_max=3000
)


def initial_rows(parsed_rooms):
    """Starting values for the preview. Rooms that already exist start unticked."""
    existing = set(Room.objects.filter(code__in=[r.code for r in parsed_rooms]).values_list('code', flat=True))
    return [
        {
            'include': room.code not in existing,
            'code': room.code,
            'name': room.name,
            'building': room.building,
            'capacity': room.capacity,
        }
        for room in parsed_rooms
    ]


def mark_existing(formset):
    """Flag each preview row with `is_existing` so the template can label it."""
    codes = [form['code'].value() for form in formset.forms if form['code'].value()]
    existing = set(Room.objects.filter(code__in=codes).values_list('code', flat=True))
    for form in formset.forms:
        form.is_existing = form['code'].value() in existing


def apply_room_import(formset):
    """Create or update the ticked rows. Returns (created_count, updated_count)."""
    created = updated = 0
    with transaction.atomic():
        for form in formset.forms:
            data = form.cleaned_data
            if not data.get('include'):
                continue
            _, was_created = Room.objects.update_or_create(
                code=data['code'],
                defaults={
                    'name': data['name'],
                    'building': data['building'],
                    'capacity': data['capacity'],
                },
            )
            if was_created:
                created += 1
            else:
                updated += 1
    return created, updated