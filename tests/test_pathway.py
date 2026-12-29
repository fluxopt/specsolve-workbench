"""The pathway project, solved: its patch, and its views over every scenario."""

from pathlib import Path

import polars as pl
import pytest

from workbench import Project, query


def test_a_patch_changes_the_spec_of_the_scenario_that_names_it(solved: tuple[Project, Path]):
    project, runs = solved
    gas = query(project, "select scenario, max(value) as built from build join scenarios using (run) "
                         "where generator = 'gas' group by scenario", runs=runs)  # fmt: skip
    built = dict(gas.iter_rows())
    assert built['no_new_gas'] == pytest.approx(0, abs=1e-6), 'the patch forbids new gas'
    assert built['base'] > 1, 'and the scenario without the patch builds some'


def test_the_views_answer_for_every_scenario(solved: tuple[Project, Path]):
    project, runs = solved
    headline = query(project, 'headline', runs=runs)
    assert sorted(headline['scenario']) == sorted(project.scenarios), 'one row per scenario'
    priced = headline.filter(pl.col('last_carbon_price') > 1e-6)['scenario'].to_list()
    assert priced == ['carbon_cap'], 'carbon has a price only where the cap binds'


def test_a_plant_costs_its_annuity_in_every_year_it_stands(solved: tuple[Project, Path]):
    """The view summed the objectives, which count a plant in the year it is built alone, so forbidding gas looked cheaper."""
    project, runs = solved
    rows = 'select scenario, year, sum(value) as {0} from scenarios join {0} using (run) group by all'
    built, ran = (query(project, rows.format(name), runs=runs) for name in ('capex', 'opex'))
    years = built['year'].unique()
    standing = built.with_columns(
        years=pl.col('year').map_elements(lambda y: (years >= y).sum(), return_dtype=pl.Int64)
    )
    paid = standing.group_by('scenario').agg((pl.col('capex') * pl.col('years')).sum())
    whole = dict(paid.join(ran.group_by('scenario').agg(pl.col('opex').sum()), on='scenario')
                 .select('scenario', pl.col('capex') + pl.col('opex')).iter_rows())  # fmt: skip
    cost = dict(query(project, 'headline', runs=runs).select('scenario', 'cost').iter_rows())
    assert cost == pytest.approx(whole)
    assert cost['no_new_gas'] > cost['base'], 'wind that replaces gas is paid for in every later year too'
