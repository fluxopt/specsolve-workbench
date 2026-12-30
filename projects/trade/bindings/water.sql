select concat_ws(' ', zone, fuel, part) as plant, mw * water_hours as value from raw.plant where water_hours is not null
