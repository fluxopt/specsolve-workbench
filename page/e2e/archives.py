"""Archives of a model that is no project: what to take along, in a small sack and a large one, one stopped early, and one nobody can read."""

import sys
from pathlib import Path

import polars as pl
import specsolve as sps

SACK = {
    'description': 'what to take along',
    'dimensions': {'item': {'dtype': 'str'}},
    'parameters': {'worth': {'dims': ['item']}, 'size': {'dims': ['item']}, 'room': {'dims': []}},
    'variables': {'take': {'dims': ['item'], 'domain': 'binary'}},
    'constraints': {'fit': {'dims': [], 'expression': 'sum(size * take) <= room'}},
    'objective': {'sense': 'maximize', 'expression': 'sum(worth * take)'},
}
ITEMS = ['book', 'lamp', 'rope', 'tent']

folder = Path(sys.argv[1])
for name, room in {'large': 7.0, 'small': 5.0, 'stopped': 3.0, 'unread': 1.0}.items():
    sources = {
        'item': pl.DataFrame({'item': ITEMS}),
        'worth': pl.DataFrame({'item': ITEMS, 'value': [3.0, 4.0, 2.0, 9.0]}),
        'size': pl.DataFrame({'item': ITEMS, 'value': [1.0, 2.0, 1.0, 4.0]}),
        'room': room,
    }
    sps.solve(SACK, sources, archive=folder / name)
record = folder / 'stopped' / 'answer' / 'record.parquet'
pl.read_parquet(record).with_columns(termination_condition=pl.lit('time_limit')).write_parquet(record)
(folder / 'unread' / 'answer' / 'format.json').write_text('{"layout": 1}')
