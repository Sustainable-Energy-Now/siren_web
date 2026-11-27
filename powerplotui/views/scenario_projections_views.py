"""
Views for the SWIS 2040 Scenario Projections page.
"""
from django.shortcuts import render
from django.db.models import Sum
from siren_web.models import TargetScenario, MonthlyREPerformance, EsooFigure, EsooVintage
import json

SCENARIO_LABELS = {
    'base_case': 'Base Case',
    'accelerated_pipeline': 'Accelerated Pipeline',
    'delayed_pipeline': 'Delayed Pipeline',
}
SCENARIO_COLORS = {
    'base_case': '#2196F3',
    'accelerated_pipeline': '#4CAF50',
    'delayed_pipeline': '#FF9800',
}
SCENARIO_DASH = {
    'base_case': 'solid',
    'accelerated_pipeline': 'dash',
    'delayed_pipeline': 'dot',
}

# ESOO demand-growth scenario that stands in for each pipeline scenario's
# consumption-growth assumption (see the scenario definitions on the page).
ESOO_SCENARIO_FOR = {
    'base_case': 'expected',
    'accelerated_pipeline': 'high',
    'delayed_pipeline': 'low',
}


def _esoo_demand_by_scenario():
    """
    Annual energy (GWh) from the latest ESOO vintage, as
    ({scenario_type: {year: {'operational': gwh, 'underlying': gwh}}}, vintage_year, last_year).
    Covers whatever horizon the vintage publishes (about 10 years); empty if no ESOO data.
    """
    vintage = EsooVintage.objects.order_by('-year').first()
    if not vintage:
        return {}, None, None

    figures = EsooFigure.objects.filter(
        vintage=vintage, domain='demand', metric='energy', poe_level__isnull=True,
        demand_basis__in=['operational', 'underlying'],
    ).exclude(validation_status='quarantined')

    by_esoo = {}
    for f in figures:
        by_esoo.setdefault(f.demand_growth_scenario, {}).setdefault(
            f.forecast_year, {})[f.demand_basis] = f.value

    result = {}
    last_year = None
    for st, esoo_scn in ESOO_SCENARIO_FOR.items():
        years = by_esoo.get(esoo_scn)
        if years:
            result[st] = years
            last_year = max(last_year or 0, max(years))
    return result, vintage.year, last_year


def scenario_projections(request):
    """Serve the SWIS 2040 Scenario Projections report."""
    # Calendar-year rows are the projection series; financial-year rows are
    # targets only (a FY and CY of the same number would collide on the axis).
    all_rows = TargetScenario.objects.filter(is_active=True).order_by('scenario_type', 'year')
    targets = all_rows.filter(period_type='calendar')
    fy_targets = list(all_rows.filter(
        period_type='financial', target_type__in=['major', 'interim']
    ).order_by('year'))

    # Demand for years the ESOO covers comes from the ESOO scenarios; beyond
    # its horizon the demand stored on the TargetScenario row is kept.
    esoo_demand, esoo_vintage_year, esoo_last_year = _esoo_demand_by_scenario()

    scenario_data = {}
    for t in targets:
        st = t.scenario_type
        if st not in scenario_data:
            scenario_data[st] = []

        operational_demand = t.operational_demand or 0
        underlying = t.underlying_demand or 1.0
        demand_source = 'target'
        esoo_year = esoo_demand.get(t.scenario_type, {}).get(t.year)
        if esoo_year:
            operational_demand = esoo_year.get('operational', operational_demand)
            underlying = esoo_year.get('underlying', underlying)
            demand_source = 'esoo'
        wind = t.wind_generation or 0
        solar = t.solar_generation or 0
        dpv = t.dpv_generation or 0
        biomass = t.biomass_generation or 0
        re_pct = t.target_re_percentage

        # Compute stacked area % proportionally so they sum to re_pct
        total_known = wind + solar + dpv + biomass
        if total_known > 0:
            wind_pct = re_pct * wind / total_known
            solar_pct = re_pct * solar / total_known
            dpv_pct = re_pct * dpv / total_known
            biomass_pct = re_pct * biomass / total_known
            storage_pct = max(0.0, re_pct - wind_pct - solar_pct - dpv_pct - biomass_pct)
        else:
            wind_pct = solar_pct = dpv_pct = biomass_pct = storage_pct = 0.0

        scenario_data[st].append({
            'year': t.year,
            're_pct': round(re_pct, 1),
            'wind_gwh': round(wind, 0),
            'solar_gwh': round(solar, 0),
            'dpv_gwh': round(dpv, 0),
            'biomass_gwh': round(biomass, 0),
            'gas_gwh': round(t.gas_generation or 0, 0),
            'storage_mwh': round(t.storage or 0, 0),
            'operational_demand': round(operational_demand, 0),
            'demand_source': demand_source,
            'underlying_demand': round(underlying, 0),
            'emissions_kt': round((t.target_emissions_tonnes or 0) / 1000, 1),
            'probability': round(t.probability_percentage or 0, 0),
            'target_type': t.target_type,
            'wind_pct': round(wind_pct, 2),
            'solar_pct': round(solar_pct, 2),
            'dpv_pct': round(dpv_pct, 2),
            'biomass_pct': round(biomass_pct, 2),
            'storage_pct': round(storage_pct, 2),
        })

    # Annual historical RE% from MonthlyREPerformance
    try:
        historical_qs = MonthlyREPerformance.objects.values('year').annotate(
            op_demand=Sum('operational_demand'),
            und_demand=Sum('underlying_demand'),
            wind=Sum('wind_generation'),
            solar=Sum('solar_generation'),
            dpv=Sum('dpv_generation'),
            biomass=Sum('biomass_generation'),
            hydro_dis=Sum('hydro_discharge'),
            storage_dis=Sum('storage_discharge'),
            emissions=Sum('total_emissions_tonnes'),
        ).order_by('year')

        historical_data = []
        for h in historical_qs:
            und = h['und_demand'] or 1.0
            re_sources = (
                (h['wind'] or 0) + (h['solar'] or 0) + (h['dpv'] or 0) +
                (h['biomass'] or 0) + (h['hydro_dis'] or 0) + (h['storage_dis'] or 0)
            )
            re_pct = min(100.0, re_sources / und * 100)
            historical_data.append({
                'year': h['year'],
                're_pct': round(re_pct, 1),
                'operational_demand': round(h['op_demand'] or 0, 0),
                'underlying_demand': round(und, 0),
                'emissions_kt': round((h['emissions'] or 0) / 1000, 1),
            })
    except Exception:
        historical_data = []

    has_data = bool(scenario_data)

    # Latest actual RE% for metric card
    current_re_pct = None
    current_year = None
    if historical_data:
        latest = historical_data[-1]
        current_re_pct = latest['re_pct']
        current_year = latest['year']

    # Base case 2030 and 2040 for metric cards
    base_2040 = None
    base_2030 = None
    if 'base_case' in scenario_data:
        for d in scenario_data['base_case']:
            if d['year'] == 2040:
                base_2040 = d
            if d['year'] == 2030:
                base_2030 = d

    annual_review_year = current_year or 2024

    # Target milestones for the chart. Financial-year targets are plotted at
    # the middle of their FY (FY2031 = Jul 2030 - Jun 2031 -> 2030.5 on a
    # calendar-year axis centred on mid-year).
    milestones = []
    for t in TargetScenario.objects.filter(
        is_active=True, target_type__in=['major', 'interim']
    ).order_by('year'):
        milestones.append({
            'x': t.year - 0.5 if t.is_financial_year else t.year,
            'y': t.target_re_percentage,
            'label': t.year_label,
        })
    fy_target = fy_targets[0] if fy_targets else None

    context = {
        'scenario_data_json': json.dumps(scenario_data),
        'historical_data_json': json.dumps(historical_data),
        'scenario_labels_json': json.dumps(SCENARIO_LABELS),
        'scenario_colors_json': json.dumps(SCENARIO_COLORS),
        'scenario_dash_json': json.dumps(SCENARIO_DASH),
        'has_data': has_data,
        'current_re_pct': current_re_pct,
        'current_year': current_year,
        'base_2040': base_2040,
        'base_2030': base_2030,
        'annual_review_year': annual_review_year,
        'milestones_json': json.dumps(milestones),
        'fy_target': fy_target,
        'esoo_vintage_year': esoo_vintage_year,
        'esoo_last_year': esoo_last_year,
    }
    return render(request, 'ret_dashboard/scenario_projections.html', context)
