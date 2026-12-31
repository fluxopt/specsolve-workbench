-- What each technology's fuel costs, from the output and the price it was solved with.
select scenario, year, generator, sum(p.value * weight.value * cost.value) as fuel_cost
from p
join source.weight as weight using (scenario, day)
join source.cost as cost using (scenario, year, generator)
group by all
having fuel_cost > 0
order by scenario, year
