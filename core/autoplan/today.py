"""The PT scheduling coordinator's rows on the Today page (section 9b of the plan).

Today is a to-do list that clears itself: when the problem is fixed, the row goes. So
each list here is worked out from the state of things, never stored:

=========================  ============================================  ==========================
Section                    Shows                                          Clears when
=========================  ============================================  ==========================
Said No                    who said No, with the best three to ask        somebody new is asked
At risk                    silent at the answer-by date                   they answer, or another is asked
Swap to approve            centre changes where a swap was found          approved or turned down
Month ready to send        a built month with drafts nobody has sent      sent
Festival flags             dates near a blocking festival                 moved, or marked "keep"
Ready-to-conduct deadline  new teachers whose 2 months ran out            marked "seen"
Refused centre changes     for information                               marked "seen"
Due for IEO                no IEO work in nearly 6 months                 placed on an IEO
Minimum at risk            the plan cannot fit them in before a minimum   placed, or marked "seen"
=========================  ============================================  ==========================
"""

from datetime import timedelta

from django.db.models import Exists, OuterRef
from django.utils import timezone

from ..models import (
    Assignment,
    CentreChangeRequest,
    Invitation,
    PlanMonth,
    PlanSeen,
    Program,
    Region,
)
from . import months, people, rules
from .months import add_months, first_of

RECENT_DAYS = 60


def _open_seat(slot_ref="teacher_slot"):
    live = Assignment.objects.filter(teacher_slot=OuterRef(slot_ref), withdrawn_at__isnull=True)
    asked = Invitation.objects.filter(
        teacher_slot=OuterRef(slot_ref), status__in=[Invitation.Status.DRAFT, Invitation.Status.PENDING]
    )
    return Exists(live), Exists(asked)


def said_no(programs, today=None):
    """Planned seats somebody said No to, still empty and nobody new asked. Newest first."""
    today = today or timezone.localdate()
    filled, asked = _open_seat()
    rows = (
        Invitation.objects.filter(
            auto_planned=True,
            status=Invitation.Status.DECLINED,
            teacher_slot__program__in=programs,
            teacher_slot__program__start_date__gte=today,
            responded_at__gte=timezone.now() - timedelta(days=RECENT_DAYS),
        )
        .exclude(teacher_slot__program__status="cancelled")
        .annotate(filled=filled, asked=asked)
        .filter(filled=False, asked=False)
        .select_related("teacher__person", "teacher_slot__program__program_type", "teacher_slot__program__centre")
        .order_by("teacher_slot_id", "-responded_at")
    )
    latest = {}
    for invitation in rows:
        latest.setdefault(invitation.teacher_slot_id, invitation)
    return sorted(latest.values(), key=lambda i: i.teacher_slot.program.start_date)


def at_risk(programs):
    return list(
        Invitation.objects.filter(
            auto_planned=True,
            status=Invitation.Status.PENDING,
            at_risk_at__isnull=False,
            teacher_slot__program__in=programs,
        )
        .exclude(teacher_slot__program__status="cancelled")
        .select_related("teacher__person", "teacher_slot__program__program_type", "teacher_slot__program__centre")
        .order_by("teacher_slot__program__start_date")
    )


def swaps(programs):
    return list(
        CentreChangeRequest.objects.filter(
            status=CentreChangeRequest.Status.SWAP_PROPOSED, invitation__teacher_slot__program__in=programs
        ).select_related(
            "teacher__person",
            "wanted_centre",
            "invitation__teacher_slot__program__centre",
            "invitation__teacher_slot__program__program_type",
            "swap_with__teacher__person",
        )
    )


def refused(programs):
    rows = CentreChangeRequest.objects.filter(
        status__in=[
            CentreChangeRequest.Status.REFUSED,
            CentreChangeRequest.Status.OTHER_SAID_NO,
            CentreChangeRequest.Status.TURNED_DOWN,
        ],
        invitation__teacher_slot__program__in=programs,
        created_at__gte=timezone.now() - timedelta(days=RECENT_DAYS),
    ).select_related(
        "teacher__person", "wanted_centre", "invitation__teacher_slot__program__centre",
        "invitation__teacher_slot__program__program_type",
    )
    seen = set(PlanSeen.objects.filter(key__startswith="refused:").values_list("key", flat=True))
    found = []
    for row in rows:
        row.seen_key = f"refused:{row.pk}"
        if row.seen_key not in seen:
            found.append(row)
    return found


def months_ready(region_ids, today=None):
    """Built months, from next month on, with drafts not yet sent."""
    today = today or timezone.localdate()
    plans = PlanMonth.objects.filter(built_at__isnull=False, month__gte=first_of(today)).select_related("region")
    if region_ids is not None:
        plans = plans.filter(region_id__in=region_ids)
    types = rules.types().values()
    found = []
    for plan in plans.order_by("month", "region__name"):
        programs = months.in_month(Program.objects.filter(region=plan.region, program_type__in=types), plan.month)
        count = Invitation.objects.filter(
            status=Invitation.Status.DRAFT, teacher_slot__program__in=programs.exclude(status="cancelled")
        ).count()
        if count:
            plan.draft_count = count
            found.append(plan)
    return found


def plan_programs_ahead(programs, today=None, region=None):
    today = today or timezone.localdate()
    last = months.last_of(add_months(first_of(today), rules.get("pt-months-ahead", region)))
    types = rules.types().values()
    return (
        programs.filter(program_type__in=types, start_date__gt=today, start_date__lte=last)
        .exclude(status__in=["cancelled", "completed"])
        .select_related("program_type", "centre", "region")
        .order_by("start_date", "centre__name")
    )


def festival_flags(programs, today=None):
    return months.flagged(plan_programs_ahead(programs, today))


def ready_deadlines(region_profiles):
    rows = []
    for profiles in region_profiles.values():
        for profile in profiles.values():
            if profile.ready_by_time and not PlanSeen.objects.filter(key=f"ready:{profile.teacher.pk}").exists():
                profile.deadline = people.ready_deadline(profile)
                profile.seen_key = f"ready:{profile.teacher.pk}"
                rows.append(profile)
    return sorted(rows, key=lambda p: p.name)


def plan_began(region_id):
    """When the plan was first built in a region: the minimums' clocks start there for
    anybody with nothing on record, so day one does not flag the whole roster."""
    from django.db.models import Min

    first = PlanMonth.objects.filter(region_id=region_id, built_at__isnull=False).aggregate(first=Min("built_at"))["first"]
    return timezone.localdate(first) if first else None


def due_for_ieo(region_profiles, today=None):
    """People with no IEO work coming up whose six months run out within a month."""
    today = today or timezone.localdate()
    rows = []
    for region_id, profiles in region_profiles.items():
        began = plan_began(region_id)
        if began is None:
            continue
        for profile in profiles.values():
            deadline = people.ieo_deadline(profile, today, start=began)
            if deadline is not None and deadline <= today + timedelta(days=31):
                profile.ieo_due = deadline
                rows.append(profile)
    return sorted(rows, key=lambda p: (p.ieo_due, p.name))


def minimum_key(profile, what, deadline):
    return f"minimum:{profile.teacher.pk}:{what}:{deadline.isoformat()}"


def minimum_at_risk(region_profiles, today=None):
    """People whose conduct or support minimum runs out inside the months planned so far,
    with nothing of that kind lined up before it does."""
    today = today or timezone.localdate()
    rows = []
    for region_id, profiles in region_profiles.items():
        began = plan_began(region_id)
        if began is None:
            continue
        planned_to = months.last_of(add_months(first_of(today), rules.get("pt-months-ahead", region_id)))
        for profile in profiles.values():
            for what, deadline_of, test in (
                ("conduct", people.conduct_deadline, lambda d: d.kind == rules.SATSANG and d.role == "conducting"),
                ("support", people.support_deadline, lambda d: d.kind == rules.SATSANG and d.role in people.SUPPORT_ROLES),
            ):
                deadline = deadline_of(profile, today, start=began)
                if deadline is None or deadline > planned_to:
                    continue
                lined_up = any(test(d) and today <= d.day <= max(deadline, today) for d in profile.seats())
                if lined_up:
                    continue
                key = minimum_key(profile, what, deadline)
                if PlanSeen.objects.filter(key=key).exists():
                    continue
                rows.append({"profile": profile, "what": what, "deadline": deadline, "key": key})
    return sorted(rows, key=lambda r: (r["deadline"], r["profile"].name))


def region_profiles(region_ids, today=None):
    today = today or timezone.localdate()
    regions = Region.objects.filter(is_active=True)
    if region_ids is not None:
        regions = regions.filter(pk__in=region_ids)
    found = {}
    for region in regions:
        if not people.pool(region).exists():
            continue
        found[region.pk] = people.profiles(region, today, today)
    return found


def sections(programs, region_ids, today=None):
    """Everything the PT coordinator's part of Today shows."""
    from .picker import replacements

    today = today or timezone.localdate()
    no_rows = said_no(programs, today)
    for invitation in no_rows:
        invitation.best = replacements(invitation.teacher_slot)
    risk_rows = at_risk(programs)
    for invitation in risk_rows:
        invitation.best = replacements(invitation.teacher_slot)
    profiles = region_profiles(region_ids, today)
    return {
        "said_no": no_rows,
        "at_risk": risk_rows,
        "swaps": swaps(programs),
        "months_ready": months_ready(region_ids, today),
        "festivals": festival_flags(programs, today),
        "ready_deadlines": ready_deadlines(profiles),
        "refused": refused(programs),
        "due_ieo": due_for_ieo(profiles, today),
        "minimum_at_risk": minimum_at_risk(profiles, today),
    }


def badge(programs, region_ids):
    """How many rows need acting on — the number on the Today link. Cheap ones only."""
    filled, asked = _open_seat()
    no = (
        Invitation.objects.filter(
            auto_planned=True,
            status=Invitation.Status.DECLINED,
            teacher_slot__program__in=programs,
            teacher_slot__program__start_date__gte=timezone.localdate(),
            responded_at__gte=timezone.now() - timedelta(days=RECENT_DAYS),
        )
        .exclude(teacher_slot__program__status="cancelled")
        .annotate(filled=filled, asked=asked)
        .filter(filled=False, asked=False)
        .values("teacher_slot_id")
        .distinct()
        .count()
    )
    risk = Invitation.objects.filter(
        auto_planned=True, status=Invitation.Status.PENDING, at_risk_at__isnull=False, teacher_slot__program__in=programs
    ).count()
    swap = CentreChangeRequest.objects.filter(
        status=CentreChangeRequest.Status.SWAP_PROPOSED, invitation__teacher_slot__program__in=programs
    ).count()
    return no + risk + swap + len(months_ready(region_ids))
