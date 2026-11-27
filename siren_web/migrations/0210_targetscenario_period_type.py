from django.db import migrations, models


def replace_2030_target_with_fy2031(apps, schema_editor):
    """
    WA Government 75% RE target by FY2030-31 replaces the 82% calendar-2030
    interim target. The old CY2030 row is kept as an ordinary (projection) year
    so its demand/generation data survives; a new FY2031 target row is added.
    """
    TargetScenario = apps.get_model("siren_web", "TargetScenario")
    for old in TargetScenario.objects.filter(
        year=2030, period_type="calendar", target_re_percentage=82,
        target_type__in=["major", "interim"],
    ):
        if TargetScenario.objects.filter(
            scenario_type=old.scenario_type, year=2031, period_type="financial"
        ).exists():
            continue
        TargetScenario.objects.create(
            scenario_type=old.scenario_type,
            scenario=old.scenario,
            description="WA Government target: 75% renewable energy on the SWIS by FY2030-31",
            year=2031,
            period_type="financial",
            target_type="interim",
            target_re_percentage=75,
            is_active=old.is_active,
        )
        old.target_type = "ordinary"
        old.save(update_fields=["target_type"])


class Migration(migrations.Migration):

    dependencies = [
        ("siren_web", "0209_reportcomment_page_report_types"),
    ]

    operations = [
        migrations.AddField(
            model_name="targetscenario",
            name="period_type",
            field=models.CharField(
                choices=[("calendar", "Calendar Year"), ("financial", "Financial Year")],
                default="calendar",
                help_text="Whether the year is a calendar year or a financial year (FY2031 = Jul 2030 - Jun 2031)",
                max_length=10,
            ),
        ),
        migrations.AlterUniqueTogether(
            name="targetscenario",
            unique_together={("scenario_type", "year", "period_type")},
        ),
        migrations.RunPython(replace_2030_target_with_fy2031, migrations.RunPython.noop),
    ]
