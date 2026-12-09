from django.db import migrations


def deactivate_lecturers(apps, schema_editor):
    Lecturer = apps.get_model('course_app', 'Lecturer')
    Lecturer.objects.using(schema_editor.connection.alias).update(is_active=False)


class Migration(migrations.Migration):

    dependencies = [
        ('course_app', '0013_add_all_specialties_option'),
    ]

    operations = [
        migrations.RunPython(
            deactivate_lecturers,
            migrations.RunPython.noop,
        ),
    ]
