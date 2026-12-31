-- What the cost of a scenario is made of: building each technology, paid for in every year it stands, and running it.
select scenario, generator || ' built' as part, sum(capex.value) as cost
from capex
join source.year as later using (scenario)
where capex.year <= later.year
group by all
union all
select scenario, generator || ' run' as part, sum(value) as cost
from opex
group by all
having cost > 0
order by scenario, part
