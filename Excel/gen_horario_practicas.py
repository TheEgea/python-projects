# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea)
import math
from datetime import datetime, timedelta
from pathlib import Path

import openpyxl

# Función para calcular la fecha de inicio y fin de cada semana
def calcular_semanas(fecha_inicio, num_semanas, dias_semana):
    fechas_semanales = []
    for i in range(num_semanas):
        inicio_semana = fecha_inicio + timedelta(days=i*7)
        fin_semana = inicio_semana + timedelta(days=dias_semana - 1)
        fechas_semanales.append((inicio_semana, fin_semana))
    return fechas_semanales

# Configuración de los datos
fecha_inicio = datetime(2030, 1, 7)  # Fecha de inicio (valor de ejemplo)
total_horas = 110  # Total de horas de práctica (valor de ejemplo)

# Crear un nuevo libro de Excel
workbook = openpyxl.Workbook()

# Modelo de 4 días a la semana
horas_diarias_4d = 5  # Horas diarias de ejemplo para 4 días a la semana
dias_practica_4d = 4  # Días de práctica por semana
# Redondeo hacia arriba: la última semana puede ser parcial
num_semanas_4d = math.ceil(total_horas / (horas_diarias_4d * dias_practica_4d))
fechas_semanales_4d = calcular_semanas(fecha_inicio, num_semanas_4d, dias_practica_4d)

# Crear una hoja para el modelo de 4 días a la semana
sheet_4d = workbook.create_sheet("Prácticas_4d")

# Escribir encabezados para el modelo de 4 días a la semana
sheet_4d['A1'] = "Semana"
sheet_4d['B1'] = "Fecha de Inicio"
sheet_4d['C1'] = "Fecha de Fin"
sheet_4d['D1'] = "Total de Horas Acumuladas"

# Escribir datos para el modelo de 4 días a la semana
for i, (inicio, fin) in enumerate(fechas_semanales_4d, start=2):
    sheet_4d[f'A{i}'] = f"Semana {i-1}"
    sheet_4d[f'B{i}'] = inicio.strftime('%Y-%m-%d')
    sheet_4d[f'C{i}'] = fin.strftime('%Y-%m-%d')
    sheet_4d[f'D{i}'] = min((i-1)*horas_diarias_4d*dias_practica_4d, total_horas)

# Modelo de 5 días a la semana
horas_diarias_5d = 5  # Horas diarias de ejemplo para 5 días a la semana
dias_practica_5d = 5  # Días de práctica por semana
num_semanas_5d = math.ceil(total_horas / (horas_diarias_5d * dias_practica_5d))
fechas_semanales_5d = calcular_semanas(fecha_inicio, num_semanas_5d, dias_practica_5d)

# Crear una hoja para el modelo de 5 días a la semana
sheet_5d = workbook.create_sheet("Prácticas_5d")

# Escribir encabezados para el modelo de 5 días a la semana
sheet_5d['A1'] = "Semana"
sheet_5d['B1'] = "Fecha de Inicio"
sheet_5d['C1'] = "Fecha de Fin"
sheet_5d['D1'] = "Total de Horas Acumuladas"

# Escribir datos para el modelo de 5 días a la semana
for i, (inicio, fin) in enumerate(fechas_semanales_5d, start=2):
    sheet_5d[f'A{i}'] = f"Semana {i-1}"
    sheet_5d[f'B{i}'] = inicio.strftime('%Y-%m-%d')
    sheet_5d[f'C{i}'] = fin.strftime('%Y-%m-%d')
    sheet_5d[f'D{i}'] = min((i-1)*horas_diarias_5d*dias_practica_5d, total_horas)

# Quitar la hoja vacía que openpyxl crea por defecto y ensanchar columnas
del workbook["Sheet"]
for sheet in workbook:
    for columna, ancho in zip("ABCD", (12, 16, 16, 28)):
        sheet.column_dimensions[columna].width = ancho

# Guardar el libro junto al script, se ejecute desde donde se ejecute
workbook.save(filename=Path(__file__).with_name("practicas_4d_5d.xlsx"))

print("Archivo Excel generado exitosamente.")
