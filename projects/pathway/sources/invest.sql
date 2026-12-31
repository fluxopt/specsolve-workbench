select scenario, year, generator, per_mw_year * if(generator = 'solar', solar_cost, 1) as value
from raw.build_cost
cross join raw.scenario
