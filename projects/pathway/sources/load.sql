select scenario, year, day, hour, round(peak_mw * factor * share, 3) as value
from raw.load_shape
join raw.typical_day using (day)
join raw.demand_outlook on true
join raw.scenario on demand_outlook = outlook
