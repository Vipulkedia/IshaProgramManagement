"""The one place that answers "may this person do this, to this program?".

Every screen asks here rather than working it out for itself, so a rule changes in one
spot. Two questions cover nearly everything:

- :func:`programs_for` — which programs this person can see at all. Lists are filtered
  through it, and a program outside it is a 404, never a 403: somebody looking after
  Noida has no business learning that a Lucknow program exists.
- :func:`can` — whether they may do one particular thing, optionally to one program.

The rules themselves live on :class:`~core.models.Login`; this module only applies them.
"""

from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import Http404
from django.shortcuts import redirect

from .models import Assignment, Invitation, Login, Program
from .models.access import ADD, ADMIN, DELETE, EDIT, LOCAL, NURTURE, PTPLAN, STAFF, VIEW

__all__ = [
    "ADD",
    "ADMIN",
    "DELETE",
    "EDIT",
    "LOCAL",
    "NURTURE",
    "PTPLAN",
    "STAFF",
    "VIEW",
    "can",
    "check_program",
    "login_for",
    "person_for",
    "programs_for",
    "regions_for",
    "requires",
    "requires_any",
    "staffing_audience",
    "teachers_for",
]


def login_for(user):
    """The Login behind a signed-in user, or None if they have been given no role.

    A Django superuser made from the command line has no Login row until somebody gives
    it one, and must not be locked out of the system they just installed — so they are
    treated as an admin.
    """
    if not user or not user.is_authenticated:
        return None
    login = getattr(user, "login", None)
    if login is None:
        try:
            login = Login.objects.select_related("person").get(user=user)
        except Login.DoesNotExist:
            login = None
    if login is None and user.is_superuser:
        return Login(user=user, role=Login.Role.ADMIN)
    return login


def person_for(user):
    """The Person behind a signed-in user. May be None."""
    login = login_for(user)
    return login.person if login and login.person_id else None


def programs_for(user, queryset=None):
    """Every program this user may see. An empty queryset when they may see none."""
    queryset = Program.objects.all() if queryset is None else queryset
    login = login_for(user)
    if login is None:
        return queryset.none()
    if login.is_admin:
        return queryset

    if login.is_teacher:
        teacher = login.teacher
        if teacher is None:
            return queryset.none()
        # The programs they are on, and the ones they have been asked about — an
        # invitation they are holding is a program they need to be able to open.
        on = Assignment.objects.filter(
            teacher=teacher, withdrawn_at__isnull=True
        ).values("teacher_slot__program_id")
        asked = Invitation.objects.filter(
            teacher=teacher, status=Invitation.Status.PENDING
        ).values("teacher_slot__program_id")
        return queryset.filter(Q(pk__in=on) | Q(pk__in=asked))

    regions = login.region_ids()
    if regions is not None:
        queryset = queryset.filter(region_id__in=regions)
    centres = login.centre_ids()
    if centres is not None:
        queryset = queryset.filter(centre_id__in=centres)
    types = login.program_type_ids()
    if types is not None:
        queryset = queryset.filter(program_type_id__in=types)
    return queryset


def regions_for(user):
    """The active regions this person works in, for pickers and filters."""
    from .models import Region

    regions = Region.objects.filter(is_active=True).order_by("name")
    login = login_for(user)
    if login is None:
        return regions.none()
    ids = login.region_ids()
    return regions if ids is None else regions.filter(pk__in=ids)


def teachers_for(user, queryset=None):
    """The teachers this person may see: those serving one of their regions.

    A teacher whose region is simply unrecorded stays visible to every region, the same
    rule the shortlist uses — missing data must not quietly hide somebody.
    """
    from .models import Teacher

    queryset = Teacher.objects.all() if queryset is None else queryset
    login = login_for(user)
    if login is None:
        return queryset.none()
    ids = login.region_ids()
    if ids is None:
        return queryset
    return queryset.filter(Q(serving_region_id__in=ids) | Q(serving_region__isnull=True))


def can(user, ability, program=None):
    """Whether ``user`` may do ``ability``, to ``program`` if one is given.

    ``add`` is checked against the program about to be created, so a login held to
    Sadhana Support cannot add a Hatha Yoga program by picking the other type.
    """
    login = login_for(user)
    if login is None or ability not in login.abilities:
        return False
    if program is None or login.is_admin:
        return True
    if program.pk is None:
        regions = login.region_ids()
        centres = login.centre_ids()
        types = login.program_type_ids()
        region_id = program.region_id or (program.centre.region_id if program.centre_id else None)
        return (
            (regions is None or region_id in regions)
            and (centres is None or program.centre_id in centres)
            and (types is None or program.program_type_id in types)
        )
    return programs_for(user).filter(pk=program.pk).exists()


def check_program(user, ability, program):
    """Raise unless ``user`` may do ``ability`` to ``program``.

    Outside their programs altogether is a 404, as though it did not exist. Inside them
    but without the right is a 403, because then they can see it and deserve to know
    why the button did nothing.
    """
    if not programs_for(user).filter(pk=program.pk).exists():
        raise Http404("No such program.")
    if not can(user, ability, program):
        raise PermissionDenied("You do not have permission to do that.")


def requires(ability):
    """Sign-in plus one ability, for views that are not about a single program.

    Teachers asking for a coordinator's page are sent to their own instead: the page
    simply is not for them, and an error would read as something having broken.
    """

    def decorator(view):
        @login_required
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            login = login_for(request.user)
            if login is not None and login.is_teacher:
                return redirect("my_calendar")
            if not can(request.user, ability):
                raise PermissionDenied("You do not have permission to see this page.")
            return view(request, *args, **kwargs)

        return wrapped

    return decorator


def requires_any(*abilities):
    """Sign-in plus at least one of several abilities — a page two roles share."""

    def decorator(view):
        @login_required
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            login = login_for(request.user)
            if login is not None and login.is_teacher:
                return redirect("my_calendar")
            if not any(can(request.user, ability) for ability in abilities):
                raise PermissionDenied("You do not have permission to see this page.")
            return view(request, *args, **kwargs)

        return wrapped

    return decorator


def nurturing_audience(region_id):
    """The Ishanga nurturing coordinators for a region — told about unshared feedback."""
    logins = Login.objects.filter(
        role=Login.Role.NURTURING,
        regions=region_id,
        person__isnull=False,
        person__is_active=True,
        user__is_active=True,
    ).select_related("person")
    return [login.person for login in logins]


def staffing_audience(program):
    """Who decides about staffing this program: the admins, and its staffing coordinators.

    Told when an invitation is declined or runs out, so somebody picks the next teacher.
    Custom logins that may edit the program count too — the Sadhana Support scheduler
    does the staffing for the programs they look after.
    """
    people, seen = [], set()
    logins = Login.objects.filter(
        Q(role=Login.Role.ADMIN)
        | Q(role=Login.Role.STAFFING)
        | Q(role=Login.Role.HY_STAFFING)
        | Q(role=Login.Role.PT_SCHEDULING)
        | Q(role=Login.Role.CUSTOM, can_edit=True),
        person__isnull=False,
        person__is_active=True,
        user__is_active=True,
    ).select_related("person", "user")
    for login in logins:
        if not login.is_admin and not can(login.user, STAFF, program):
            continue
        if login.person_id not in seen:
            seen.add(login.person_id)
            people.append(login.person)
    return people


def pt_audience(region_id):
    """Who hears about the part-time plan in a region: its PT scheduling coordinators,
    and the admins as their backup (decided 11 Dec 2026)."""
    people, seen = [], set()
    logins = Login.objects.filter(
        Q(role=Login.Role.ADMIN) | Q(role=Login.Role.PT_SCHEDULING, regions=region_id),
        person__isnull=False,
        person__is_active=True,
        user__is_active=True,
    ).select_related("person")
    for login in logins.order_by("role", "person__full_name"):
        if login.person_id not in seen:
            seen.add(login.person_id)
            people.append(login.person)
    return people
