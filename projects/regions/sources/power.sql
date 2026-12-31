select scenario, bus, battery_mw * storage as value from raw.region cross join raw.scenario
