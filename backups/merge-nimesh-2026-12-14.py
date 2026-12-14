from django.db import transaction
from core import models as m

with transaction.atomic():
    keep = m.Person.objects.get(pk=83)
    assert keep.full_name == "Nimesh Rai"
    moved = {}
    for pk in (29, 30):
        drop = m.Person.objects.get(pk=pk)
        assert not m.Teacher.objects.filter(person=drop).exists()
        for rel in m.Person._meta.related_objects:
            model, field = rel.related_model, rel.field.name
            for row in model.objects.filter(**{field: drop}):
                setattr(row, field, keep)
                row.save(update_fields=[field])
                moved[model.__name__] = moved.get(model.__name__, 0) + 1
        drop.delete()
    keep.notes = ((keep.notes + "\n") if keep.notes else "") + "Was also in the app as 'Nimesh' (Kashi rep) and 'Nimeshrai008'; merged 14 Dec 2026."
    keep.save(update_fields=["notes"])
    print("moved:", moved)
    print("Nimesh Rai:", keep.email, keep.whatsapp_number, "| rep of", list(m.CentreCoordinator.objects.filter(person=keep).values_list("centre__name", "kind")))
