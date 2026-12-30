select concat_ws(' ', zone, fuel, part) as plant, tonnes_per_mwh_heat / coalesce(efficiency, 1) as value from raw.plant join raw.fuel using (fuel)
