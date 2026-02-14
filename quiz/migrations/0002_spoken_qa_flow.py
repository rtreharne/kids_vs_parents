from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("quiz", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="question",
            name="answer_text",
            field=models.TextField(default=""),
        ),
        migrations.AddField(
            model_name="gameturnstate",
            name="answer_revealed",
            field=models.BooleanField(default=False),
        ),
    ]
