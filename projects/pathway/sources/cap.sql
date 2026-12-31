-- A year the policy does not cap gets a cap no fleet here could reach.
select scenario, build_cost.year, coalesce(tonnes, 1e12) as value
from raw.scenario
cross join (select distinct year from raw.build_cost) as build_cost
left join raw.co2_cap on policy = co2_policy and co2_cap.year = build_cost.year
