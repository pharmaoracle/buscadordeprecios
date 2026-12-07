# Buscador de Precios Electro — CABA (CP 1425)

Herramienta en Python para relevar, normalizar, evaluar financieramente por **Valor Presente (VP)**, almacenar historial en SQLite y generar reportes multi-formato de **heladeras** y **lavasecarropas** en tiendas de Argentina con entrega en CABA (`CP 1425`).

## Cálculo de Valor Presente (VP)

Para comparar en igualdad de condiciones un precio contado/transferencia frente a planes en cuotas sin interés o con reintegros bancarios (con tope), todas las opciones se descuentan a Valor Presente usando una tasa mensual `r` (por defecto **`1.5%` mensual = `0.015`**):

- **Contado / Transferencia (`t = 0`)**:
  $$\text{VP}_{\text{contado}} = \text{Precio Contado} + \text{Envío} - \text{Reintegro Efectivo}$$
- **Plan en $N$ cuotas (1.ª cuota a 30 días)**:
  $$\text{VP}_{\text{cuotas}} = \left(\sum_{k=1}^{N} \frac{C}{(1 + r)^k}\right) + \text{Envío} - \text{Reintegro Efectivo}$$

Donde el reintegro efectivo respeta el tope máximo (`cap_ars`) cuando la promoción lo define (por ejemplo, MODO Galicia / Santander). La mejor opción de cada publicación es la de menor VP (`best_vp`).

## Detección histórica y falsos descuentos

Cada corrida se guarda de forma idempotente por `run_id` en SQLite (`data/history.db`). Antes de guardar, cada SKU canónico se compara contra corridas previas válidas y en stock:

- `sin_historial`: primera vez que se registra el SKU.
- `minimo_historico`: el VP actual iguala o perfora el mínimo histórico registrado.
- `en_rango`: dentro del `+10%` sobre el mínimo histórico.
- `posible_precio_inflado`: supera en más de `+10%` el mínimo histórico (alerta de falso descuento).

## Estructura del proyecto

```text
├── .agents/skills/buscar-electro/SKILL.md  # Skill operativa para investigación en vivo
├── config/
│   ├── stores.yaml                         # Catálogo de tiendas por lotes (CP 1425)
│   └── search_profiles.yaml                # Filtros técnicos, tasa default y marcas preferidas
├── src/buscador/
│   ├── models.py                           # Esquemas Pydantic (SearchRunInput, OfferRecord, EvaluatedOffer)
│   ├── validators.py                       # Validadores reutilizables (URLs HTTP/HTTPS, strings)
│   ├── config.py                           # Carga y validación de YAML
│   ├── normalizer.py                       # Normalización de SKU canónico y validación técnica
│   ├── finance.py                          # Motor de Valor Presente (VP) y reintegros con tope
│   ├── storage.py                          # Persistencia SQLite e historial de precios
│   ├── reporting.py                        # Exportador Excel, CSV, Markdown y HTML interactivo
│   ├── templates/report.html.j2            # Plantilla HTML autocontenida con filtros/ordenamiento JS
│   ├── cli.py                              # Subcomandos CLI (list-stores, process-run, show-history)
│   └── __main__.py                         # Punto de entrada `python -m buscador`
├── tests/                                  # Suite de tests unitarios y end-to-end
├── PLAYBOOK.md                             # Guía operativa de relevamiento en 2 fases
└── pyproject.toml                          # Configuración de pytest
```

## Comandos principales (PowerShell)

```powershell
# 1. Ejecutar toda la suite de tests
pytest -v

# 2. Listar catálogo de tiendas y lotes
$env:PYTHONPATH="src"; python -m buscador list-stores
$env:PYTHONPATH="src"; python -m buscador list-stores --category retail_electro --batch 1

# 3. Procesar una corrida (ej. fixture realista de heladeras)
$env:PYTHONPATH="src"; python -m buscador process-run tests/fixtures/sample_run_heladeras.json --db data/smoke_test.db --out reports/smoke_test

# 4. Consultar historial guardado en SQLite
$env:PYTHONPATH="src"; python -m buscador show-history --db data/smoke_test.db
$env:PYTHONPATH="src"; python -m buscador show-history --sku "SAMSUNG RT32K5930SL" --db data/smoke_test.db
```

Cada ejecución de `process-run` genera 4 archivos en el directorio de salida:
- `reporte.xlsx`: 4 hojas estilizadas (`Ranking_VP`, `Comparativa_Modelos`, `Detalle_Financiero`, `Revision_Manual_y_Descartados`) con formato ARS `#,##0` y links clicables.
- `reporte.csv`: ranking completo en `utf-8-sig` listo para abrir en Excel Windows.
- `reporte.md`: resumen ejecutivo con Top 10, links directos y revisión manual.
- `reporte.html`: reporte web interactivo autocontenido con búsqueda, filtros y ordenamiento por columna.
