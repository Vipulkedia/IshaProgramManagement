"""Small helpers shared by the test modules."""

from .models import Login, Region


def regional_login(region=None, **fields):
    """A login held to one region — Delhi/UP unless another is given.

    Every role but Admin is regional, and a staffing, nurturing or custom login with no
    region ticked sees nothing. Tests written before regions existed meant "a Delhi/UP
    coordinator", so that is the default.
    """
    login = Login.objects.create(**fields)
    if login.role in Login.TICKED_REGIONS:
        login.regions.add(region or Region.objects.get(name="Delhi/UP"))
    return login
