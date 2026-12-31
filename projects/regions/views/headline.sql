-- What each scenario costs across the year, how much gas it burns, and the average price of a MWh over the hours and regions.
with
paid as (select scenario, sum(cost) as cost from cost_parts group by scenario),
burnt as (select scenario, sum(p.value * hours.value) as gas_mwh from p join source.hours as hours using (scenario, snapshot) where tech = 'gas' group by scenario),
priced as (select scenario, sum(balance.value) / sum(hours.value) as average_price from dual.balance as balance join source.hours as hours using (scenario, snapshot) group by scenario)
select scenario, cost, gas_mwh, average_price
from paid
join burnt using (scenario)
join priced using (scenario)
order by scenario
