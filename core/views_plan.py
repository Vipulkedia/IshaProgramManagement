"""Screens for the part-time plan (core/autoplan).

For the PT scheduling coordinator (and the admins, their backup):

- **Part-time plan** (``/pt/``) — the coming months: build, look over, send.
- **One month** (``/pt/2027-04/``) — every program and seat, who the plan chose and why,
  what is short and who could fill it.
- **Part-time rules** (``/pt/rules/``) — every number, per region, with its default
  and who changed it last; where each kind is held; the nearby centres.

For part-timers, with no sign-in — the link in their message is the key, like the
Accept and Decline links already are:

- **Ask for a centre change** (``/reply/<token>/centre/``).
- **Answer a swap** (``/swap/<token>/``).

And on their own page (signed in): **I'm ready to conduct**.
"""

from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import access, inviting, models, quarterplan
from .access import NURTURE, PTPLAN, STAFF
from .autoplan import answers, calendar, months, people, picker, quarters, rules, sending
from .autoplan.months import add_months, first_of


# ------------------------------------------------------------------------- helpers


def pt_region(request):
    """The region this page is about: the one asked for, if theirs, else their first
    region that has part-timers to plan."""
    regions = access.regions_for(request.user)
    wanted = request.POST.get("region") or request.GET.get("region", "")
    if str(wanted).isdigit():
        found = regions.filter(pk=int(wanted)).first()
        if found:
            return found, regions
    for region in regions:
        if people.pool(region).exists():
            return region, regions
    return regions.first(), regions


def parse_month(text):
    try:
        year, month = (int(part) for part in str(text).split("-"))
        return date(year, month, 1)
    except (TypeError, ValueError):
        raise Http404("No such month.")


def person_of(request):
    return access.person_for(request.user)


def back_to_month(region, month):
    return redirect(f"{reverse('pt_month', args=[f'{month:%Y-%m}'])}?region={region.pk}")


SEAT_STATE = {
    "yes": ("said yes", "pill-ok"),
    "asked": ("asked", "pill-warn"),
    "risk": ("at risk — no answer", "pill-danger"),
    "draft": ("draft — not told yet", "pill-quiet"),
    "no": ("said no", "pill-danger"),
    "empty": ("empty", "pill-quiet"),
}


def seat_rows(program, seats=None):
    """Every seat on a program — or just these seats — with who holds it and how."""
    rows = []
    if seats is None:
        seats = program.teacher_slots.filter(support_job__isnull=True).select_related("required_training").order_by("sort_order", "pk")
    for seat in seats:
        live = seat.assignments.filter(withdrawn_at__isnull=True).select_related("teacher__person", "invitation").first()
        offer = seat.invitations.filter(
            status__in=[models.Invitation.Status.DRAFT, models.Invitation.Status.PENDING]
        ).select_related("teacher__person").first()
        declined = seat.invitations.filter(status=models.Invitation.Status.DECLINED).select_related("teacher__person").order_by("-responded_at").first()
        row = {"seat": seat, "teacher": None, "state": "empty", "why": "", "invitation": None, "declined": None}
        if live:
            row.update(teacher=live.teacher, state="yes", why=live.invitation.why if live.invitation_id else "")
        elif offer:
            state = "draft" if offer.status == models.Invitation.Status.DRAFT else ("risk" if offer.at_risk_at else "asked")
            row.update(teacher=offer.teacher, state=state, why=offer.why, invitation=offer)
        elif declined:
            row.update(declined=declined)
        row["label"], row["pill"] = SEAT_STATE["no" if row["state"] == "empty" and declined else row["state"]]
        rows.append(row)
    return rows


def month_summary(region, month, today):
    programs = list(sending.month_programs(region, month))
    plan = models.PlanMonth.objects.filter(region=region, month=month).first()
    required = held = drafts = short = 0
    for program in programs:
        for seat in program.teacher_slots.filter(is_required=True, support_job__isnull=True):
            required += 1
            if picker.is_empty(seat):
                short += 1
            else:
                held += 1
        drafts += sending.drafts([program]).count()
    return {
        "month": month,
        "plan": plan,
        "programs": len(programs),
        "required": required,
        "held": held,
        "short": short,
        "drafts": drafts,
        "past": month <= first_of(today),
    }


# ------------------------------------------------------------- the coordinator's pages


@access.requires(PTPLAN)
def pt_plan(request):
    """The coming months, one row each: build, look over, send."""
    today = timezone.localdate()
    region, regions = pt_region(request)
    if region is None:
        return render(request, "pt_plan.html", {"nav": "ptplan", "region": None, "regions": regions})
    ahead = rules.get("pt-months-ahead", region)
    shown = [add_months(first_of(today), n) for n in range(0, ahead + 2)]
    pool = list(people.pool(region))
    no_home = [t for t in pool if not t.home_centre_id and not t.additional_centres.exists()]
    return render(
        request,
        "pt_plan.html",
        {
            "nav": "ptplan",
            "region": region,
            "regions": regions,
            "months": [month_summary(region, month, today) for month in shown],
            "quarters": [quarter_summary(region, first, today) for first in (
                quarterplan.quarter_of(today), quarters.next_quarter(today))],
            "ahead": ahead,
            "planning_on": rules.get("pt-planning-on", region),
            "auto_send": rules.get("pt-auto-send", region),
            "calendar_date": calendar.last_refreshed(),
            "ekadashi_known": models.CalendarDay.objects.filter(is_ekadashi=True, start__gte=today).count(),
            "pool_count": len(pool),
            "no_home": no_home,
            "kinds": [(rules.KIND_NAMES[k], rules.program_type(k), rules.centres_for(k, region)) for k in rules.KINDS],
        },
    )


@access.requires(PTPLAN)
def pt_month(request, month):
    """One month: every program, every seat, who and why; what is short and who could help."""
    month = parse_month(month)
    today = timezone.localdate()
    region, regions = pt_region(request)
    if region is None:
        raise Http404("No region.")
    programs = list(sending.month_programs(region, month))
    kinds = []
    for program in programs:
        kind = rules.kind_of(program)
        if program.start_date > today and kind and kind not in [k for k, _, _ in kinds]:
            kinds.append((kind, picker.kind_label(program), sum(1 for p in programs if rules.kind_of(p) == kind and p.start_date > today)))
    rows = []
    for program in programs:
        seats = seat_rows(program)
        for row in seats:
            if row["state"] == "empty" and row["seat"].is_required and program.start_date > today:
                row["best"] = picker.replacements(row["seat"])
        rows.append(
            {
                "program": program,
                "kind": rules.kind_of(program),
                "seats": seats,
                "flags": months.festival_flags(program),
                "kept": models.PlanSeen.objects.filter(key=months.festival_key(program)).exists(),
                "sent": inviting.is_sent(program),
            }
        )
    # The IE support jobs the plan fills (14 Dec 2026): Step 7 and the 40-day groups.
    ie_groups = {}
    for program, seat in picker.ie_seats(region, month, today):
        ie_groups.setdefault((program.pk, seat.support_job_id), (program, seat.support_job, []))[2].append(seat)
    ie_rows = []
    ie_run = picker.Run(region, month, today, programs=[]) if ie_groups else None
    for program, job, seats in ie_groups.values():
        rows_here = seat_rows(program, seats)
        for row in rows_here:
            if row["state"] == "empty" and program.start_date > today:
                row["best"] = picker.replacements_with(ie_run, row["seat"])
        ie_rows.append({
            "program": program,
            "label": job.label if job else f"{program.type_label} supporting",
            "start": job.start_date if job else program.start_date,
            "end": job.end_date if job else program.end_date,
            "seats": rows_here,
            "sent": inviting.is_sent(program),
        })
    return render(
        request,
        "pt_month.html",
        {
            "nav": "ptplan",
            "region": region,
            "regions": regions,
            "month": month,
            "summary": month_summary(region, month, today),
            "rows": rows,
            "ie_rows": ie_rows,
            "kinds": kinds,
            "states": SEAT_STATE,
            "previous": add_months(month, -1),
            "next": add_months(month, 1),
            "quarter_label": quarterplan.label(quarterplan.quarter_of(month)),
        },
    )


def quarter_summary(region, first, today):
    """One quarter of the part-time plan: its days, and how far it has got."""
    open_day, remind_day, _ = quarters.key_days(region, first)
    return {
        "first": first,
        "label": quarterplan.label(first),
        "open_day": open_day,
        "remind_day": quarters.remind_on(region, first),
        "build_day": quarters.build_on(region, first),
        "opened": quarters.opened_on(region, first),
        "built": quarters.built_on(region, first),
        "drafts": quarters.drafts_in(region, first, today),
        "bundles": models.QuarterBundle.objects.filter(region=region, first=first, part_time=True).count(),
        "started": first <= today,
    }


@access.requires(PTPLAN)
@require_POST
def pt_quarter(request):
    """The coordinator's hand on the quarter: open the opt-out week now, or build now."""
    region, _ = pt_region(request)
    first = quarterplan.parse(request.POST.get("quarter"))
    if region is None or first is None or quarterplan.last_day(first) < timezone.localdate():
        messages.error(request, "That quarter has passed.")
        return redirect("pt_plan")
    label = quarterplan.label(first)
    action = request.POST.get("action")
    if action == "open":
        made, asked = quarters.open_quarter(region, first)
        messages.success(
            request,
            f"{label}: opt-out week open. {len(made)} program(s) made; {asked} part-timer(s) asked to mark what they can't do.",
        )
    elif action == "build":
        calendar.refresh_if_stale()
        made, notes, filled = quarters.build_quarter(region, first, by=person_of(request))
        words = [f"{len(made)} program(s) made", f"{len(filled.placed)} people drafted"]
        if filled.short:
            words.append(f"{len(filled.short)} required seat(s) nobody could fill")
        messages.success(request, f"{label}: " + ", ".join(words) + ". Nobody has been told yet.")
        for note in notes + filled.notes:
            messages.warning(request, note)
    return redirect(f"{reverse('pt_plan')}?region={region.pk}")


@access.requires(PTPLAN)
@require_POST
def pt_build(request):
    region, _ = pt_region(request)
    month = parse_month(request.POST.get("month"))
    if region is None or month < first_of(timezone.localdate()):
        messages.error(request, "That month has passed.")
        return redirect("pt_plan")
    calendar.refresh_if_stale()
    made, filled = sending.build(region, month, by=person_of(request))
    words = [f"{len(made.created)} program(s) made", f"{len(filled.placed)} people drafted"]
    if filled.short:
        words.append(f"{len(filled.short)} required seat(s) nobody could fill")
    messages.success(request, f"{month:%B %Y}: " + ", ".join(words) + ". Nobody has been told yet.")
    for note in made.notes + filled.notes:
        messages.warning(request, note)
    return back_to_month(region, month)


@access.requires(PTPLAN)
@require_POST
def pt_cancel(request):
    """Cancel one date, or every date of one kind in a month (say, a month the region
    skips). Cancelled dates are never made again; each can be brought back from its
    program page."""
    from . import lifecycle

    region, _ = pt_region(request)
    month = parse_month(request.POST.get("month"))
    if region is None:
        raise Http404("No region.")
    today = timezone.localdate()
    programs = [p for p in sending.month_programs(region, month) if p.start_date > today and p.status != "completed"]
    if request.POST.get("program"):
        programs = [p for p in programs if str(p.pk) == request.POST["program"]]
    else:
        kind = request.POST.get("kind", "")
        programs = [p for p in programs if rules.kind_of(p) == kind]
    for program in programs:
        lifecycle.cancel(program, user=request.user, note="Cancelled from the part-time plan.")
    if programs:
        messages.success(request, f"{len(programs)} date(s) cancelled. They will not be made again.")
    else:
        messages.error(request, "Nothing to cancel.")
    return back_to_month(region, month)


@access.requires(PTPLAN)
@require_POST
def pt_send(request):
    region, _ = pt_region(request)
    month = parse_month(request.POST.get("month"))
    if region is None:
        raise Http404("No region.")
    first = quarterplan.quarter_of(month)
    bundles, _, skipped = quarters.send_quarter(region, first, by=person_of(request))
    placed = sum(bundle.invitations.count() for bundle in bundles)
    messages.success(
        request,
        f"{quarterplan.label(first)}: {len(bundles)} people put on {placed} date(s), one notice each.",
    )
    for invitation, why in skipped:
        messages.warning(
            request,
            f"Left as a draft: {invitation.teacher.person.full_name}, {invitation.teacher_slot.program.type_label} "
            f"on {invitation.teacher_slot.starts:%a %d %b} — {why}.",
        )
    if request.POST.get("back") == "plan":
        return redirect(f"{reverse('pt_plan')}?region={region.pk}")
    return back_to_month(region, month)


@access.requires(PTPLAN)
@require_POST
def pt_calendars(request):
    done = calendar.refresh()
    for source, result in done.items():
        label = dict(models.CalendarDay.Source.choices)[source]
        if isinstance(result, int):
            messages.success(request, f"{label}: {result} entries.")
        else:
            messages.error(request, f"{label}: {result}. The last copy is kept.")
    return redirect(request.POST.get("next") or "pt_plan")


@access.requires(PTPLAN)
@require_POST
def pt_ask(request):
    """Ask somebody for a seat — a replacement after a No, or for a seat left empty.

    Before the month is sent it is a draft like the rest; after, they are asked at once.
    A silent person "at risk" in the seat is taken off first.
    """
    slot = get_object_or_404(models.TeacherSlot.objects.select_related("program"), pk=request.POST.get("slot"))
    teacher = get_object_or_404(models.Teacher, pk=request.POST.get("teacher"))
    access.check_program(request.user, STAFF, slot.program)
    by = person_of(request)
    try:
        with transaction.atomic():
            current = slot.invitations.filter(status=models.Invitation.Status.PENDING).first()
            if current is not None:
                inviting.withdraw_invitation(current, by=by)
            invitation = inviting.place(slot, teacher, by=by)
            invitation.auto_planned = True
            invitation.why = (request.POST.get("why") or "")[:200]
            invitation.save(update_fields=["auto_planned", "why"])
            if inviting.is_sent(slot.program) or current is not None:
                inviting.send(invitation, by=by, kind=models.StaffingEvent.Kind.ASKED)
                messages.success(request, f"{teacher.person.full_name} has been asked.")
            else:
                messages.success(request, f"{teacher.person.full_name} drafted. Send the month when ready.")
    except ValueError as error:
        messages.error(request, str(error))
    return redirect(request.POST.get("next") or "staffing")


@access.requires(PTPLAN)
@require_POST
def pt_seen(request):
    key = (request.POST.get("key") or "").strip()[:80]
    if key:
        models.PlanSeen.objects.get_or_create(key=key, defaults={"by": person_of(request)})
    return redirect(request.POST.get("next") or "staffing")


@access.requires(PTPLAN)
@require_POST
def pt_swap(request, pk, decision):
    row = get_object_or_404(models.CentreChangeRequest, pk=pk)
    access.check_program(request.user, STAFF, row.program)
    try:
        if decision == "approve":
            answers.approve_swap(row, by=person_of(request))
            messages.success(request, f"{row.swap_with.teacher.person.full_name} has been asked to swap.")
        else:
            answers.turn_down_swap(row, by=person_of(request))
            messages.success(request, f"Turned down. {row.teacher.person.full_name} has been told.")
    except ValueError as error:
        messages.error(request, str(error))
    return redirect(request.POST.get("next") or "staffing")


# --------------------------------------------------------------------- the rules page


def last_changes(region):
    changes = {}
    for change in models.SettingChange.objects.filter(region=region, key__startswith="pt-").select_related("by"):
        changes.setdefault(change.key, change)
    return changes


@access.requires(PTPLAN)
def pt_rules(request):
    """Every number in the part-time plan, for one region, on one page."""
    region, regions = pt_region(request)
    if region is None:
        raise Http404("No region.")
    centres = list(models.Centre.objects.filter(region=region, is_active=True).order_by("name").prefetch_related("nearby"))
    errors = {}
    if request.method == "POST":
        user = request.user
        reset = request.POST.get("reset")
        if reset in rules.BY_KEY:
            models.RegionSetting.objects.filter(region=region, key=reset).delete()
            messages.success(request, f"“{rules.BY_KEY[reset].label}” is back to the starting value.")
            return redirect(f"{reverse('pt_rules')}?region={region.pk}")
        changed = 0
        with transaction.atomic():
            for rule in rules.RULES:
                if rule.key in rules.SHARED_ONLY and not access.can(user, access.ADMIN):
                    continue
                target = None if rule.key in rules.SHARED_ONLY else region
                if rule.kind == "bool":
                    value = "yes" if request.POST.get(rule.key) else "no"
                else:
                    value = (request.POST.get(rule.key) or "").strip()
                    if rule.kind == "int":
                        if not value.lstrip("-").isdigit() or not rule.low <= int(value) <= rule.high:
                            errors[rule.key] = f"A whole number from {rule.low} to {rule.high}."
                            continue
                    if rule.key == "pt-reminder-weeks":
                        weeks = [p.strip() for p in value.split(",") if p.strip()]
                        if not all(w.isdigit() for w in weeks):
                            errors[rule.key] = "Whole numbers separated by commas, like 5, 4."
                            continue
                current = rules.as_text(rule, rules.get(rule.key, target))
                if value != current:
                    rules.put(rule.key, value, region=target, user=user)
                    changed += 1
            for kind in rules.KINDS:
                ticked = sorted(int(v) for v in request.POST.getlist(f"centres-{kind}") if v.isdigit())
                current = sorted(c.pk for c in rules.centres_for(kind, region))
                if ticked != current:
                    rules.put(rules.centres_key(kind), ",".join(str(i) for i in ticked), region=region, user=user)
                    changed += 1
            by_id = {c.pk: c for c in centres}
            for centre in centres:
                ticked = {int(v) for v in request.POST.getlist(f"nearby-{centre.pk}") if v.isdigit() and int(v) in by_id}
                ticked.discard(centre.pk)
                if ticked != {c.pk for c in centre.nearby.all()}:
                    centre.nearby.set(ticked)
                    changed += 1
            for centre in rules.centres_for(rules.EKADASHI, region):
                venue = request.POST.get(f"ekadashi-venue-{centre.pk}", "")
                if venue.isdigit() and venue != str(getattr(rules.ekadashi_venue(centre), "pk", "")):
                    rules.put(f"pt-ekadashi-venue-{centre.pk}", venue, region=region, user=user)
                    changed += 1
                reach = sorted(int(v) for v in request.POST.getlist(f"ekadashi-reach-{centre.pk}") if v.isdigit())
                if reach and set(reach) | {centre.pk} != rules.ekadashi_reach(centre):
                    rules.put(f"pt-ekadashi-reach-{centre.pk}", ",".join(str(i) for i in reach), region=region, user=user)
                    changed += 1
            if errors:
                transaction.set_rollback(True)
        if not errors:
            messages.success(request, f"Saved — {changed} change(s)." if changed else "Nothing had changed.")
            return redirect(f"{reverse('pt_rules')}?region={region.pk}")
        messages.error(request, "Some values need fixing; nothing was saved.")
        centres = list(models.Centre.objects.filter(region=region, is_active=True).order_by("name").prefetch_related("nearby"))

    own = set(models.RegionSetting.objects.filter(region=region).values_list("key", flat=True))
    changes = last_changes(region)
    groups = []
    for group in rules.GROUPS:
        items = []
        for rule in rules.RULES:
            if rule.group != group:
                continue
            target = None if rule.key in rules.SHARED_ONLY else region
            items.append(
                {
                    "rule": rule,
                    "value": request.POST.get(rule.key) if errors else rules.get(rule.key, target),
                    "default": rules.as_text(rule, rule.default),
                    "own": rule.key in own,
                    "change": changes.get(rule.key),
                    "error": errors.get(rule.key),
                    "shared": rule.key in rules.SHARED_ONLY,
                }
            )
        groups.append((group, items))
    ekadashi_centres = []
    for centre in rules.centres_for(rules.EKADASHI, region):
        ekadashi_centres.append(
            {
                "centre": centre,
                "venues": centre.venues.filter(is_active=True).order_by("name"),
                "venue": rules.ekadashi_venue(centre),
                "reach": rules.ekadashi_reach(centre),
            }
        )
    return render(
        request,
        "pt_rules.html",
        {
            "nav": "ptplan",
            "region": region,
            "regions": regions,
            "groups": groups,
            "centres": centres,
            "kind_rows": [
                (kind, rules.KIND_NAMES[kind], {c.pk for c in rules.centres_for(kind, region)}) for kind in rules.KINDS
            ],
            "ekadashi_centres": ekadashi_centres,
            "is_admin": access.can(request.user, access.ADMIN),
            "calendar_date": calendar.last_refreshed(),
        },
    )


# ------------------------------------------------------------------ the part-timer


def centre_change(request, token):
    """Ask for another centre on one planned date. No sign-in: the token is the key."""
    invitation = get_object_or_404(
        models.Invitation.objects.select_related(
            "teacher__person", "teacher_slot__program__program_type", "teacher_slot__program__centre"
        ),
        token=token,
    )
    program = invitation.teacher_slot.program
    problem = ""
    if not answers.holds(invitation):
        problem = "You are no longer on this date, so there is nothing to change."
    else:
        problem = answers.too_late(invitation)
    options = answers.centre_options(invitation) if not problem else []
    done = None
    error = ""
    if request.method == "POST" and not problem:
        wanted = request.POST.get("centre", "")
        if not wanted.isdigit():
            error = "Please choose a centre."
        else:
            try:
                done = answers.request_centre_change(invitation, int(wanted), request.POST.get("note", ""))
            except ValueError as exc:
                error = str(exc)
    return render(
        request,
        "pt_centre_change.html",
        {
            "invitation": invitation,
            "program": program,
            "problem": problem,
            "options": options,
            "done": done,
            "error": error,
            "open_request": invitation.centre_requests.filter(status__in=models.CentreChangeRequest.OPEN).first(),
        },
    )


def swap_answer(request, token):
    """The other person in a swap says Yes or No. No sign-in: the token is the key."""
    row = get_object_or_404(
        models.CentreChangeRequest.objects.select_related(
            "teacher__person", "wanted_centre", "invitation__teacher_slot__program__centre",
            "swap_with__teacher__person", "swap_with__teacher_slot__program__centre",
        ),
        token=token,
    )
    if row.swap_with is None:
        raise Http404("No such swap.")
    answered = ""
    error = ""
    if request.method == "POST" and row.status == models.CentreChangeRequest.Status.SWAP_ASKED:
        yes = request.POST.get("decision") == "yes"
        try:
            answers.answer_swap(row, yes)
            answered = (
                "Thank you — you have swapped, and you are confirmed at the new centre."
                if yes
                else "Thank you. Nothing changes for you."
            )
        except ValueError as exc:
            error = str(exc)
    return render(request, "pt_swap.html", {"row": row, "answered": answered, "error": error})


@login_required
@require_POST
def ready_to_conduct(request):
    login = access.login_for(request.user)
    teacher = login.teacher if login else None
    if teacher is None:
        return redirect("dashboard")
    try:
        answers.press_ready(teacher)
        messages.success(request, "Thank you. You will be given satsangs to conduct, with an experienced Ishanga beside you at first.")
    except ValueError as error:
        messages.error(request, str(error))
    return redirect("my_programs")


@access.requires_any(STAFF, NURTURE)
@require_POST
def teacher_planning(request, pk):
    """The part-time planning facts on a teacher's page: weekdays, Ekadashi, IE days, centres."""
    teacher = get_object_or_404(access.teachers_for(request.user), pk=pk)
    teacher.free_on_weekdays = bool(request.POST.get("free_on_weekdays"))
    teacher.can_do_ekadashi = bool(request.POST.get("can_do_ekadashi"))
    preference = request.POST.get("ie_preference", "")
    teacher.ie_preference = preference if preference in dict(models.Teacher.IePreference.choices) else ""
    teacher.save(update_fields=["free_on_weekdays", "can_do_ekadashi", "ie_preference"])
    if "centres" in request.POST:
        region_centres = models.Centre.objects.filter(region=teacher.serving_region_id)
        ids = [int(v) for v in request.POST.getlist("additional_centres") if v.isdigit()]
        teacher.additional_centres.set(region_centres.filter(pk__in=ids).exclude(pk=teacher.home_centre_id))
    messages.success(request, f"Saved {teacher.person.full_name}'s planning details.")
    return redirect("teacher_detail", pk=teacher.pk)


def my_plan_context(teacher, today=None):
    """What a part-timer's own page shows about the plan: their stage if newly trained,
    swaps they are asked about, and their recent centre change requests."""
    today = today or timezone.localdate()
    return {
        "stage": answers.stage_of(teacher, today),
        "swap_asks": models.CentreChangeRequest.objects.filter(
            swap_with__teacher=teacher, status=models.CentreChangeRequest.Status.SWAP_ASKED
        ).select_related("teacher__person", "wanted_centre", "invitation__teacher_slot__program__centre", "swap_with__teacher_slot__program"),
        "my_requests": models.CentreChangeRequest.objects.filter(
            teacher=teacher, invitation__teacher_slot__program__start_date__gte=today
        ).select_related("wanted_centre", "invitation__teacher_slot__program__program_type", "invitation__teacher_slot__program__centre")[:10],
        "support_needed": rules.get("pt-new-support-first", teacher.serving_region_id),
        "planned": {
            a.invitation_id
            for a in models.Assignment.objects.filter(teacher=teacher, withdrawn_at__isnull=True, invitation__auto_planned=True)
            if not answers.too_late(a.invitation, today)
        },
    }
