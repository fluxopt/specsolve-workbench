-- The capacity standing in each year, one row per technology.
select scenario, year, generator, value as mw
from total
order by scenario, year
