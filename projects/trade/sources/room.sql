select scenario, one as origin, other as zone, mw * grid as value from raw.line cross join raw.scenario
union all
select scenario, other as origin, one as zone, back_mw * grid as value from raw.line cross join raw.scenario
