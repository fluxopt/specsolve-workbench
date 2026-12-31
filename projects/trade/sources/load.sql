-- Higher in winter, by day and in the evening, and lower at the weekend.
select
  ts as snapshot,
  zone,
  mean_mw * (
    1 + winter * cos(2 * pi() * dayofyear(ts) / 365)
    + 0.13 * sin(pi() * (hour(ts) + hours / 2 - 8) / 12) + 0.05 * sin(pi() * (hour(ts) + hours / 2 - 5) / 6)
    - if(isodow(ts) > 5, 0.10, 0)
  ) as value
from (select hours, unnest(range(timestamp '2030-01-01', timestamp '2031-01-01', to_hours(hours))) as ts from raw.step)
cross join raw.zone
