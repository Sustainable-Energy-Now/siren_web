# powerplotui/tests/test_fy_targets.py
"""
Financial-year targets: FY helpers on MonthlyREPerformance, the FYTD status
block on the dashboard/quarterly report, the pathway chart, the targets admin
period_type field and the scenario projections page.
"""
from django.test import TestCase
from django.urls import reverse

from siren_web.models import MonthlyREPerformance, TargetScenario


def _month(year, month, re_share=0.5):
    # 100 GWh operational demand, no storage/DPV: underlying RE% == re_share * 100
    return MonthlyREPerformance.objects.create(
        year=year, month=month,
        total_generation=100, operational_demand=100, underlying_demand=100,
        wind_generation=100 * re_share, gas_generation=100 * (1 - re_share),
        total_emissions_tonnes=1000, emissions_intensity_kg_kwh=0.5,
    )


class FinancialYearTargetTests(TestCase):
    def setUp(self):
        TargetScenario.objects.create(
            scenario_type='base_case', year=2031, period_type='financial',
            target_type='interim', target_re_percentage=75,
        )
        TargetScenario.objects.create(
            scenario_type='base_case', year=2031, period_type='calendar',
            target_type='ordinary', target_re_percentage=80,
        )
        TargetScenario.objects.create(
            scenario_type='base_case', year=2040, target_type='major',
            target_re_percentage=100,
        )
        # Jul-Dec 2030 at 60%, Jan-Jun 2031 at 80%
        for m in range(7, 13):
            _month(2030, m, 0.6)
        for m in range(1, 7):
            _month(2031, m, 0.8)
        _month(2030, 6, 0.1)  # belongs to FY2030, must be excluded

    def test_financial_year_mapping(self):
        self.assertEqual(MonthlyREPerformance.financial_year_for(2030, 6), 2030)
        self.assertEqual(MonthlyREPerformance.financial_year_for(2030, 7), 2031)
        self.assertEqual(MonthlyREPerformance.financial_year_for(2031, 1), 2031)

    def test_fytd_status_mid_year(self):
        rec = MonthlyREPerformance.objects.get(year=2030, month=10)
        status = rec.get_fytd_status_vs_target()
        self.assertEqual(status['month_number'], 4)
        self.assertEqual(status['label'], 'FY2030-31')
        self.assertAlmostEqual(status['fytd_percentage'], 60.0)
        self.assertEqual(status['status'], 'behind')
        self.assertFalse(status['is_full_year'])

    def test_fytd_status_full_year(self):
        rec = MonthlyREPerformance.objects.get(year=2031, month=6)
        status = rec.get_fytd_status_vs_target()
        self.assertEqual(status['month_number'], 12)
        self.assertTrue(status['is_full_year'])
        self.assertAlmostEqual(status['fytd_percentage'], 70.0)
        self.assertEqual(status['status'], 'behind')

    def test_calendar_target_ignores_financial_row(self):
        target = MonthlyREPerformance.objects.get(year=2031, month=3).get_target_for_period()
        self.assertEqual(target.target_percentage, 80)

    def test_no_fy_target_returns_none(self):
        _month(2026, 3)
        self.assertIsNone(MonthlyREPerformance.objects.get(year=2026, month=3).get_fytd_status_vs_target())

    def test_year_label(self):
        fy = TargetScenario.objects.get(year=2031, period_type='financial')
        self.assertEqual(fy.year_label, 'FY2030-31')

    def test_dashboard_shows_fy_card_and_chart(self):
        r = self.client.get(reverse('ret_dashboard_period', args=[2030, 10]))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'FY2030-31 WA Gov Target (75%)')
        self.assertContains(r, 'FY2031 month 4 of 12')
        self.assertContains(r, 'FY2030-31 75%')   # pathway chart label
        self.assertContains(r, '2031-06')          # FY target at period end

    def test_quarterly_q2_is_full_fy_result(self):
        r = self.client.get(reverse('quarterly_report', args=[2031, 2]))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'FY2030-31 Full-Year Result')

    def test_targets_admin_period_type(self):
        r = self.client.post(reverse('scenario_create'), {
            'scenario_type': 'accelerated_pipeline', 'year': 2031,
            'period_type': 'financial', 'target_type': 'interim',
            'target_re_percentage': 75,
        })
        self.assertEqual(r.status_code, 302)
        self.assertTrue(TargetScenario.objects.filter(
            scenario_type='accelerated_pipeline', year=2031, period_type='financial').exists())
        self.assertEqual(self.client.get(reverse('ret_targets_list')).status_code, 200)

    def test_scenario_projections_renders(self):
        r = self.client.get(reverse('scenario_projections'))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'FY2030-31 WA Gov Target')


class ScenarioProjectionsEsooDemandTests(TestCase):
    def test_esoo_demand_overrides_within_horizon_only(self):
        from siren_web.models import EsooFigure, EsooVintage
        vintage = EsooVintage.objects.create(year=2025, tier='modern_comparable')
        for basis, value in (('operational', 21000.0), ('underlying', 25000.0)):
            EsooFigure.objects.create(
                vintage=vintage, domain='demand', metric='energy', forecast_year=2031,
                demand_growth_scenario='expected', poe_level=None,
                demand_basis=basis, value=value, unit='GWh',
            )
        for year in (2031, 2040):
            TargetScenario.objects.create(
                scenario_type='base_case', year=year, target_re_percentage=70,
                operational_demand=1.0, underlying_demand=2.0,
            )
        r = self.client.get(reverse('scenario_projections'))
        self.assertEqual(r.status_code, 200)
        rows = {d['year']: d for d in __import__('json').loads(r.context['scenario_data_json'])['base_case']}
        self.assertEqual(rows[2031]['operational_demand'], 21000)
        self.assertEqual(rows[2031]['underlying_demand'], 25000)
        self.assertEqual(rows[2031]['demand_source'], 'esoo')
        self.assertEqual(rows[2040]['demand_source'], 'target')
        self.assertEqual(r.context['esoo_last_year'], 2031)
