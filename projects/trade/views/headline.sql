-- What each scenario costs across the year, what it emits, what crosses a line, and the average price of a MWh over the hours and zones.
with
paid as (select scenario, sum(spend.value) + any_value(unmet.value) as cost from spend join unmet using (scenario) group by scenario),
emitted as (select scenario, sum(value) as tonnes_of_co2 from emissions group by scenario),
traded as (select scenario, sum(flow.value * hours.value) as traded_mwh from flow join source.hours as hours using (scenario, snapshot) group by scenario),
priced as (select scenario, sum(balance.value) / sum(hours.value) as average_price from dual.balance as balance join source.hours as hours using (scenario, snapshot) group by scenario)
select scenario, cost, tonnes_of_co2, traded_mwh, average_price
from paid
join emitted using (scenario)
join traded using (scenario)
join priced using (scenario)
order by scenario
