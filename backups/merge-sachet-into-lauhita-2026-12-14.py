from django.db import transaction
from core import models as m

with transaction.atomic():
    keep_p, drop_p = m.Person.objects.get(pk=187), m.Person.objects.get(pk=127)
    keep_t, drop_t = keep_p.teacher, drop_p.teacher
    assert keep_p.full_name == "Lauhita" and drop_p.full_name.strip() == "Sachet"
    moved = {}
    for rel in m.Teacher._meta.related_objects:
        if rel.many_to_many:
            continue
        model, field = rel.related_model, rel.field.name
        for row in model.objects.filter(**{field: drop_t}):
            setattr(row, field, keep_t)
            row.save(update_fields=[field])
            moved[model.__name__] = moved.get(model.__name__, 0) + 1
    for f in m.Teacher._meta.many_to_many:
        for obj in getattr(drop_t, f.name).all():
            getattr(keep_t, f.name).add(obj)
    for rel in m.Person._meta.related_objects:
        if rel.related_model is m.Teacher:
            continue
        model, field = rel.related_model, rel.field.name
        for row in model.objects.filter(**{field: drop_p}):
            setattr(row, field, keep_p)
            row.save(update_fields=[field])
            moved[model.__name__] = moved.get(model.__name__, 0) + 1
    note = "Was also in the app as 'Sachet' (from the program schedules); merged 14 Dec 2026 (Dec 2026 sheet)."
    keep_t.notes = ((keep_t.notes + "\n") if keep_t.notes else "") + note
    keep_t.save(update_fields=["notes"])
    left = {rel.related_model.__name__: rel.related_model.objects.filter(**{rel.field.name: drop_t}).count()
            for rel in m.Teacher._meta.related_objects if not rel.many_to_many}
    assert not any(left.values()), left
    drop_p.delete()
    print("moved:", moved)
    print("Lauhita now:", m.Assignment.objects.filter(teacher=keep_t, withdrawn_at__isnull=True).count(), "places;",
          "Sachet left:", m.Person.objects.filter(pk=127).exists())
