"""What every page needs to know about whoever is looking at it."""

from . import access


def region_label(login):
    """What the masthead says under the name: the viewer's region, or all of them."""
    ids = login.region_ids()
    if ids is None:
        return "All regions"
    from .models import Region

    names = list(Region.objects.filter(pk__in=ids).order_by("name").values_list("name", flat=True))
    if not names:
        return ""
    return names[0] if len(names) == 1 else f"{len(names)} regions"


def telegram_on():
    try:
        from . import channels

        return channels.telegram_on()
    except Exception:  # noqa: BLE001 — a menu detail must never break a page
        return False


def me(request):
    """The signed-in person's role and reach, so menus show only what they can use."""
    login = access.login_for(getattr(request, "user", None))
    if login is None:
        return {"me": None, "telegram_on": telegram_on()}
    abilities = login.abilities
    return {
        "me": {
            "role": login.get_role_display(),
            "name": login.person.full_name if login.person_id else request.user.get_username(),
            "is_admin": login.is_admin,
            "is_teacher": login.is_teacher,
            "can_view": access.VIEW in abilities,
            "can_staff": access.STAFF in abilities,
            "can_nurture": access.NURTURE in abilities,
            "can_ptplan": access.PTPLAN in abilities,
            "today_count": today_count(request, login, abilities),
        },
        "region_name": region_label(login),
        "telegram_on": telegram_on(),
    }


def today_count(request, login, abilities):
    """The number on the Today link for a PT scheduling coordinator: rows to act on."""
    if access.PTPLAN not in abilities:
        return 0
    try:
        from .autoplan import today

        return today.badge(access.programs_for(request.user), login.region_ids())
    except Exception:  # noqa: BLE001 — a badge must never break a page
        return 0
