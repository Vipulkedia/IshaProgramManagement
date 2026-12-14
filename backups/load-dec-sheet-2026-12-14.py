"""Second run: the Dec 2026 sheet's clear answers (14 Dec 2026)."""
from django.db import transaction
from core import models as m

report = []
def say(x): report.append(x)

def person(name):
    return m.Person.objects.get(full_name=name)

def add_note(obj, text):
    if text not in (obj.notes or ""):
        obj.notes = ((obj.notes + "\n") if obj.notes else "") + text
        obj.save(update_fields=["notes"])

def merge(keep, drop):
    """Move everything pointing at ``drop`` to ``keep``, then delete ``drop``."""
    for rel in m.Person._meta.related_objects:
        model, field = rel.related_model, rel.field.name
        for row in model.objects.filter(**{field: drop}):
            setattr(row, field, keep)
            try:
                with transaction.atomic():
                    row.save(update_fields=[field])
            except Exception as exc:
                raise RuntimeError(f"merge stopped at {model.__name__} {row.pk}: {exc}")
    drop.delete()

with transaction.atomic():
    # Checks 2: Pallavi's own number
    p = person("Pallavi Raj"); p.whatsapp_number = "+919811701578"; p.save(update_fields=["whatsapp_number"])
    say("Pallavi Raj: phone now +919811701578 (9958837330 stays Ayush Jain's)")
    # Checks 3, 7: Ishita
    p = person("Ishita Goel"); p.email = "ishita.goel-ext@sadhguru.org"; p.save(update_fields=["email"])
    t = p.teacher; t.home_centre = m.Centre.objects.get(name="Gurugram"); t.save(update_fields=["home_centre"])
    say("Ishita Goel: email fixed (ishita.goel-ext@sadhguru.org); home centre Gurugram")
    # Checks 4: Ankit
    p = person("Ankit Sharma"); p.email = "ankit.sharma-ext@sadhguru.org"; p.save(update_fields=["email"])
    say("Ankit Sharma: email ends .org")
    # Checks 5, 10: Tanuj
    p = person("Tanuj"); add_note(p, f"Old email: {p.email}"); p.email = "tanuj.gulati@sadhguru.org"; p.save(update_fields=["email"])
    t = p.teacher; t.is_active = False; t.save(update_fields=["is_active"]); add_note(t, "Not active: moved to Dehradun (Dec 2026 sheet).")
    say("Tanuj: email tanuj.gulati@sadhguru.org; not active (moved to Dehradun)")
    # Checks 12: Naveen
    t = person("Naveen Kanojia").teacher; t.is_active = False; t.save(update_fields=["is_active"]); add_note(t, "Not active: abroad, Kazakhstan (Dec 2026 sheet).")
    say("Naveen Kanojia: not active")
    # Checks 14: Sandra
    p = person("Sandra"); p.whatsapp_number = "+31614699030"; p.save(update_fields=["whatsapp_number"]); add_note(p, "Other phone (not WhatsApp): +918433939268")
    say("Sandra: WhatsApp +31 614699030; other phone +91 8433939268 in notes")
    # Checks 16: Jyoti SPS
    t = person("Jyoti Jain").teacher
    m.TeacherTraining.objects.get_or_create(teacher=t, training=m.Training.objects.get(code="SPS"))
    say("Jyoti Jain: SPS added (no date given)")
    # Checks 1: Neha Luthra is Neha Kapoor
    # The teacher record is keyed on the person, so keep the teacher's person and
    # move the rep's role and sadhguru.org email onto it.
    keep, drop = person("Neha Luthra"), person("Neha Kapoor")
    gmail, main = keep.email, drop.email
    merge(keep, drop)
    keep.full_name, keep.email = "Neha Kapoor", main
    keep.save(update_fields=["full_name", "email"])
    add_note(keep, f"Other email: {gmail}")
    say("Neha Luthra merged into Neha Kapoor: one person, Gurugram rep and SPS Ishanga; gmail kept in notes")
    # Step owners: Vipul for Devi, Events, Nurturing, Outreach, Training
    vipul, region = person("Vipul Kedia"), m.Region.objects.get(name="Delhi/UP")
    made = 0
    for cat in ["Devi", "Events", "Nurturing", "Outreach", "Training"]:
        for stage in m.ProcessStage.objects.all():
            if cat == "Nurturing" and stage.name == "Weblisting":
                continue  # Samta Lochab already
            _, new = m.StageOwner.objects.get_or_create(
                program_category=m.ProgramCategory.objects.get(name=cat), process_stage=stage, region=region, person=vipul)
            made += new
    say(f"Step owners: Vipul Kedia added on {made} steps (Devi, Events, Nurturing, Outreach, Training)")
    # Centre reps' emails
    for name, email in [("Meera Gupta", "meerag8@gmail.com"), ("Muskan Joshi", "muskan.joshi1996@gmail.com"),
                        ("Snigdha Bajaj", "funky_snigdha@hotmail.com"), ("Swati Yadav", "snaryadav@gmail.com"),
                        ("Kavita Srivastava", "kavita.srivastava-ext@sadhguru.org")]:
        p = person(name); p.email = email; p.save(update_fields=["email"]); say(f"Rep {name}: email {email}")
    p = person("Tanushree Dwivedi"); add_note(p, "Other email: tdshree93@gmail.com")
    say("Rep Tanushree Dwivedi: keeps tanushree.dwivedi@ishafoundation.org; gmail in notes")
    # The 9 people from the schedules: keep
    for pk in [121, 125, 123, 133, 130, 119, 131, 122, 132]:
        add_note(m.Teacher.objects.get(person_id=pk), "Kept (Dec 2026 sheet). Phone, email and trainings still to come.")
    say("9 teachers from the schedules kept as they are (Ahmed, Akanksha, Akash Pandey, Brij Kishore, Maa Jayitri, Navin, Priya, Saurabh Thakur, Vidhya Vinodhini)")

print("\n".join(report))
