from django.db import migrations


def backfill_answer_text_from_old_choices(apps, schema_editor):
    Question = apps.get_model("quiz", "Question")
    for question in Question.objects.all().iterator():
        if question.answer_text:
            continue

        answer = ""
        choices = getattr(question, "choices_json", None)
        correct_index = getattr(question, "correct_index", None)
        if isinstance(choices, list) and isinstance(correct_index, int):
            if 0 <= correct_index < len(choices):
                selected = choices[correct_index]
                if isinstance(selected, str):
                    answer = selected

        if answer:
            question.answer_text = answer
            question.save(update_fields=["answer_text"])


class Migration(migrations.Migration):
    dependencies = [
        ("quiz", "0002_spoken_qa_flow"),
    ]

    operations = [
        migrations.RunPython(backfill_answer_text_from_old_choices, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="question",
            name="choices_json",
        ),
        migrations.RemoveField(
            model_name="question",
            name="correct_index",
        ),
        migrations.RemoveField(
            model_name="gameturnstate",
            name="selected_index",
        ),
    ]
