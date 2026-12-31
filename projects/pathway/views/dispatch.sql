-- What each technology produces in every hour.
select scenario, year, day, hour, generator, value as mw
from p
order by scenario, year, day, hour
