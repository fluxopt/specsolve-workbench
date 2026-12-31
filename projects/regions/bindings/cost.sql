select scenario, tech, coalesce(cost_per_mwh, gas_price) as value from raw.technology cross join raw.scenario
