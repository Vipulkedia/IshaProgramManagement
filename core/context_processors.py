"""What every page needs to know about whoever is looking at it."""

from . import access


def me(request):
    """The signed-in person's role and reach, so menus show only what they can use."""
    login = access.login_for(getattr(request, "user", None))
    if login is None:
        return {"me": None}
    abilities = login.abilities
    return {
        "me": {
            "role": login.get_role_display(),
            "name": login.person.full_name if login.person_id else request.user.get_username(),
            "is_admin": login.is_admin,
            "is_teacher": login.is_teacher,
            "can_view": access.VIEW in abilities,
            "can_staff": access.STAFF in abilities,
        }
    }
