-- The hours of the year, in steps of as many as data/step.csv says.
select unnest(range(timestamp '2030-01-01', timestamp '2031-01-01', to_hours(hours))) as snapshot from raw.step order by snapshot
