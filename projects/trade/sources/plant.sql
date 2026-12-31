select concat_ws(' ', zone, fuel, part) as plant from raw.plant join raw.zone using (zone) join raw.fuel using (fuel) order by zone.position, fuel.position, part
