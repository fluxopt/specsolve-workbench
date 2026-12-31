-- The heat a MWh takes, at the price of the fuel and of the CO2 in it, and a little for the wear of any plant.
select
  scenario,
  concat_ws(' ', zone, fuel, part) as plant,
  (coalesce(price_per_mwh_heat, gas_price) + tonnes_per_mwh_heat * carbon_price) / coalesce(efficiency, 1) + 1 as value
from raw.plant
join raw.fuel using (fuel)
cross join raw.scenario
