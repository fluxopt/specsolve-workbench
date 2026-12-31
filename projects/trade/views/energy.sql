-- Where the energy of a year comes from and where it goes, in TWh: a row per scenario and flow, from a fuel or another zone, through a zone, to its load or away.
with
made as (
  select scenario, fuel as source, zone as target, sum(output.value * hours.value) as mwh
  from output join source.hours as hours using (scenario, snapshot) group by all
),
crossed as (
  select scenario, sum(arriving.value * hours.value) as arrived, sum(leaving.value * hours.value) as went, zone
  from arriving join leaving using (scenario, snapshot, zone) join source.hours as hours using (scenario, snapshot) group by all
),
used as (
  select scenario, zone as source, sum(load.value * hours.value) as mwh
  from source.load as load join source.hours as hours using (scenario, snapshot) group by all
),
short as (
  select scenario, zone as target, sum(shed.value * hours.value) as mwh
  from shed join source.hours as hours using (scenario, snapshot) group by all
),
every as (
  select scenario, source, target, mwh from made
  union all select scenario, 'imports', zone, arrived from crossed
  union all select scenario, zone, 'exports', went from crossed
  union all select scenario, 'not met', target, mwh from short
  union all select scenario, source, 'load', mwh from used
)
select scenario, source, target, mwh / 1e6 as twh
from every
where mwh > 0
order by scenario, twh desc
