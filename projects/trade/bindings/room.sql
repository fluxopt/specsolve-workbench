select one as origin, other as zone, mw * $grid as value from raw.line
union all
select other as origin, one as zone, back_mw * $grid as value from raw.line
