---
trigger: always_on
description: Exige incluir fecha ISO (YYYY-MM-DD) y categoría en el nombre de todos los archivos de reportes generados en este proyecto.
---

# Regla de Nomenclatura de Reportes con Fecha

Todo reporte generado en este workspace (`.xlsx`, `.csv`, `.md`, `.html` o cualquier exportación futura) **DEBE** incluir explícitamente la categoría y la fecha en formato ISO `YYYY-MM-DD` en el nombre del archivo:

- Formato obligatorio: `reporte_<categoria>_<YYYY-MM-DD>.<ext>`
- Ejemplos:
  - `reporte_heladeras_2026-12-07.xlsx`
  - `reporte_heladeras_2026-12-07.html`
  - `reporte_lavasecarropas_2026-12-15.xlsx`

No generar reportes con nombres genéricos sin fecha (como `reporte.xlsx` o `reporte.html`), para que sigan siendo identificables al abrirlos o moverlos fuera de su carpeta de corrida.
