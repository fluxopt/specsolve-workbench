-- What the cost of a scenario is made of: running each technology, and the load that is not met.
select scenario, tech, value as cost from spend where cost > 0
union all
select scenario, 'load not met' as tech, value as cost from unmet where cost > 0
order by scenario, tech
