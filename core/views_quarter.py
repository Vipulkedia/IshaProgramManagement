"""The quarter plan's pages: the coordinator's Quarter view, and the teacher's answer page.

See :mod:`core.quarterplan` for how the plan works.
"""

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from . import access, inviting, models, quarterplan
from .access import STAFF


def region_for(request):
    """The region the coordinator is planning: the one asked for, or their first."""
    regions = list(access.regions_for(request.user))
    wanted = (request.POST.get("region") or request.GET.get("region") or "").strip()
    chosen = next((r for r in regions if str(r.pk) == wanted), None)
    return chosen or (regions[0] if regions else None), regions


def where(first, region):
    query = f"?q={first:%Y-%m}"
    return reverse("plan_quarter") + query + (f"&region={region.pk}" if region else "")


@access.requires(STAFF)
def plan_quarter(request):
    """Plan → Quarter: a quarter of full-time teachers' programs, drafted at once."""
    from .views import seat_states

    today = timezone.localdate()
    region, regions = region_for(request)
    first = quarterplan.parse(request.POST.get("q") or request.GET.get("q")) or quarterplan.quarters_ahead(today)[1]
    if region is None:
        return render(request, "plan_quarter.html", {"nav": "plan", "view_mode": "quarter", "no_region": True})

    if request.method == "POST":
        action = request.POST.get("action")
        by = access.person_for(request.user)
        if action == "ask":
            n = quarterplan.ask_for_dates(region.pk, first, by=by)
            messages.success(request, f"Asked {n} full-time teacher{'s' if n != 1 else ''} to mark their days away for {quarterplan.label(first)}.")
        elif action == "suggest":
            made, short = quarterplan.suggest(region.pk, first, by=by, user=request.user, today=today)
            messages.success(request, f"Drafted {len(made)} seat{'s' if len(made) != 1 else ''}. Nobody has been told yet.")
            for program, why in short:
                messages.warning(request, f"{program.type_label}, {program.centre.name if program.centre_id else 'Online'}, {program.start_date:%d %b}: {why}.")
        elif action == "move":
            slot = models.TeacherSlot.objects.filter(pk=request.POST.get("slot") or 0).select_related("program").first()
            teacher = quarterplan.full_timers(region.pk).filter(pk=request.POST.get("teacher") or 0).first()
            if slot is None or teacher is None or slot.program.region_id != region.pk or slot not in quarterplan.seats(slot.program):
                messages.error(request, "That seat or teacher is not in this quarter plan.")
            elif not quarterplan.movable(slot, today):
                messages.error(request, "That seat has already been sent or filled. Open it to change who is in it.")
            else:
                try:
                    quarterplan.move(slot, teacher, by=by)
                    messages.success(request, f"{teacher.person.full_name} drafted for {slot.program.type_label}, {slot.program.start_date:%d %b}. Nobody has been told yet.")
                except ValueError as error:
                    messages.error(request, str(error))
        elif action == "send":
            skipped = []
            bundles = quarterplan.send(region.pk, first, by=by, user=request.user, skipped=skipped)
            seats = sum(b.invitations.count() for b in bundles)
            if bundles:
                messages.success(
                    request,
                    f"Sent {seats} request{'s' if seats != 1 else ''} to {len(bundles)} teacher{'s' if len(bundles) != 1 else ''}, one message each.",
                )
            elif not skipped:
                messages.info(request, "Nothing waiting to send — it may already have gone.")
            for invitation, why in skipped:
                messages.warning(
                    request,
                    f"Not sent, still a draft: {invitation.teacher.person.full_name}, {invitation.teacher_slot.program.type_label} "
                    f"on {invitation.teacher_slot.starts:%a %d %b} — {why}. Choose someone else or take the draft off.",
                )
        return redirect(where(first, region))

    data = quarterplan.page(region.pk, first, request.user, today)
    rows = []
    for program in data["programs"]:
        slots = program.teacher_slots.filter(
            support_job__isnull=True, is_required=True, role=models.TeacherSlot.Role.CONDUCTING
        )
        seats = seat_states(program, inviting.is_sent(program), slots)
        for seat in seats:
            open_invitation = seat["slot"].invitations.filter(status__in=quarterplan.LIVE).first()
            seat["why"] = open_invitation.why if open_invitation else ""
            free = data["free"].get(seat["slot"].pk)
            seat["free"] = ",".join(str(pk) for pk in free) if free is not None else None
        rows.append({"program": program, "seats": seats})
    return render(
        request,
        "plan_quarter.html",
        {
            "nav": "plan",
            "view_mode": "quarter",
            "region": region,
            "regions": regions,
            "first": first,
            "label": quarterplan.label(first),
            "quarters": [(q, quarterplan.label(q)) for q in quarterplan.quarters_ahead(today)],
            "rows": rows,
            "teachers": data["teachers"],
            "months": data["months"],
            "drafts": data["drafts"],
            "unreachable": data["unreachable"],
            "asked_for_dates": data["asked_for_dates"],
            "types": ", ".join(t.name for t in quarterplan.plan_types(region.pk)),
            "rest_days": quarterplan.rest_days(region.pk),
        },
    )


def quarter_answer(request, token):
    """The teacher's page for their quarter: yes to all, or one by one. No login: the
    token in the link is theirs, as with any invitation."""
    bundle = get_object_or_404(models.QuarterBundle.objects.select_related("teacher__person"), token=token)
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "all":
                n = quarterplan.answer_all(bundle)
                messages.success(request, f"Thank you. You are confirmed for {n} program{'s' if n != 1 else ''}.")
            elif action in {"yes", "no"}:
                _, reply = quarterplan.answer_one(
                    bundle, int(request.POST.get("invitation") or 0), action == "yes", request.POST.get("reason", "")
                )
                messages.success(request, reply)
        except ValueError as exc:
            messages.error(request, str(exc))
        return redirect("quarter_answer", token=token)
    invitations = bundle.invitations.select_related(
        "teacher_slot__program__program_type", "teacher_slot__program__centre", "teacher_slot__program__language",
        "teacher_slot__support_job",
    ).order_by("teacher_slot__program__start_date")
    return render(
        request,
        "quarter_answer.html",
        {
            "bundle": bundle,
            "label": quarterplan.label(bundle.first),
            "invitations": invitations,
            "waiting": [i for i in invitations if i.status == models.Invitation.Status.PENDING],
        },
    )
