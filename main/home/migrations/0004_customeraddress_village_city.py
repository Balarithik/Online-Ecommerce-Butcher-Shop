from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("home", "0003_customerfeedback")]

    operations = [
        migrations.AddField(
            model_name="customeraddress",
            name="village_city",
            field=models.CharField(default="Uchipuli", max_length=120),
        ),
    ]
