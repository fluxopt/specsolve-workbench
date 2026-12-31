-- What each scenario costs over the four years, with every plant paid for in each year it stands, and what it emits.
with
standing as (
  select scenario, sum(capex.value) as cost
  from capex join source.year as later using (scenario)
  where capex.year <= later.year
  group by scenario
),
running as (select scenario, sum(value) as cost from opex group by scenario)
select
  scenario,
  any_value(standing.cost + running.cost) as cost,
  arg_min(emissions.value, year) as first_emissions,
  arg_max(emissions.value, year) as last_emissions,
  -arg_max(carbon.value, year) as last_carbon_price
from standing
join running using (scenario)
join emissions using (scenario)
join dual.carbon as carbon using (scenario, year)
group by scenario
order by cost
