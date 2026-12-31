select scenario, bus, battery_mwh * storage as value from raw.region cross join raw.scenario
