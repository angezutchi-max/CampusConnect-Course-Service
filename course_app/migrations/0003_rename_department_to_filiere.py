from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('course_app', '0002_lecturer'),
    ]

    operations = [
        migrations.RenameField(
            model_name='lecturer',
            old_name='department',
            new_name='filiere',
        ),
        migrations.AlterField(
            model_name='lecturer',
            name='filiere',
            field=models.CharField(
                default='Génie Logiciel',
                help_text='Filière de rattachement',
                max_length=100,
            ),
        ),
        migrations.AlterField(
            model_name='course',
            name='course_signature',
            field=models.CharField(
                db_index=True,
                help_text='Signature générée depuis la faculté, le niveau et le code du cours',
                max_length=50,
                unique=True,
            ),
        ),
    ]
