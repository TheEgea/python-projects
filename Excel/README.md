# Excel

Generates an internship schedule as an `.xlsx` file: it splits a total number of hours into
weeks, with one sheet for a 4-day week and another for a 5-day week. If the hours are not an
exact multiple, the last week is partial. Sheet names and headers are in Spanish.

## Run

From the repository root, inside a virtual environment:

```bash
python -m pip install -r Excel/requirements.txt
python Excel/gen_horario_practicas.py
```

It writes `practicas_4d_5d.xlsx` next to the script, overwriting the included sample.

The dates and hours are made-up example values. Edit them in the script: `fecha_inicio` (start date), `total_horas`,
`horas_diarias_4d` / `_5d`, `dias_practica_4d` / `_5d`.

## License

[GPL-3.0-only](../LICENSE).
