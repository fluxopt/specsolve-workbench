-- The sun by the hour and the season, the wind in fronts that cross the zones from west to east, and nuclear plants that are serviced in summer.
with
hour as (select hours, unnest(range(timestamp '2030-01-01', timestamp '2031-01-01', to_hours(hours))) as ts from raw.step),
factor as (
  select
    ts,
    zone,
    unnest(['sun', 'wind', 'nuclear']) as fuel,
    unnest([
      sun * greatest(0, sin(pi() * (hour(ts) + hours / 2 - 6) / 12)) * (0.42 - 0.24 * cos(2 * pi() * dayofyear(ts) / 365)),
      greatest(
        0.02,
        0.30 + 0.07 * cos(2 * pi() * dayofyear(ts) / 365)
          + 0.16 * sin(epoch(ts) / 86400 * 1.1 - wind_phase) + 0.09 * sin(epoch(ts) / 86400 * 0.37 - wind_phase * 2)
      ),
      0.84 + 0.10 * cos(2 * pi() * dayofyear(ts) / 365)
    ]) as value
  from hour
  cross join raw.zone
)
select ts as snapshot, concat_ws(' ', zone, fuel, part) as plant, value
from factor
join raw.plant using (zone, fuel)
