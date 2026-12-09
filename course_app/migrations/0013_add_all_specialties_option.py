from django.db import migrations


ALL_SPECIALTIES = 'Toutes les spécialités'


def add_all_specialties_option(apps, schema_editor):
    SpecialtyCatalogEntry = apps.get_model(
        'course_app',
        'CourseSpecialtyCatalogEntry',
    )
    SpecialtyCatalogEntry.objects.using(schema_editor.connection.alias).get_or_create(
        faculty_code='FS',
        filiere='INFORMATIQUE',
        name=ALL_SPECIALTIES,
    )


def remove_all_specialties_option_if_unused(apps, schema_editor):
    SpecialtyCatalogEntry = apps.get_model(
        'course_app',
        'CourseSpecialtyCatalogEntry',
    )
    Course = apps.get_model('course_app', 'Course')
    database = schema_editor.connection.alias
    in_use = Course.objects.using(database).filter(
        faculty_code='FS',
        filiere='INFORMATIQUE',
        specialty=ALL_SPECIALTIES,
    ).exists()
    if not in_use:
        SpecialtyCatalogEntry.objects.using(database).filter(
            faculty_code='FS',
            filiere='INFORMATIQUE',
            name=ALL_SPECIALTIES,
        ).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('course_app', '0012_alter_lecturer_filiere'),
    ]

    operations = [
        migrations.RunPython(
            add_all_specialties_option,
            remove_all_specialties_option_if_unused,
        ),
    ]
