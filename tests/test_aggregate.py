"""Aggregated numbers are what a plain loop over the archive's rows makes of them, however a tile asks for it."""

import random
from collections import defaultdict
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

import polars as pl
import pytest
from conftest import DISPATCH, PATHWAY, only, write

from workbench import Project, dashboards, entries, solve
from workbench.project import Tile
from workbench.runs import find
from workbench.warehouse import Warehouse

#: Two seasons that stand for unlike numbers of days, sixty hours of time, and units of which two run now and then.
SEASONS = {
    'dashboards/overview.yaml': 'compare: scenario',
    'data/scenario.csv': 'scenario,demand\nbase,1.0\npeak,1.4\n',
    'spec.yaml': """
        dimensions:
          scenario: {dtype: str}
          season: {dtype: str}
          time: {dtype: datetime, ordered: true}
          unit: {dtype: str}
        parameters:
          days: {dims: [season]}
          cost: {dims: [unit]}
          avail: {dims: [time, unit], missing: 0.75}
          open: {dims: [time, unit], dtype: bool}
          load: {dims: [scenario, season, time]}
        variables:
          p: {dims: [scenario, season, time, unit], where: open, bounds: {lower: 0}}
          store: {dims: [scenario, season, time], bounds: {lower: 0, upper: 20}}
          fed: {dims: [scenario, season, time], bounds: {lower: -10, upper: 10}}
        expressions:
          spend: {expression: "cost * p"}
          yearly: {expression: "days * fed"}
          share: {expression: "fed / load"}
        constraints:
          limit: {dims: [scenario, season, time, unit], expression: p <= 200 * avail}
          balance: {dims: [scenario, season, time], expression: "sum(p, over=unit) - fed == load"}
          carried: {dims: [scenario, season, time], expression: "store == shift(store, along=time, offset=1, edge='wrap') + fed"}
        objective: {sense: minimize, expression: sum(days * spend)}
        """,
    'sources/scenario.sql': 'select scenario from raw.scenario order by scenario',
    'sources/season.sql': "select unnest(['winter', 'summer']) as season order by season desc",
    'sources/time.sql': """
        select unnest(range(timestamp '2030-01-01 05:00', timestamp '2030-01-03 17:00', interval 1 hour)) as time
        order by time
        """,
    'sources/unit.sql': "select unnest(['coal', 'gas', 'peat', 'sun']) as unit order by unit",
    'sources/days.sql': "select * from (values ('winter', 200.0), ('summer', 165.0)) as t(season, value)",
    'sources/cost.sql': "select * from (values ('coal', 20.0), ('gas', 45.5), ('peat', 30.0), ('sun', 1.0)) t(unit, value)",
    'sources/avail.sql': """
        select time, 'sun' as unit, greatest(0, sin((hour(time) - 6) * pi() / 12)) as value
        from (select unnest(range(timestamp '2030-01-01 05:00', timestamp '2030-01-03 17:00', interval 1 hour)) as time)
        """,
    'sources/open.sql': """
        select time, unit, unit in ('gas', 'sun') or hour(time) % 5 > 1 as value
        from (select unnest(range(timestamp '2030-01-01 05:00', timestamp '2030-01-03 17:00', interval 1 hour)) as time)
        cross join (select unnest(['coal', 'gas', 'peat', 'sun']) as unit)
        """,
    'sources/load.sql': """
        select scenario, season, time, demand * (50 + 20 * cos(hour(time) / 4) + if(season = 'winter', 15, 0)) as value
        from (select unnest(range(timestamp '2030-01-01 05:00', timestamp '2030-01-03 17:00', interval 1 hour)) as time)
        cross join (select unnest(['winter', 'summer']) as season)
        cross join raw.scenario
        """,
    'places/season.sql': "select 'winter' as season, 11 as lon, 47.5 as lat",
}  # fmt: skip
DAYS = {'winter': 200.0, 'summer': 165.0}
UNITS = ['coal', 'gas', 'peat', 'sun']
TIMES = [datetime(2030, 1, 1, 5) + timedelta(hours=at) for at in range(60)]
CASES = ['base', 'peak']
LABELS = {'scenario': CASES, 'season': list(DAYS), 'time': TIMES, 'unit': UNITS}

type Rows = dict[tuple, float]


@pytest.fixture(scope='module', params=['apart', 'together'])
def seasons(request, tmp_path_factory: pytest.TempPathFactory) -> tuple[Project, Path]:
    """Both scenarios, solved one after the other and as one."""
    root = tmp_path_factory.mktemp('seasons')
    project, runs = write(root / 'project', SEASONS), root / 'runs'
    for some in [CASES] if request.param == 'together' else [[one] for one in CASES]:
        assert solve(project, only(*some), runs=runs)[0].status == 'optimal'
    return project, runs


def terms_of(runs: Path, name: str) -> tuple[list[str], Rows]:
    """The terms of ``balance`` and of ``carried``, by hand."""
    entries = ['primal.p', 'primal.fed', 'source.load', 'primal.store']
    p, fed, load, store = (archived(runs, table)[1] for table in entries)
    found: Rows = {}
    for key in load:
        case, season, time = key
        if name == 'balance':
            found |= {(*key, unit): p.get((*key, unit), 0.0) for unit in UNITS}
            found |= {(*key, 'fed'): -fed[key], (*key, 'load'): -load[key]}
        else:
            before = (case, season, TIMES[TIMES.index(time) - 1])
            found |= {(*key, 'store'): store[key], (*key, 'store 1 before'): -store[before], (*key, 'fed'): -fed[key]}
    return ['scenario', 'season', 'time', 'term'], found


#: Expressions, each with the entry it is over and what it makes of a number at a label of season.
WRITTEN = {
    'days * p': ('primal.p', lambda value, season: value * DAYS[season]),
    'dual(balance) / days': ('dual.balance', lambda value, season: value / DAYS[season]),
    'sum(days * p, over=season)': ('primal.p', lambda value, season: value * DAYS[season]),
}


def archived(runs: Path, table: str) -> tuple[list[str], Rows]:
    """What the archives have of an entry in both scenarios, with what the model makes of it, by nobody's code but this test's."""
    if table in WRITTEN:
        entry, made = WRITTEN[table]
        dims, rows = archived(runs, entry)
        rows = {key: made(value, key[dims.index('season')]) for key, value in rows.items()}
        if 'over=season' not in table:
            return dims, rows
        summed: Rows = {(case, at, unit): 0.0 for case in CASES for at in TIMES for unit in UNITS}
        for (case, _, *rest), value in rows.items():
            summed[case, *rest] += value
        return [dim for dim in dims if dim != 'season'], summed
    schema, name = table.split('.')
    if schema == 'terms':
        return terms_of(runs, name)
    folder = 'sources' if schema == 'source' else f'answer/{schema}'
    found: Rows = {}
    for file in runs.glob(f'*/{folder}/{name}.parquet'):
        frame = pl.read_parquet(file)
        dims = [dim for dim in frame.columns if dim not in ('scenario', 'value')]
        for row in frame.to_dicts():
            for case in [row['scenario']] if 'scenario' in row else CASES:
                found[case, *(row[dim] for dim in dims)] = row['value']
    if table == 'source.avail':
        found = {
            (case, at, unit): found.get((case, at, unit), 0.75) for case in CASES for at in TIMES for unit in UNITS
        }
    return ['scenario', *dims], found


STEPS: dict[str, Callable[[datetime], datetime]] = {
    'hour': lambda at: at,
    'day': lambda at: at.replace(hour=0),
    'week': lambda at: at.replace(hour=0) - timedelta(days=at.weekday()),
    'month': lambda at: at.replace(day=1, hour=0),
}


#: What a time has in common with others.
PARTS: dict[str, Callable[[datetime], int | str]] = {
    'time.hour': lambda at: at.hour,
    'time.weekday': lambda at: ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'][at.weekday()],
    'time.month': lambda at: at.strftime('%b'),
}


def put(dims: list[str], rows: Rows, tile: dict) -> Rows:
    """The numbers of *tile* by the plainest loop there is: one pass over the rows for each way to put them together."""
    parts = [one for one in tile['drawn'] if one in PARTS]
    if parts:
        at = dims.index('time')
        rows = {(*key, *(PARTS[one](key[at]) for one in parts)): value for key, value in rows.items()}
        dims = [*dims, *parts]
    keep = {dim: set(some if isinstance(some, list) else [some]) for dim, some in tile['at'].items()}
    ends = {dim: tuple(map(datetime.fromisoformat, some)) for dim, some in tile['range'].items()}
    if ends and len(tile['range']['time'][1]) == 10:
        ends['time'] = (ends['time'][0], ends['time'][1] + timedelta(hours=23))
    rows = {
        key: value
        for key, value in rows.items()
        if all(one in keep.get(dim, {one}) for dim, one in zip(dims, key, strict=True))
        and all(ends[dim][0] <= one <= ends[dim][1] for dim, one in zip(dims, key, strict=True) if dim in ends)
    }
    how = dict.fromkeys(tile['every'], 'mean') | dict.fromkeys(['time'] if parts else [], 'mean') | tile['over']
    for one in ('sum', 'mean', 'max', 'min'):
        now = [dim for dim in dims if how.get(dim) == one]
        if not now:
            continue
        groups = defaultdict(list)
        for key, value in rows.items():
            named = dict(zip(dims, key, strict=True))
            to = [
                STEPS[tile['every'][dim]](named[dim]) if dim in now else named[dim]
                for dim in dims
                if dim not in now or dim in tile['every']
            ]
            groups[tuple(to)].append(value)
        dims = [dim for dim in dims if dim not in now or dim in tile['every']]
        rows = {
            key: {
                'sum': sum,
                'mean': lambda some: sum(some) / len(some),
                'max': max,
                'min': min,
            }[one](some)
            for key, some in groups.items()
        }
    shown = [at for at, dim in enumerate(dims) if dim in tile['drawn']]
    return {tuple(key[at] for at in shown): value for key, value in rows.items()}


def changed(dims: list[str], rows: Rows, tile: dict, rate: bool) -> Rows:
    """The numbers of *tile* less those of the scenario it is compared with, one that is nowhere being a zero but for a price."""
    apart = tile | {'drawn': ['scenario', *tile['drawn']], 'at': tile['at'] | {'scenario': CASES}}
    numbers = put(dims, rows, apart)
    (other,) = {*CASES} - {tile['against']}
    labels = {key[1:] for key in numbers}
    both = {key: (numbers.get((other, *key)), numbers.get((tile['against'], *key))) for key in labels}
    drawn = {key: pair for key, pair in both.items() if not rate or None not in pair}
    name = [other] if 'scenario' in tile['drawn'] else []
    return {(*name, *key): (after or 0) - (before or 0) for key, (after, before) in drawn.items()}


def asked(dims: list[str], pick: random.Random) -> dict:
    """A tile that puts each dimension somewhere, at random."""
    tile = {'drawn': [], 'at': {}, 'range': {}, 'every': {}, 'over': {}}
    for dim in pick.sample(dims, len(dims)):
        role = pick.choice(['drawn', 'drawn', 'at', 'over', 'over'] if dim != 'term' else ['drawn', 'at'])
        if role == 'drawn' and len(tile['drawn']) < 3:
            tile['drawn'].append(dim)
            if dim == 'time' and pick.random() < 0.7:
                tile['every'][dim] = pick.choice(list(STEPS))
                if pick.random() < 0.7:
                    tile['over'][dim] = pick.choice(['sum', 'mean', 'max', 'min'])
        elif role == 'at' or dim == 'term':
            tile['at'][dim] = pick.choice(LABELS[dim])
        else:
            tile['over'][dim] = pick.choice(['mean', 'max', 'min'] + ['sum'] * 3 * (dim != 'scenario'))
        if dim not in tile['at'] and pick.random() < 0.4:
            if dim == 'time':
                first, last = sorted(pick.sample(TIMES, 2))
                tile['range'][dim] = [
                    first.isoformat(),
                    last.date().isoformat() if pick.random() < 0.5 else last.isoformat(),
                ]
            else:
                tile['at'][dim] = pick.sample(LABELS[dim], 2)
    if 'time' in dims and pick.random() < 0.4:
        parts = pick.sample(list(PARTS), pick.choice([1, 1, 2]))[: 3 - len(tile['drawn'])]
        if parts and 'time' in tile['drawn']:
            tile['every'].setdefault('time', pick.choice(list(STEPS)))
        if parts and pick.random() < 0.5 and tile['over'].get('time') == 'mean':
            del tile['over']['time']
        tile['drawn'] += parts
    if 'scenario' not in tile['over'] and pick.random() < 0.4:
        held = tile['at'].get('scenario')
        tile['against'] = pick.choice([one for one in CASES if one != held])
    return tile


@pytest.mark.parametrize(
    'table',
    [
        'primal.p', 'source.avail', 'source.load', 'dual.balance', 'expression.spend', 'expression.yearly',
        'terms.balance', 'terms.carried', *WRITTEN,
    ],
)  # fmt: skip
def test_a_tile_is_what_a_plain_loop_makes_of_the_rows(seasons, monkeypatch, table: str):
    """Forty tiles of each entry, and of each expression over one."""
    project, runs = seasons
    warehouse, pick = Warehouse(project, runs), random.Random(table)
    dims, rows = archived(runs, table)
    monkeypatch.setitem(LABELS, 'term', sorted({key[-1] for key in rows}))
    wrong, seen, parted, moved = [], 0, 0, 0
    for _ in range(40):
        one = asked(dims, pick)
        channels = dict(zip(('x', 'color', 'facet'), one['drawn'], strict=False))
        at = {
            dim: [str(label) for label in some] if isinstance(some, list) else str(some)
            for dim, some in one['at'].items()
        }
        said = {key: one[key] for key in ('range', 'every', 'over', 'against') if key in one}
        tile = Tile(title='t', show=table, **channels, at=at, **said)
        found = dashboards.draw(warehouse, tile)
        if 'problem' in found:
            wrong.append((one, found['problem']))
            continue
        rate = ('balance' in table and 'dual' in table) or table == 'source.avail'
        want = changed(dims, rows, one, rate) if 'against' in one else put(dims, rows, one)
        moved += 'against' in one and any(want.values())
        columns = [dim for dim in [*dims, *(part for part in one['drawn'] if part in PARTS)] if dim in one['drawn']]
        parted += columns != [dim for dim in columns if dim in dims]
        have = {tuple(row[dim] for dim in columns): row['value'] for row in found['rows'].to_dicts()}
        seen += len(want)
        if have != pytest.approx(want, rel=1e-9, abs=1e-6):
            wrong.append((one, list(want.items())[:3], list(have.items())[:3]))
    assert not wrong, f'{len(wrong)} of 40 tiles differ, the first being {wrong[0]}'
    assert seen > 100, 'the tiles have numbers to compare'
    assert parted > 3 or 'time' not in dims, 'and some of them tell the hours of a day apart'
    assert moved >= 5 or table == 'source.avail', 'and some are the change from the other scenario'


@pytest.mark.parametrize(
    'table', ['primal.p', 'source.load', 'dual.balance', 'expression.spend', 'dual(balance) / days']
)
def test_a_duration_curve_is_true_at_every_point_it_has(seasons, table: str):
    """Twenty curves of each entry: as long as a point says, a plain loop finds numbers as high as it, and no longer."""
    project, runs = seasons
    warehouse, pick = Warehouse(project, runs), random.Random(table)
    dims, rows = archived(runs, table)
    seen = 0
    for _ in range(20):
        lasting = pick.choice([['time'], ['season', 'time'], ['time', 'season']])
        rest = pick.sample([dim for dim in dims if dim not in lasting], len(dims) - len(lasting))
        aggregations = {
            dim: pick.choice(['sum', 'mean', 'max', 'min']) for dim in rest if dim not in ('scenario', 'season')
        }
        over = {dim: how for dim, how in aggregations.items() if pick.random() < 0.6}
        shown = [dim for dim in rest if dim not in over]
        at = {dim: pick.choice(LABELS[dim]) for dim in shown[2:]}
        ends = {'time': ['2030-01-02', '2030-01-02']} if pick.random() < 0.3 else {}
        one = {'drawn': [*lasting, *shown[:2]], 'at': at, 'range': ends, 'every': {}, 'over': over}
        channels = dict(zip(('color', 'facet'), shown, strict=False))
        lasts = 'days' if 'season' in lasting else None
        curve = {'mark': 'line', 'duration': lasting, 'lasts': lasts, **channels, 'at': at, 'range': ends, 'over': over}
        found = dashboards.draw(warehouse, Tile(title='t', show=table, **curve))
        assert 'problem' not in found, (one, found)
        curves = defaultdict(list)
        for key, value in put(dims, rows, one).items():
            named = dict(zip([dim for dim in dims if dim in one['drawn']], key, strict=True))
            lasts = DAYS[named['season']] if 'season' in lasting else 1.0
            curves[tuple(named[dim] for dim in shown[:2])].append((value, lasts))
        points = defaultdict(list)
        for row in found['rows'].to_dicts():
            points[tuple(row[dim] for dim in shown[:2])].append((row['duration'], row['value']))
        assert points.keys() == curves.keys(), one
        for name, some in points.items():
            numbers = curves[name]
            for lasts, value in some:
                higher = sum(weight for number, weight in numbers if number > value + 1e-9)
                as_high = sum(weight for number, weight in numbers if number >= value - 1e-9)
                assert higher < lasts <= as_high, (one, name, value)
            values = [value for _, value in some]
            every = [value for value, _ in numbers]
            assert (max(values), min(values)) == pytest.approx((max(every), min(every))), 'both ends are there'
            seen += len(some)
    assert seen > 100, 'the curves have points to compare'


def test_a_long_curve_loses_no_more_than_a_pixel(tmp_path, dispatch):
    """Points that a chart cannot tell apart are left out, and the peak and the last hour never are."""
    hours = "select unnest(range(timestamp '2030-01-01', timestamp '2031-01-01', interval 1 hour)) as time"
    long = {
        'sources/time.sql': f'{hours} order by time',
        'sources/load.sql': f'select scenario, time, 1 + 40 * abs(sin(epoch(time) / 7919)) + if(epoch(time) % 1e6 = 0, 9, 0) as value from ({hours}) cross join raw.scenario',
    }  # fmt: skip
    project = dispatch(long)
    found, _ = solve(project, only('base'), runs=tmp_path)
    warehouse = Warehouse(project, tmp_path)
    tile = Tile(title='t', show='load', mark='line', duration=['time'], at={'scenario': 'base'})
    points = dashboards.draw(warehouse, tile)['rows']
    numbers = pl.read_parquet(tmp_path / found.run / 'sources' / 'load.parquet')['value']
    assert numbers.len() == 8760
    assert 200 < points.height < 802, 'enough for a chart, whatever the length of the year'
    curve = numbers.sort(descending=True).to_list()
    peak, least = curve[0], curve[-1]
    assert (points['value'][0], points['value'][-1]) == pytest.approx((peak, least))
    assert points['duration'][-1] == 8760
    before = (0.0, peak)
    for lasts, value in points.select('duration', 'value').iter_rows():
        for hour in range(int(before[0]), int(lasts)):
            off = max(abs(curve[hour] - value) / (peak - least), abs(hour - before[0]) / 8760)
            assert off <= 1 / 400 + 1e-9, 'a number left out is within a pixel of what is drawn, across and up'
        before = (lasts, value)


def drawn(seasons: tuple[Project, Path], **tile: object) -> dict:
    return dashboards.draw(Warehouse(*seasons), Tile(title='t', **tile))


@pytest.mark.parametrize(
    ('tile', 'said'),
    [
        pytest.param({'show': 'p', 'x': 'unit', 'at': {'scenario': 'base'}, 'over': {'season': 'mean', 'time': 'max'}}, 'The average over season (2), then the highest over time (60).', id='in the order it is done'),
        pytest.param({'show': 'p', 'x': 'time', 'every': {'time': 'day'}, 'at': {'scenario': 'base', 'season': 'winter'}, 'over': {'unit': 'sum'}}, 'Added up over unit (4), then the average over each day. At season winter.', id='steps and what is held'),
        pytest.param({'show': 'p', 'x': 'season', 'range': {'time': ['2030-01-02', '2030-01-02']}, 'at': {'scenario': 'base', 'unit': ['gas', 'sun']}, 'over': {'unit': 'sum', 'time': 'sum'}}, 'Added up over time (24 of 60) and unit (2 of 4). At time 2030-01-02 to 2030-01-02.', id='a part of the labels, the last day whole'),
        pytest.param({'show': 'dual.balance', 'x': 'time', 'at': {'scenario': 'base', 'season': 'winter'}}, 'At season winter.', id='a price'),
        pytest.param({'show': 'avail', 'x': 'unit', 'at': {'scenario': 'base'}, 'over': {'time': 'mean'}}, 'The average over time (60). A row that the data leaves out is 0.75, as in the model.', id='a filled row'),
        pytest.param({'show': 'load', 'x': 'time', 'every': {'time': 'day'}, 'at': {'scenario': 'base'}, 'over': {'season': 'mean'}}, 'The average over season (2) and each day.', id='the steps last'),
        pytest.param({'show': 'load', 'mark': 'line', 'duration': ['season', 'time'], 'lasts': 'days', 'at': {'scenario': 'base'}}, 'Sorted from the highest, over season (2) and time (60), each for as long as days says.', id='a duration curve'),
        pytest.param({'show': 'p', 'mark': 'line', 'duration': ['time'], 'at': {'scenario': 'base', 'season': 'winter'}, 'range': {'time': ['2030-01-02', '2030-01-02']}, 'over': {'unit': 'sum'}}, 'Added up over unit (4), then sorted from the highest, over time (24 of 60). At season winter and time 2030-01-02 to 2030-01-02.', id='a duration curve of a sum'),
        pytest.param({'show': 'load', 'x': 'time.hour', 'at': {'scenario': 'base'}, 'over': {'season': 'mean'}}, 'The average over season (2) and each hour of the day.', id='an average day'),
        pytest.param({'show': 'p', 'x': 'time.hour', 'at': {'scenario': 'base', 'season': 'winter'}, 'over': {'unit': 'mean'}}, 'The average over unit (4) and each hour of the day. At season winter.', id='what is aggregated whole comes first'),
        pytest.param({'show': 'load', 'mark': 'cells', 'x': 'time', 'y': 'time.hour', 'every': {'time': 'day'}, 'at': {'scenario': 'base', 'season': 'winter'}}, 'The average over each hour of each day. At season winter.', id='a day beside a day'),
        pytest.param({'show': 'load', 'mark': 'cells', 'x': 'time.month', 'y': 'time.weekday', 'at': {'scenario': 'base', 'season': 'winter'}, 'over': {'time': 'max'}}, 'The highest over each month of the year and weekday. At season winter.', id='two parts'),
        pytest.param({'show': 'store', 'x': 'season', 'over': {'time': 'mean', 'scenario': 'max'}}, 'The average over time (60), then the highest over scenario (2).', id='over the scenarios'),
    ],
)  # fmt: skip
def test_a_tile_says_what_was_done(seasons, tile: dict, said: str):
    assert drawn(seasons, **tile)['aggregation'] == said


def test_nothing_aggregated_is_no_row_rather_than_an_empty_one(seasons):
    tile = {'show': 'cost', 'mark': 'table', 'at': {'unit': ['oil']}, 'over': {'unit': 'sum', 'scenario': 'max'}}
    assert drawn(seasons, **tile)['rows'].is_empty(), 'no unit is called oil'


NOT_WHOLE = 'The first and the last day of time are not whole, so less is added up there.'


@pytest.mark.parametrize(
    ('tile', 'mind'),
    [
        pytest.param({'show': 'store', 'x': 'season', 'over': {'time': 'sum'}}, ['store is a stock along time, so its average over time is usually what is meant, and not a sum.'], id='a stock added up over time'),
        pytest.param({'show': 'store', 'x': 'time', 'over': {'season': 'sum'}}, ['The model counts each season by days, and here each counts once. days * store is what the model counts.'], id='a stock added up over anything else'),
        pytest.param({'show': 'yearly', 'x': 'time', 'over': {'season': 'sum'}}, [], id='what has counted the days itself'),
        pytest.param({'show': 'load', 'x': 'time', 'over': {'season': 'mean'}}, ['The model counts each season by days, and here each counts once. sum(days * load, over=season) / sum(days, over=season) is what the model counts.'], id='an average of seasons that count unlike'),
        pytest.param({'show': 'load', 'x': 'time', 'over': {'season': 'max'}}, [], id='a peak, whatever it counts for'),
        pytest.param({'show': 'dual.balance', 'x': 'time', 'at': {'season': 'winter'}}, ['The model counts each season by days, so this is the price of all that a season stands for. dual(balance) / days is that of one.'], id='a price'),
        pytest.param({'show': 'dual.balance', 'x': 'time', 'over': {'season': 'mean'}}, ['The model counts each season by days, so this is the price of all that a season stands for. sum(dual(balance), over=season) / sum(days, over=season) is that of one.'], id='an average price'),
        pytest.param({'show': 'dual.balance', 'x': 'time', 'over': {'season': 'sum'}}, [], id='what one more in every season costs'),
        pytest.param({'show': 'cost', 'mark': 'table', 'over': {'unit': 'sum'}}, ['cost is a rate, which the model multiplies, so its average over unit is usually what is meant, and not a sum.'], id='a rate added up'),
        pytest.param({'show': 'p', 'x': 'season', 'over': {'unit': 'sum', 'time': 'mean'}}, [], id='a sum has a row wherever one of its parts does'),
        pytest.param({'show': 'p', 'x': 'unit', 'at': {'season': 'winter'}, 'over': {'time': 'mean'}}, ['p has no row at some labels. Those are left out of the average, and do not count as zero.'], id='an average with gaps'),
        pytest.param({'show': 'p', 'x': 'unit', 'at': {'season': 'winter', 'unit': ['gas', 'sun']}, 'over': {'time': 'mean'}}, [], id='an average of labels without a gap'),
        pytest.param({'show': 'load', 'x': 'time', 'at': {'season': 'winter'}, 'every': {'time': 'day'}, 'over': {'time': 'sum'}}, [NOT_WHOLE], id='days cut short'),
        pytest.param({'show': 'load', 'x': 'time', 'at': {'season': 'winter'}, 'every': {'time': 'day'}, 'over': {'time': 'sum'}, 'range': {'time': ['2030-01-02', '2030-01-02']}}, [], id='a whole day'),
        pytest.param({'show': 'load', 'x': 'time', 'at': {'season': 'winter'}, 'every': {'time': 'day'}}, [], id='an average needs no whole day'),
        pytest.param({'show': 'yearly', 'x': 'time', 'every': {'time': 'day'}, 'over': {'time': 'sum', 'season': 'mean'}, 'range': {'time': ['2030-01-02', '2030-01-02']}}, [], id='an average of whole days, which are fewer than the hours'),
        pytest.param({'show': 'load', 'x': 'time.hour', 'at': {'season': 'winter'}, 'over': {'time': 'sum'}}, ['Not every hour of the day has as many labels of time, so less is added up at some.'], id='hours that some days have not'),
        pytest.param({'show': 'load', 'x': 'time.hour', 'at': {'season': 'winter'}, 'over': {'time': 'sum'}, 'range': {'time': ['2030-01-02', '2030-01-02']}}, [], id='hours of whole days'),
        pytest.param({'show': 'load', 'x': 'time.hour', 'facet': 'time', 'every': {'time': 'day'}, 'at': {'season': 'winter'}, 'over': {'time': 'sum'}}, [], id='each hour of each day alone'),
        pytest.param({'show': 'load', 'x': 'time.hour', 'at': {'season': 'winter'}}, [], id='an average needs no whole days'),
        pytest.param({'show': 'p', 'x': 'time.hour', 'at': {'season': 'winter', 'unit': 'coal'}}, ['p has no row at some labels. Those are left out of the average, and do not count as zero.'], id='an average day with gaps'),
        pytest.param({'show': 'p', 'x': 'time.hour', 'at': {'unit': 'coal'}, 'over': {'time': 'sum', 'season': 'max'}, 'range': {'time': ['2030-01-02', '2030-01-02']}}, [], id='no row is none of a sum, whatever comes after'),
        pytest.param({'show': 'share', 'x': 'season', 'over': {'time': 'sum'}}, ['share is a ratio, so its average over time is usually what is meant, and not a sum.'], id='a ratio added up'),
    ],
)  # fmt: skip
def test_what_a_reader_has_to_know(seasons, tile: dict, mind: list[str]):
    at = {'scenario': 'base'} | tile.get('at', {})
    assert drawn(seasons, **{'mark': 'bar'} | tile | {'at': at})['notes'] == mind


def test_a_number_goes_in_steps_from_its_first_label(solved):
    """Of hours that start at one, the first day is 1 to 24, and not what is left of a day that starts at zero."""
    project, runs = solved
    at = {'scenario': 'base', 'year': 2030, 'day': 'winter'}
    found = drawn((project, runs), show='load', mark='line', x='hour', every={'hour': 6}, over={'hour': 'sum'}, at=at)
    rows = pl.read_parquet(runs / find(project, runs, 'base').run.run / 'sources' / 'load.parquet')
    load = rows.filter(pl.col('year') == 2030, pl.col('day') == 'winter').sort('hour')['value'].to_list()
    assert found['rows']['hour'].to_list() == [0, 6, 12, 18]
    assert found['rows']['value'].to_list() == pytest.approx([sum(load[at : at + 6]) for at in range(0, 24, 6)])
    assert found['notes'] == [], 'every step is whole'
    kept = [hour for hour in range(24) if hour not in (7, 8)]
    found = drawn(
        (project, runs),
        show='load',
        mark='line',
        x='hour',
        every={'hour': 6},
        over={'hour': 'sum'},
        at=at | {'hour': kept},
    )
    assert found['notes'] == ['Not every step of 6 has as many labels of hour, so less is added up at some.']


def test_what_a_sweep_hands_on_is_a_stock_along_it(solved):
    """The fleet of 2030 stands in 2035 too, so four years of it added up is no fleet."""
    at, over = {'scenario': 'base'}, {'year': 'sum'}
    assert 'stock along year' in drawn(solved, show='total', mark='bar', x='generator', at=at, over=over)['notes'][0]
    assert 'stock' not in str(drawn(solved, show='emissions', mark='table', at=at, over=over)['notes'])
    assert drawn(solved, show='existing', mark='bar', x='generator', at=at)['notes'] == [
        'This is what the first year starts from. Each later one takes it from total.'
    ], 'the data has the first year alone'


def test_a_typical_day_counts_as_often_as_it_stands_for(solved):
    """The total is the one the model's own objective pays for, and the price that of one day, where the tile asks for them."""
    project, runs = solved
    at = {'scenario': 'base'}
    p = drawn(
        solved, show='weight * p', mark='bar', x='year', color='generator', at=at, over={'day': 'sum', 'hour': 'sum'}
    )
    cost = pl.read_parquet(runs / find(project, runs, 'base').run.run / 'sources' / 'cost.parquet')
    opex = drawn(solved, show='opex', mark='bar', x='year', color='generator', at=at)['rows']
    paid = p['rows'].join(cost, on=['year', 'generator'], suffix='_cost').sort('year', 'generator')
    want = opex.sort('year', 'generator')['value'].to_list()
    assert (paid['value'] * paid['value_cost']).to_list() == pytest.approx(want)
    price = drawn(solved, show='dual(balance) / weight', mark='cells', x='hour', y='day', at=at | {'year': 2045})
    view = Warehouse(project, runs).query(
        "select hour, day, price from power_price where scenario = 'base' and year = 2045"
    )
    both = price['rows'].join(view, on=['hour', 'day'])
    assert both.height == 72, 'every hour of three days'
    assert both['value'].to_list() == pytest.approx(both['price'].to_list())


@pytest.mark.parametrize(
    'tile',
    [
        pytest.param({'show': 'p', 'over': {'season': 'sum', 'time': 'sum', 'unit': 'sum'}}, id='a sum'),
        pytest.param({'show': 'load', 'over': {'season': 'mean', 'time': 'max'}}, id='an average'),
        pytest.param({'show': 'days * p', 'over': {'season': 'sum', 'time': 'sum', 'unit': 'sum'}}, id='one that does so'),
        pytest.param({'show': 'dual.balance', 'color': 'season', 'over': {'time': 'mean'}}, id='a price'),
        pytest.param({'show': 'p * 2', 'over': {'season': 'sum', 'time': 'mean', 'unit': 'sum'}}, id='an expression'),
        pytest.param({'show': 'terms.balance', 'color': 'term', 'over': {'season': 'sum', 'time': 'sum'}}, id='a balance'),
    ],
)  # fmt: skip
def test_what_is_offered_in_place_of_a_number_that_counts_each_label_once_has_nothing_to_mind(seasons, tile: dict):
    """A click on it leaves the rest of the tile as it is, but for a dimension that the expression has aggregated."""
    tile = {'x': 'scenario', 'mark': 'bar'} | tile
    found = drawn(seasons, **tile)
    if tile['show'] in ('days * p', 'terms.balance'):
        assert found['instead'] is None, 'nothing does better'
        return
    instead = found['instead']
    over = {dim: how for dim, how in tile['over'].items() if f'over={dim}' not in instead}
    better = drawn(seasons, **tile | {'show': instead, 'over': over})
    assert better['instead'] is None, instead
    assert not any('counts' in words for words in better['notes']), better['notes']
    assert better['rows']['value'].to_list() != pytest.approx(found['rows']['value'].to_list())


def test_labels_that_all_count_once_are_nothing_to_mind(dispatch, tmp_path):
    """An hour of a year of hours counts for one hour, so there is nothing that a sum without it would miss."""
    project = dispatch(HOURS | {'sources/hours.sql': 'select time, 1.0 as value from raw.demand'})
    solve(project, only('base'), runs=tmp_path / 'runs')
    tile = {'show': 'p', 'mark': 'bar', 'x': 'unit', 'at': {'scenario': 'base'}, 'over': {'time': 'sum'}}
    found = drawn((project, tmp_path / 'runs'), **tile)
    assert (found['notes'], found['derived_unit']) == ([], 'MWh'), 'and added up it is in what the hours are in'


@pytest.mark.parametrize(
    ('tile', 'rate'),
    [
        pytest.param({'show': 'p', 'color': 'unit', 'over': {'time': 'sum'}}, False, id='energy adds up'),
        pytest.param({'show': 'store', 'over': {'time': 'mean'}}, False, id='what is stored in two seasons does too'),
        pytest.param({'show': 'share', 'over': {'time': 'mean'}}, True, id='a share does not'),
        pytest.param({'show': 'dual.balance', 'over': {'time': 'mean'}}, True, id='nor does a price'),
        pytest.param({'show': 'days'}, True, id='nor what counts days'),
    ],
)  # fmt: skip
def test_a_map_has_the_places_and_whether_a_size_says_something(seasons, tile: dict, rate: bool):
    found = drawn(seasons, mark='map', x='season', at={'scenario': 'base'}, **tile)
    assert found['places'] == {'season': {'file': 'places/season.sql', 'at': {'winter': (11, 47.5)}}}, (
        'summer has none, which the page says'
    )
    assert {row['season'] for row in found['rows'].to_dicts()} == {'winter', 'summer'}, (
        'and has its numbers all the same'
    )
    assert found['is_rate'] is rate
    bars = drawn(seasons, mark='bar', x='season', at={'scenario': 'base'}, **tile)
    assert bars['is_rate'] is False, 'the bars of a price start at zero and have a legend, as all others'


@pytest.mark.parametrize(
    'tile',
    [
        pytest.param({'show': 'share', 'color': 'time'}, id='shares'),
        pytest.param({'show': 'p', 'color': 'time', 'every': {'time': 'day'}, 'over': {'unit': 'sum'}}, id='the means of days'),
        pytest.param({'show': 'p', 'color': 'time.hour', 'over': {'unit': 'sum'}}, id='the means of an hour of all days'),
        pytest.param({'show': 'p', 'color': 'unit', 'over': {'time': 'max'}}, id='peaks'),
    ],
)  # fmt: skip
def test_a_pie_is_of_parts_that_add_up(seasons, tile: dict):
    found = drawn(seasons, mark='map', x='season', at={'scenario': 'base'}, **tile)
    assert f'do not add up over {tile["color"]}, so a pie of them is no whole.' in found['problem']


@pytest.mark.parametrize('over', ['sum', 'mean'])
def test_a_pie_of_technologies_adds_up(seasons, over: str):
    assert 'rows' in drawn(
        seasons, show='p', mark='map', x='season', color='unit', at={'scenario': 'base'}, over={'time': over}
    )


def test_a_pie_of_days_adds_up_once_each_is_a_sum(seasons):
    tile = {'show': 'p', 'color': 'time', 'every': {'time': 'day'}, 'over': {'unit': 'sum', 'time': 'sum'}}
    assert 'rows' in drawn(seasons, mark='map', x='season', at={'scenario': 'base'}, **tile)


@pytest.mark.parametrize(('x', 'to'), [('unit', 'time'), ('time', 'unit')])
def test_both_ends_of_a_sankey_add_up(seasons, x: str, to: str):
    days = {'show': 'p', 'x': x, 'to': to, 'every': {'time': 'day'}, 'at': {'scenario': 'base'}}
    found = drawn(seasons, mark='sankey', **days, over={'season': 'sum'})
    assert 'The numbers of p do not add up over time' in found['problem'], 'the mean of a day is no part of a whole'
    assert 'problem' not in drawn(seasons, mark='sankey', **days, over={'season': 'sum', 'time': 'sum'})


def test_a_map_without_its_places_is_a_problem_of_its_own(seasons):
    tile = {
        'show': 'p',
        'mark': 'map',
        'x': 'unit',
        'over': {'time': 'sum', 'season': 'sum'},
        'at': {'scenario': 'base'},
    }
    assert drawn(seasons, **tile)['problem'] == 'places/unit.sql does not exist, so nothing says where each unit is'


def test_a_dimension_says_whether_it_has_places(seasons):
    project, runs = seasons
    placed = {one['name']: one['has_places'] for one in entries.read(project, runs)['dimensions']}
    assert placed == {'season': True, 'time': False, 'unit': False}


def test_the_parts_of_a_time_come_in_the_order_of_the_calendar(seasons):
    tile = {'show': 'load', 'mark': 'cells', 'x': 'time.weekday', 'y': 'time.month', 'facet': 'time.hour'}
    found = drawn(seasons, **tile, at={'scenario': 'base', 'season': 'winter'})
    assert found['labels'] == {
        'time.weekday': ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'],
        'time.month': ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'],
        'time.hour': list(range(24)),
    }, 'the ones no row has too, so that a chart of another month has them in the same place'


@pytest.mark.parametrize(
    ('tile', 'mind', 'lasting'),
    [
        pytest.param({'show': 'load', 'duration': ['season', 'time'], 'lasts': 'days', 'at': {}}, ['What a length of days is in is not known, because units.yaml has nothing for days.'], '', id='no unit'),
        pytest.param({'show': 'p', 'duration': ['time'], 'at': {'season': 'winter', 'unit': 'coal'}}, ['p has no row at some labels. Those are left out, and the curve is shorter by them.', 'It counts labels of time. How long each lasts is not known, because units.yaml has nothing for time.'], '', id='with gaps'),
    ],
)  # fmt: skip
def test_what_a_reader_has_to_know_of_a_duration_curve(seasons, tile: dict, mind: list[str], lasting: str):
    found = drawn(seasons, mark='line', **tile | {'at': {'scenario': 'base'} | tile['at']})
    assert (found['notes'], found['duration_unit']) == (mind, lasting)


def test_the_hours_of_typical_days_come_to_a_year(solved):
    tile = {'show': 'load', 'mark': 'line', 'duration': ['hour', 'day'], 'at': {'scenario': 'base', 'year': 2030}}
    found = drawn(solved, **tile, lasts='weight')
    assert (found['rows']['duration'].max(), found['duration_unit'], found['notes']) == (8760, 'h', [])


@pytest.mark.parametrize('scale', [1e-9, 1.0, 1e9])
def test_what_a_solver_leaves_instead_of_a_zero_is_no_step_of_a_curve(dispatch, tmp_path, scale: float):
    model = DISPATCH['spec.yaml'].replace('load: {', 'most: {dims: [time]}\n          load: {')
    time = "select unnest(range(timestamp '2030-01-01', timestamp '2030-01-01 05:00', interval 1 hour)) as time"
    files = {
        'spec.yaml': model,
        'sources/time.sql': f'{time} order by time',
        'sources/load.sql': f'select scenario, time, 1.0 as value from ({time}) cross join raw.scenario',
        'sources/most.sql': f'select time, {scale} * [50.0, 50.0 - 1e-12, 3e-14, 0.0, -2e-14][1 + hour(time)] as value from ({time})',
    }
    solve(dispatch(files), only('base'), runs=tmp_path)
    tile = Tile(title='t', show='most', mark='line', duration=['time'], at={'scenario': 'base'})
    curve = dashboards.draw(Warehouse(dispatch(files), tmp_path), tile)['rows'].rows()
    assert curve == [(2.0, scale * (50.0 - 1e-12)), (5.0, scale * -2e-14)], 'each step at the lowest of its numbers'


#: A step of two hours, by which the model counts it.
HOURS = {
    'units.yaml': '{p: MW, hours: h}',
    'spec.yaml': DISPATCH['spec.yaml']
    .replace('sum(p * cost)', 'sum(hours * p * cost)')
    .replace('load: {', 'hours: {dims: [time]}\n          load: {'),
    'sources/hours.sql': 'select time, 2.0 as value from raw.demand',
}


def test_a_curve_says_what_would_say_how_long_a_label_lasts(dispatch, tmp_path):
    project = dispatch(HOURS)
    solve(project, only('base'), runs=tmp_path / 'runs')
    curve = {'show': 'load', 'mark': 'line', 'duration': ['time'], 'at': {'scenario': 'base'}}
    blind = drawn((project, tmp_path / 'runs'), **curve)
    assert 'Say so with lasts: hours.' in blind['notes'][-1]
    told = drawn((project, tmp_path / 'runs'), **curve, lasts='hours')
    assert (told['notes'], told['duration_unit']) == ([], 'h')
    assert told['rows']['duration'].max() == 2 * blind['rows']['duration'].max()


def test_a_length_that_some_label_has_none_of_is_a_problem_and_no_wrong_number(dispatch, tmp_path):
    project = dispatch(
        HOURS
        | {
            'spec.yaml': HOURS['spec.yaml'].replace('hours: {dims: [time]}', 'hours: {dims: [time], missing: absent}'),
            'sources/hours.sql': 'select time, 2.0 as value from raw.demand limit 1',
        }
    )
    solve(project, only('base'), runs=tmp_path / 'runs')
    curve = {'show': 'load', 'mark': 'line', 'duration': ['time'], 'at': {'scenario': 'base'}, 'lasts': 'hours'}
    found = drawn((project, tmp_path / 'runs'), **curve)
    assert found['problem'] == "'hours' has no number for some time, so nothing says how long that lasts"


def test_a_weight_that_differs_between_years_counts_in_its_own(pathway, tmp_path):
    """A total over the days first knows no year any more, and an expression has each year's days in it already."""
    weight = 'select year, day, days + if(year = 2045, 1, 0) as value from raw.typical_day, (select distinct year from raw.build_cost)'
    spec = (PATHWAY / 'spec.yaml').read_text().replace('weight: {dims: [day]', 'weight: {dims: [year, day]')
    project = pathway({'sources/weight.sql': weight, 'spec.yaml': spec})
    runs = tmp_path / 'runs'
    found, _ = solve(project, only('base'), runs=runs)
    p, over = {'show': 'weight * p', 'mark': 'bar', 'at': {'scenario': 'base'}}, {'hour': 'sum', 'generator': 'sum'}
    by_year = drawn((project, runs), x='year', **p, over=over | {'day': 'sum'})['rows']
    rows = pl.read_parquet(runs / found.run / 'answer/primal/p/*.parquet')
    days = dict(pl.read_csv(PATHWAY / 'data/typical_day.csv').select('day', 'days').iter_rows())
    want: dict[int, float] = defaultdict(float)
    for one in rows.to_dicts():
        want[one['year']] += one['value'] * (days[one['day']] + (one['year'] == 2045))
    assert dict(by_year.iter_rows()) == pytest.approx(want)
    whole = drawn((project, runs), x='scenario', **p, over=over | {'day': 'sum', 'year': 'sum'})['rows']
    assert whole['value'].item() == pytest.approx(sum(want.values())), 'each year with its own days'
    curve = {'show': 'load', 'mark': 'line', 'duration': ['day', 'hour'], 'lasts': 'weight', 'at': {'scenario': 'base'}}
    mixed = drawn((project, runs), **curve, over={'year': 'mean'})
    assert mixed['problem'].startswith("'weight' differs from year to year, which is aggregated before")
    assert 'rows' in drawn((project, runs), **curve, color='year')


UNITED = '{p: MW, load: GW, spend: EUR/h, yearly: MW, store: MWh, share: 1, dual.balance: EUR/MWh, time: h%s}'


@pytest.mark.parametrize(
    ('tile', 'days', 'unit', 'said'),
    [
        pytest.param({'show': 'p', 'x': 'unit', 'over': {'time': 'sum', 'season': 'sum'}}, '1', 'MWh', 'So MW become MWh.', id='power over hours, days being a count'),
        pytest.param({'show': 'p', 'x': 'unit', 'over': {'time': 'mean', 'season': 'max'}}, '1', 'MW', '', id='an average and a peak keep it'),
        pytest.param({'show': 'p', 'x': 'time', 'every': {'time': 'day'}, 'at': {'season': 'winter'}, 'over': {'unit': 'sum', 'time': 'sum'}}, '1', 'MWh', 'So MW become MWh.', id='each step'),
        pytest.param({'show': 'p', 'x': 'time', 'at': {'season': 'winter'}, 'over': {'unit': 'sum'}}, '1', 'MW', '', id='plants beside each other'),
        pytest.param({'show': 'days * p', 'x': 'unit', 'at': {'time': '2030-01-01T06:00:00'}, 'over': {'season': 'sum'}}, 'd', 'd*MW', '', id='what an expression makes of it'),
        pytest.param({'show': 'spend', 'x': 'unit', 'at': {'season': 'winter'}, 'over': {'time': 'sum'}}, '1', 'EUR', 'So EUR/h become EUR.', id='a rate per hour over hours'),
        pytest.param({'show': 'yearly', 'x': 'time', 'over': {'season': 'sum'}}, 'd', 'MW', '', id='what is named has the unit that it is given'),
        pytest.param({'show': 'share', 'x': 'season', 'over': {'time': 'sum'}}, '1', 'h', 'So 1 become h.', id='a count of hours'),
        pytest.param({'show': 'fed', 'x': 'season', 'over': {'time': 'sum'}}, '1', '', '', id='nothing is known of the entry'),
    ],
)  # fmt: skip
def test_a_sum_over_time_changes_the_unit(seasons, tmp_path, tile: dict, days: str, unit: str, said: str):
    tile = {'mark': 'bar'} | tile | {'at': {'scenario': 'base'} | tile.get('at', {})}
    found = drawn(measured(seasons, tmp_path, f', days: {days}'), **tile)
    assert found['derived_unit'] == unit
    assert found['aggregation'].endswith(said) if said else 'become' not in found['aggregation']
    assert not any("'units'" in one for one in found['notes'])


def test_a_unit_is_left_out_where_the_project_does_not_say_enough(seasons, tmp_path):
    """Loads added up over steps of no known length are in no known unit, so the chart says neither that nor a guess."""
    project, runs = measured(seasons, tmp_path, '')
    write(project.root, {'units.yaml': (UNITED % '').replace(', time: h', '')})
    at, over = {'scenario': 'base', 'season': 'winter'}, {'time': 'sum'}
    found = drawn((Project(project.root), runs), show='load', mark='table', at=at, over=over)
    assert found['derived_unit'] == ''
    assert found['notes'] == [
        'load is in GW. What it is in once it is added up over time is not known, because units.yaml has nothing for time.'
    ]


def measured(seasons: tuple[Project, Path], tmp_path: Path, more: str) -> tuple[Project, Path]:
    return write(tmp_path / 'project', SEASONS | {'units.yaml': UNITED % more}), seasons[1]
