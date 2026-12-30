select one as origin, other as zone, 1 - loss as value from raw.line
union all
select other as origin, one as zone, 1 - loss as value from raw.line
