"""What stands in for an agent in `draft.spec.ts`: it changes a scenario, or waits to be stopped, and says so."""

import sys
import time
from pathlib import Path

asked = sys.stdin.readline().strip()
print('I look at the scenarios.', flush=True)
if asked.startswith('Fail'):
    sys.exit('I cannot do that.')
if asked.startswith('Wait'):
    Path('notes.md').write_text('not done yet')
    time.sleep(60)
time.sleep(2)
with Path('scenarios.yaml').open('a') as file:
    file.write('  dear_solar:\n    description: solar costs half as much again\n    levers: {solar_cost: 1.5}\n')
print('\nI added **dear_solar**, where solar costs half as much again.')
