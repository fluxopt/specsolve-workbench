-- Each line of the table is one in either direction.
select one as origin, other as zone from raw.line
union all
select other as origin, one as zone from raw.line
order by origin, zone
