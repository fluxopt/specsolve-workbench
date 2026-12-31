-- What one more MWh would cost in every hour. The dual counts every day a typical day stands for, so it is divided by them.
select scenario, year, day, hour, balance.value / weight.value as price
from dual.balance as balance
join source.weight as weight using (scenario, day)
order by scenario, year, day, hour
