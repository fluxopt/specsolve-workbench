-- What each scenario costs across the year, what it emits, what crosses a line, and the average price of a MWh over the hours and zones.
with
emitted as (select run, sum(value) as tonnes from emissions group by run),
traded as (select run, sum(flow.value * hours.value) as mwh from flow join source.hours as hours using (run, snapshot) group by run),
priced as (select run, sum(balance.value) / sum(hours.value) as price from dual.balance as balance join source.hours as hours using (run, snapshot) group by run)
select scenario, any_value(objective) as cost, any_value(tonnes) as tonnes_of_co2, any_value(mwh) as traded_mwh, any_value(price) as average_price
from scenarios
join solves using (run)
join emitted using (run)
join traded using (run)
join priced using (run)
group by scenario
order by scenario
