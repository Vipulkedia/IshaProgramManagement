"""Regions, centres, and the halls programs actually run in."""

from django.db import models


class Region(models.Model):
    """A grouping of Centres. The Foundation's 23, in India and overseas.

    Every role but Admin is held to one or more regions, and each region can set its own
    reminder days and timings (see ``RegionSetting``). Messages for a region's programs
    go out in its own time zone and are signed in its name.
    """

    class Kind(models.TextChoices):
        INDIA = "india", "India"
        OVERSEAS = "overseas", "Overseas"
        OTHERS = "others", "Others"

    name = models.CharField(max_length=100, unique=True)
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.INDIA)
    timezone = models.CharField(
        max_length=64,
        default="Asia/Kolkata",
        help_text=(
            "Reminders for this region's programs go out at 8 am here. A best guess for "
            "the large overseas regions — change it to where most of its centres are."
        ),
    )
    is_active = models.BooleanField(
        default=True, help_text="Untick to hide a region from every list without deleting it."
    )

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def team_name(self):
        """How messages for this region are signed."""
        return team_name(self)


def team_name(region=None):
    """The sign-off line: 'Isha Delhi/UP program scheduling', or without a region."""
    return f"Isha {region.name} program scheduling" if region else "Isha program scheduling"


class Centre(models.Model):
    """A geographic and organizational base. Programs run at its Venues, not at the Centre."""

    region = models.ForeignKey(
        Region,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="centres",
        help_text=(
            "Empty only for Online, which has no geography and is used by every "
            "region. The program itself then says which region is running it."
        ),
    )
    name = models.CharField(max_length=100)
    city = models.CharField(max_length=100, blank=True)
    timezone = models.CharField(max_length=64, default="Asia/Kolkata")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["region", "name"], name="unique_centre_per_region")
        ]

    def __str__(self):
        return self.name


class Facility(models.Model):
    """A physical spec a Venue can offer: hall, kitchen area, meditation room, ..."""

    name = models.CharField(max_length=100, unique=True)
    description = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "facilities"

    def __str__(self):
        return self.name


class Venue(models.Model):
    """A single bookable hall, not a campus.

    Sadhguru Sannidhi alone has several (Aroopa Hall, Sadhana Hall, Shrine, ...), and
    capacity attaches to the hall, so each is its own Venue.
    """

    class Ownership(models.TextChoices):
        PROPERTY = "property", "Our property"
        HIRED = "hired", "Hired"
        NA = "na", "Not applicable"

    centre = models.ForeignKey(Centre, on_delete=models.PROTECT, related_name="venues")
    name = models.CharField(max_length=150)
    address = models.TextField(blank=True)
    maps_url = models.URLField(
        blank=True,
        max_length=500,
        help_text=(
            "Link that opens this hall in a maps app. Find the venue in Google Maps, "
            "press Share, and paste the link here. Written addresses in this region are "
            "routinely wrong or ambiguous; a teacher arriving from another city needs "
            "something they can tap, not something they have to interpret."
        ),
    )
    ownership = models.CharField(
        max_length=20, choices=Ownership.choices, default=Ownership.HIRED
    )
    is_paid = models.BooleanField(
        default=False, help_text="Independent of ownership — a hired venue can still be free."
    )
    hall_capacity = models.PositiveIntegerField(null=True, blank=True)
    facilities = models.ManyToManyField(Facility, blank=True, related_name="venues")
    iprs_id = models.CharField(
        max_length=30, blank=True, help_text="Foundation hall reference, if known."
    )
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["centre__name", "name"]
        constraints = [
            models.UniqueConstraint(fields=["centre", "name"], name="unique_venue_per_centre")
        ]

    def __str__(self):
        return self.name

    def suits(self, program_type, expected_participants=None):
        """Computed suitability — never stored.

        A venue suits a program type when it offers every required facility and its
        hall capacity covers the expected headcount.
        """
        required = set(program_type.required_facilities.values_list("pk", flat=True))
        if required - set(self.facilities.values_list("pk", flat=True)):
            return False
        if expected_participants and self.hall_capacity:
            return self.hall_capacity >= expected_participants
        return True
