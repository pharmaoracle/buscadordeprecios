# Plan de Implementación: Buscador de Precios de Electrodomésticos en Tiempo Real (CABA)
**Task ID:** `20261207-buscador-precios-electro`

## Goal
Implementar el sistema completo de investigación y análisis de precios de electrodomésticos en CABA (heladeras y lavasecarropas), compuesto por:
1. Catálogo declarativo de ~27 tiendas online con envío a CABA (incluyendo exclusivamente **Tienda Galicia** y **Tienda Santander** como tiendas bancarias) y perfiles de búsqueda configurables.
2. Motor analítico en Python (`src/buscador/`) con validación de esquemas, normalización de SKUs/modelos, cálculo exacto de **Valor Presente (VP)** descontando cuotas al **1.5% mensual** (configurable, 1ra cuota a 30 días + envío − reintegros con tope), historial local en **SQLite** para detectar falsos descuentos y generación de reportes multi-formato (**Excel `.xlsx`, CSV, Markdown y HTML interactivo**).
3. CLI ejecutable (`python -m buscador`) y **Skill/Playbook operativo** en el workspace para disparar la investigación agéntica en vivo en 2 fases con el navegador integrado cuando el usuario lo solicite.

## Assumptions
- Entorno local verificado: **Python 3.12.10** en Windows con `PyYAML 6.0.3`, `pydantic 2.13.4`, `openpyxl 3.1.5`, `Jinja2 3.1.6` y `pytest 9.1.1` ya instalados (sin requerir instalaciones externas para desarrollo ni tests).
- Workspace actualmente vacío (greenfield); no hay código previo ni blast radius sobre sistemas existentes (CodeGraph no aplica por ausencia de codebase previo).
- **Tiendas bancarias**: solo se incluyen **Tienda Galicia** y **Tienda Santander** (se excluyen BNA+, Provincia Compras, ICBC Mall y otros bancos según indicación del usuario).
- **Envío**: solo envío a domicilio en CABA con código postal configurable (`1425` por defecto), modelado como desembolso en $t=0$.
- **Filtros técnicos obligatorios**:
  - Heladeras: 300–340 L (±10% → 270–374 L), **Inverter obligatorio**, **No Frost obligatorio**.
  - Lavasecarropas: 11–13 kg de lavado (±10% → 9.9–14.3 kg), **Inverter obligatorio**.
  - Marcas prioritarias: LG, Samsung, Electrolux, Whirlpool, BGH, Drean (otras marcas permitidas si cumplen tecnología/capacidad, marcadas aparte).

## Plan

### Step 1: Scaffold del proyecto, catálogo de tiendas y perfiles de búsqueda
- **Files**:
  - `requirements.txt`
  - `config/stores.yaml`
  - `config/search_profiles.yaml`
  - `src/buscador/__init__.py`
  - `src/buscador/config.py`
  - `tests/test_config.py`
- **Change**:
  - Crear `requirements.txt` listando las dependencias core (`pyyaml`, `pydantic`, `openpyxl`, `jinja2`, `pytest`).
  - Crear `config/stores.yaml` con el catálogo maestro (~27 tiendas activas en CABA) estructurado por categoría (`retail_electro`, `supermercados`, `tiendas_oficiales`, `marketplace`, `tiendas_bancarias`, `agregadores_apoyo`), URLs base y de búsqueda para `heladeras` y `lavasecarropas`, lote de ejecución (`batch_id`), soporte de CP, `requires_login` y notas de promos (Galicia/Santander/MODO/Mercado Pago). En `tiendas_bancarias` incluir **exclusivamente** `tienda_galicia` y `tienda_santander`.
  - Crear `config/search_profiles.yaml` con perfiles `heladeras` y `lavasecarropas` (rangos nominales y tolerancia `±10%`, `require_inverter: true`, `require_no_frost` para heladeras, lista de 6 marcas preferidas, `default_cp: "1425"`, `default_monthly_rate: 0.015`).
  - Implementar en `src/buscador/config.py` los modelos Pydantic `StoreConfig`, `StoresCatalog`, `ProductProfile`, `SearchProfilesConfig` y funciones `load_stores_catalog(path)` y `load_search_profiles(path)` validando ausencia de IDs duplicados y presencia de categorías obligatorias.
  - Escribir tests unitarios en `tests/test_config.py` validando la carga real de `config/stores.yaml` y `config/search_profiles.yaml`, conteo mínimo de tiendas (≥25) y que las únicas tiendas bancarias sean Galicia y Santander.
- **Verify**:
  ```powershell
  $env:PYTHONPATH="src"; pytest tests/test_config.py -v
  ```

### Step 2: Esquemas de datos de ofertas y normalizador de productos/SKU
- **Files**:
  - `src/buscador/models.py`
  - `src/buscador/normalizer.py`
  - `tests/test_normalizer.py`
- **Change**:
  - Implementar en `src/buscador/models.py` los modelos Pydantic:
    - `CashbackPromo(label: str, percent: float, cap_ars: float | None, payment_method: str, conditions: str = "")`
    - `InstallmentPlan(installments: int, installment_amount: float, payment_method: str, interest_free: bool = True, promo: CashbackPromo | None = None)`
    - `ShippingInfo(cost_ars: float, status: Literal["confirmed", "estimated", "free", "pending"], cp: str = "1425")`
    - `OfferRecord` (tienda, categoría, marca, modelo, título, URL, capacidad L/kg, `is_inverter`, `is_no_frost`, `in_stock`, `list_price`, `cash_price`, `cash_promo`, `installment_plans`, `shipping`, `verification_status`, `notes`)
    - `SearchRunInput(run_id, timestamp_iso, category, cp, monthly_rate, offers, manual_review_stores)`
    - `EvaluatedOffer` (oferta + `canonical_sku`, `matches_filters`, `filter_reasons`, `is_preferred_brand`, `best_option_label`, `best_vp`, `cash_vp`, `best_installment_vp`, `savings_vs_cash_ars`, `savings_vs_cash_pct`, `option_breakdown`, `history_summary`).
  - Implementar en `src/buscador/normalizer.py`:
    - `normalize_sku(brand: str, model: str | None, title: str) -> str`: extrae y estandariza código alfanumérico de modelo (ej. `SAMSUNG RT32K5930SL`, `LG WD11VVC4S6`) removiendo sufijos comerciales/colores ruidosos; fallback determinista a `BRAND_CAPACITY_SLUG` si no hay código de modelo.
    - `validate_offer_filters(offer: OfferRecord, profile: ProductProfile) -> tuple[bool, list[str], bool]`: valida rango ±10% de litros/kg, obligatoriedad de Inverter (ambos) y No Frost (heladeras), y devuelve `(matches_filters, reasons, is_preferred_brand)`.
  - Escribir tests en `tests/test_normalizer.py` cubriendo extracción de SKU entre títulos heterogéneos de distintas tiendas, límites exactos ±10% (270L/374L, 9.9kg/14.3kg), rechazo de no-Inverter o no-NoFrost y marcado de marcas fuera del Top 6.
- **Verify**:
  ```powershell
  $env:PYTHONPATH="src"; pytest tests/test_normalizer.py -v
  ```

### Step 3: Motor financiero de Valor Presente (VP) y comparación de cuotas
- **Files**:
  - `src/buscador/finance.py`
  - `tests/test_finance.py`
- **Change**:
  - Implementar en `src/buscador/finance.py`:
    - `calculate_effective_cashback(base_amount: float, promo: CashbackPromo | None) -> float`: calcula `min(base_amount * percent / 100, cap_ars)` si hay tope, o `0.0` si `promo is None`.
    - `calculate_cash_vp(cash_price: float, shipping_cost: float = 0.0, promo: CashbackPromo | None = None) -> float`: $\text{VP} = P_{\text{contado}} + E - R_{\text{efectivo}}$.
    - `calculate_installments_vp(installments: int, installment_amount: float, monthly_rate: float = 0.015, shipping_cost: float = 0.0, promo: CashbackPromo | None = None) -> float`:
      $$\text{VP} = \sum_{k=1}^{N} \frac{C}{(1 + r)^k} + E - R_{\text{efectivo}}$$
      manejando el caso borde $r = 0$ sin división por cero y validando $N \ge 1, C > 0$.
    - `evaluate_offer_finances(offer: OfferRecord, monthly_rate: float) -> dict`: evalúa la opción contado/transferencia y todos los `installment_plans`, devuelve el desglose completo ordenado por VP ascendente, selecciona la mejor opción (`best_vp`, `best_option_label`) y calcula ahorro real vs contado.
  - Escribir tests exhaustivos en `tests/test_finance.py` verificando fórmulas matemáticas exactas (1, 3, 6, 12, 18 cuotas al 1.5% mensual), tasa 0%, tasa configurable (ej. 2.5%), reintegros MODO/Galicia con y sin tope, inclusión de envío y casos donde 12 cuotas sin interés ganan a 10% off transferencia (y viceversa).
- **Verify**:
  ```powershell
  $env:PYTHONPATH="src"; pytest tests/test_finance.py -v
  ```

### Step 4: Persistencia histórica en SQLite y detector de falsos descuentos
- **Files**:
  - `src/buscador/storage.py`
  - `tests/test_storage.py`
- **Change**:
  - Implementar en `src/buscador/storage.py` la clase `PriceHistoryStore(db_path: Path)`:
    - Inicialización automática de esquema SQLite (`runs` y `price_snapshots` indexado por `(canonical_sku, store_id, timestamp_iso)`).
    - `save_run(run_input: SearchRunInput, evaluated_offers: list[EvaluatedOffer]) -> None` (idempotente por `run_id`).
    - `get_sku_history(canonical_sku: str) -> list[dict]`: devuelve snapshots ordenados cronológicamente.
    - `analyze_price_trend(canonical_sku: str, current_vp: float, current_run_id: str | None = None) -> dict`: calcula `previous_runs_count`, `historical_min_vp`, `historical_avg_vp`, `delta_vs_min_pct` y etiqueta de alerta (`sin_historial`, `minimo_historico`, `en_rango`, `posible_precio_inflado` cuando supera el mínimo histórico en >10%).
  - Escribir tests en `tests/test_storage.py` usando `tmp_path` simulando 3 corridas sucesivas para el mismo SKU: bajada a mínimo histórico, precio estable y suba artificial (+18% marcada como `posible_precio_inflado`).
- **Verify**:
  ```powershell
  $env:PYTHONPATH="src"; pytest tests/test_storage.py -v
  ```

### Step 5: Generador de reportes multi-formato (Excel, CSV, Markdown y HTML interactivo)
- **Files**:
  - `src/buscador/reporting.py`
  - `src/buscador/templates/report.html.j2`
  - `tests/test_reporting.py`
- **Change**:
  - Implementar en `src/buscador/reporting.py` la función `generate_reports(run_input: SearchRunInput, evaluated_offers: list[EvaluatedOffer], output_dir: Path) -> dict[str, Path]` que crea:
    - `reporte.xlsx` (vía `openpyxl`) con 4 hojas formateadas (encabezados con estilo, formato moneda ARS, anchos autoajustados, hyperlinks clicables):
      1. `Ranking_VP` (ofertas válidas ordenadas por `best_vp` ascendente).
      2. `Comparativa_Modelos` (agrupado por `canonical_sku` mostrando mejor tienda vs segunda mejor y brecha de precio).
      3. `Detalle_Financiero` (todas las opciones de pago evaluadas por publicación).
      4. `Revision_Manual_y_Descartados` (tiendas con login/CAPTCHA y productos filtrados con motivo).
    - `reporte.csv` (UTF-8 con BOM para apertura directa en Excel Windows).
    - `reporte.md` (resumen ejecutivo con Top 10, links directos, mejor modalidad de pago, estado de envío e historial).
    - `reporte.html` (renderizado con `Jinja2` desde `report.html.j2`, autocontenido con filtros por marca/tienda/estado de envío y ordenamiento interactivo por columna en vanilla JS).
  - Escribir tests en `tests/test_reporting.py` verificando la creación de los 4 archivos, nombres de hojas y filas en `.xlsx`, columnas esperadas en `.csv`, presencia de links/VP en `.md` y HTML válido con datos embebidos.
- **Verify**:
  ```powershell
  $env:PYTHONPATH="src"; pytest tests/test_reporting.py -v
  ```

### Step 6: CLI pipeline (`python -m buscador`) y prueba end-to-end con fixture realista
- **Files**:
  - `src/buscador/cli.py`
  - `src/buscador/__main__.py`
  - `tests/fixtures/sample_run_heladeras.json`
  - `tests/test_cli.py`
- **Change**:
  - Implementar en `src/buscador/cli.py` (usando `argparse`) los subcomandos:
    - `list-stores [--category <cat>] [--batch <id>]`: imprime el catálogo de tiendas y los lotes para facilitar la orquestación agéntica.
    - `process-run <input_json> [--rate <float>] [--db <sqlite_path>] [--out <reports_dir>] [--profiles <yaml>]`: ejecuta el pipeline completo (carga JSON → valida contra `search_profiles.yaml` → normaliza SKUs → calcula VP → consulta/guarda historial SQLite → genera Excel/CSV/Markdown/HTML → imprime Top 5 y rutas de salida).
    - `show-history [--sku <sku>] [--db <sqlite_path>]`: muestra evolución histórica guardada en SQLite.
  - Crear `tests/fixtures/sample_run_heladeras.json` con ~8 ofertas realistas (mismo modelo en 2 tiendas, 12 cuotas sin interés vs descuento transferencia, promo MODO Galicia con tope, 1 producto no-Inverter descartado, 1 tienda marcada para revisión manual).
  - Escribir `tests/test_cli.py` ejecutando los 3 subcomandos vía `subprocess.run` y verificando código de salida `0` y artefactos generados.
- **Verify**:
  ```powershell
  $env:PYTHONPATH="src"; pytest tests/test_cli.py -v
  ```

### Step 7: Playbook y Skill operativa del workspace para investigación en vivo (2 Fases)
- **Files**:
  - `.agents/skills/buscar-electro/SKILL.md`
  - `PLAYBOOK.md`
  - `README.md`
- **Change**:
  - Crear `.agents/skills/buscar-electro/SKILL.md` definiendo el protocolo exacto cuando el usuario pida *"busquemos heladeras"* o *"busquemos lavasecarropas"*:
    - Lectura de `config/stores.yaml` y `config/search_profiles.yaml` (vía `python -m buscador list-stores`).
    - **Fase 1 (Barrido en lotes paralelos)**: despacho de subagentes `browser` (modelo `flash`) por lotes de 4–6 tiendas + apoyo de agregadores para recolectar candidatos y guardar JSON intermedio en `runs/<run_id>_raw.json`.
    - **Fase 2 (Verificación profunda del Top candidatos)**: pre-ranking con `python -m buscador process-run` y verificación en vivo de los Top 5–10 candidatos (stock real, CP CABA `1425` para costo de envío exacto, cuotas y reintegros vigentes de Galicia/Santander/MODO/Mercado Pago). Manejo explícito de login/CAPTCHA sin evadirlos (solicitar login al usuario o registrar en `manual_review_stores`).
    - **Fase 3 (Procesamiento final y entrega)**: corrida definitiva de `python -m buscador process-run` guardando historial en `data/history.db` y presentando al usuario el Top ranking + links clicables a `reporte.xlsx` y `reporte.html`.
  - Crear `PLAYBOOK.md` y `README.md` con guía rápida de uso, estructura del proyecto y comandos CLI.
  - Ejecutar la suite completa de tests y una corrida smoke del CLI sobre el fixture de ejemplo.
- **Verify**:
  ```powershell
  $env:PYTHONPATH="src"; pytest -v; python -m buscador list-stores; python -m buscador process-run tests/fixtures/sample_run_heladeras.json --db data/smoke_test.db --out reports/smoke_test
  ```

## Risks & mitigations
- **Bloqueos anti-bot, CAPTCHAs o login obligatorio en tiendas (ej. Tienda Galicia, Tienda Santander, Coto Digital)**: El playbook instruye explícitamente no evadir nunca protecciones; si se requiere autenticación o CAPTCHA, el subagente pausa para intervención del usuario o registra la tienda en `manual_review_stores` para que quede documentada en el reporte sin detener la corrida.
- **Discrepancias en formato de precios/cuotas extraídos del navegador**: El esquema Pydantic en `models.py` valida estrictamente tipos numéricos positivos y estructura antes de calcular VP, fallando rápido con mensajes claros si el JSON intermedio tiene un dato mal formateado.
- **Cambios en tasas de plazo fijo o código postal de mudanza**: Tanto la tasa mensual (`0.015`) como el CP (`1425`) están externalizados en `config/search_profiles.yaml` y sobrescribibles por flags CLI (`--rate`), permitiendo recalcular el ranking sobre corridas pasadas sin volver a navegar.
- **Falsos positivos/negativos en agrupación de SKUs**: `normalizer.py` combina extracción de código de modelo + marca con fallback determinista y se valida con tests sobre títulos reales típicos del retail argentino.

## Rollback plan
- Al ser un proyecto greenfield, cualquier paso fallido se revierte eliminando los archivos creados en ese paso (o vía `git checkout -- .` / `git clean -fd` una vez inicializado git).
- La base histórica `data/history.db` y la carpeta `reports/` se mantienen desacopladas del código fuente (`src/`, `config/`), por lo que un rollback de código no destruye datos históricos ni reportes previos.

## Recommended Execution Engine
1. **Recommended Command**: `/superpowers-execute-plan-lite`
2. **Rationale**: Este plan tiene 7 pasos bien acotados, modulares y con verificación automática por `pytest` en un proyecto greenfield. `/superpowers-execute-plan-lite` divide la ejecución en 2 lotes balanceados con auditoría independiente de calidad y cumplimiento de especificación en cada lote, ofreciendo el mejor equilibrio entre velocidad y rigor.
3. **Alternative**: `/superpowers-execute-plan` si prefieres una revisión aislada paso por paso (más lenta y costosa, útil solo si quisieras auditar cada módulo individualmente).
