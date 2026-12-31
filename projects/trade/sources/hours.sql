select unnest(range(timestamp '2030-01-01', timestamp '2031-01-01', to_hours(hours))) as snapshot, hours::double as value from raw.step
