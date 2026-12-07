---
name: buscar-electro
description: Orquesta la búsqueda en vivo de electrodomésticos (heladeras o lavasecarropas) en tiendas argentinas con envío a CABA (CP 1425), cálculo de Valor Presente (VP), historial SQLite y reportes multi-formato. Activar cuando el usuario pida buscar precios de heladeras o lavasecarropas.
---

# Buscador de Precios Electro — Protocolo Operativo en 2 Fases (CABA CP 1425)

Ejecuta este flujo cada vez que el usuario solicite buscar precios u ofertas de **heladeras** o **lavasecarropas** (por ejemplo: *"busquemos heladeras"*, *"busquemos lavasecarropas"*).

## Reglas de negocio y alcance

- **Perfiles técnicos (`config/search_profiles.yaml`)**:
  - `heladeras`: capacidad nominal `300–340 L` con tolerancia `±10%` (`270–374 L`), **Inverter** y **No Frost** obligatorios.
  - `lavasecarropas`: capacidad nominal `11–13 kg` con tolerancia `±10%` (`9.9–14.3 kg`), **Inverter** obligatorio.
- **Marcas preferidas**: `LG`, `Samsung`, `Electrolux`, `Whirlpool`, `BGH`, `Drean`. Las demás marcas técnicamente válidas se conservan en el ranking etiquetadas como `"Otra marca"`.
- **Envío y tasa financiera**:
  - Código postal por defecto: **`1425`** (CABA).
  - Tasa mensual por defecto para Valor Presente (VP): **`1.5%` (`0.015`)** (sobrescribible con `--rate`).
- **Tiendas bancarias y billeteras**:
  - Solo se relevan tiendas bancarias de **Banco Galicia** (`tienda_galicia`) y **Banco Santander** (`tienda_santander`).
  - Relevar promociones y reintegros vigentes con **Galicia**, **Santander**, **MODO** y **Mercado Pago**, capturando porcentaje y tope (`cap_ars`).
- **Política estricta de no evasión (CAPTCHA / Login / Anti-bot)**:
  - **NUNCA** resolver, evadir ni automatizar CAPTCHAs, desafíos anti-bot ni muros de autenticación/login (`tienda_galicia`, `tienda_santander`, `coto_digital`, etc.).
  - Si una tienda exige login o bloquea el acceso, pausar para solicitar al usuario que se autentique manualmente en el navegador si desea incluirla, o registrarla en `manual_review_stores` dentro del JSON de corrida para documentarla en los reportes sin detener la ejecución.

---

## Preparación

1. Inspeccionar el catálogo de tiendas habilitadas y los lotes configurados ejecutando:
   ```powershell
   $env:PYTHONPATH="src"; python -m buscador list-stores
   ```
   (o `python -m buscador list-stores` si el paquete está instalado en el entorno).
2. Revisar `config/stores.yaml` y `config/search_profiles.yaml` si se necesita verificar URLs de búsqueda, marcas preferidas o parámetros técnicos.
3. Definir un `run_id` único para la corrida (por ejemplo `YYYYMMDD-<categoria>-01`).

---

## Fase 1 — Barrido en lotes paralelos (`runs/<run_id>_raw.json`)

1. Agrupar las tiendas habilitadas de `config/stores.yaml` por `batch_id` (lotes de 4–6 tiendas).
2. Lanzar subagentes **`browser`** usando modelo **`flash`** en paralelo por lote para relevar listados de la categoría solicitada:
   - **Fallback ante 404 / listado vacío**: Si la URL de categoría de `config/stores.yaml` devuelve HTTP 404 o sin resultados, utilizar inmediatamente el **buscador interno del sitio** (ej. `"heladera inverter no frost"` o `"lavasecarropas inverter"`).
   - Extraer marca, modelo, título, URL del producto, capacidad (`L` o `kg`), flags `is_inverter` / `is_no_frost`, stock visible, precio de lista, precio contado/transferencia y planes de cuotas visibles (marcando en `notes` si el banco de las cuotas aún no fue verificado en modal).
   - **Contrato estricto de esquema (`SearchRunInput`)**:
     - Todos los precios y cuotas deben ser números puros en ARS (sin `$` ni separadores de miles).
     - `shipping.status` solo puede tomar uno de los 4 valores válidos: `"free"`, `"confirmed"`, `"estimated"` o `"pending"` (nunca `"available"` ni `"calculated"`).
   - Consultar también los agregadores de apoyo (`historial_com_ar`, `baratometro`) y `mercado_libre` (priorizando tiendas oficiales) para detectar modelos competitivos.
   - Cualquier tienda que presente login obligatorio, CAPTCHA o bloqueo se registra inmediatamente en `manual_review_stores` (sin intentar evadir el bloqueo).
3. Consolidar todas las publicaciones candidatas en `runs/<run_id>_raw.json` siguiendo el esquema Pydantic `SearchRunInput` (`src/buscador/models.py`).

---

## Fase 2 — Verificación en vivo de Top 5–10 candidatos (`runs/<run_id>_verified.json`)

1. Ejecutar un pre-ranking sobre el relevamiento crudo para identificar los mejores candidatos por Valor Presente (VP):
   ```powershell
   $env:PYTHONPATH="src"; python -m buscador process-run runs/<run_id>_raw.json --out reports/<run_id>_prelim
   ```
2. Tomar los **Top 5–10 candidatos válidos** por `best_vp` y verificarlos **en vivo** en cada ficha de producto mediante subagentes `browser` (`flash`):
   - Confirmar disponibilidad real (`in_stock: true/false`).
   - Ingresar el **CP `1425`** (CABA) en el calculador de envío o carrito para obtener el costo real (`shipping.cost_ars` y `shipping.status`: `"free"` o `"confirmed"`).
   - Verificar cuotas sin interés vigentes y promociones/reintegros activos de **Galicia**, **Santander**, **MODO** y **Mercado Pago** (incluyendo topes `cap_ars` y medio de pago exacto):
     - **OBLIGATORIO**: Abrir siempre el modal/detalle **"Ver todos los medios de pago"** (nunca confiar solo en el titular genérico "12 cuotas sin interés" del listado).
     - **Filtrado estricto de bancos**: Cargar en `installment_plans` **únicamente** los planes válidos para las tarjetas/medios del usuario (**Banco Galicia Visa/Mastercard**, **MODO**, **Mercado Pago**, o planes generales sin restricción bancaria). Si las cuotas sin interés son exclusivas de otro banco (ej. Banco Patagonia, Banco Nación, BBVA, Mi Carrefour Crédito), **NO** incluirlas en `installment_plans` operables; documentarlas solo en `notes`.
   - Respetar nuevamente la política estricta de no evasión ante CAPTCHAs/logins -> `manual_review_stores`.
3. Guardar el JSON depurado y verificado en `runs/<run_id>_verified.json`.

---

## Fase 2.5 — Consumo energético oficial incremental (`config/energy_specs.yaml`)

1. Detectar únicamente los SKUs válidos que aún no cuentan con consumo energético oficial registrado en `config/energy_specs.yaml`:
   ```powershell
   $env:PYTHONPATH="src"; python -m buscador missing-energy runs/<run_id>_verified.json
   ```
2. Si el comando reporta SKUs pendientes, investigar **solo esos modelos nuevos** una única vez mediante `search_web` y/o fichas oficiales del fabricante para obtener el dato exacto de la etiqueta energética (kWh/año o kWh/ciclo y clase energética — **sin** estimaciones de costo eléctrico en ARS).
3. Persistir cada modelo investigado en el catálogo YAML para reutilizarlo en corridas futuras:
   ```powershell
   $env:PYTHONPATH="src"; python -m buscador set-energy "<CANONICAL_SKU>" --kwh <valor> --unit "kWh/año" --energy-class "<clase>" --status verified --source "<fuente>" --notes "<detalle>"
   ```
   (Si la etiqueta oficial confirma clase energética pero no publica el valor numérico en kWh online, registrar `--status not_published` para no volver a investigarlo en corridas futuras).

---

## Fase 3 — Procesamiento final, historial SQLite y entrega

1. Ejecutar el pipeline definitivo contra la base histórica SQLite (`data/history.db`) para calcular el ranking final de VP, detectar alertas históricas (`minimo_historico`, `en_rango`, `posible_precio_inflado`) y generar los 4 reportes en `reports/<run_id>/`:
   ```powershell
   $env:PYTHONPATH="src"; python -m buscador process-run runs/<run_id>_verified.json --db data/history.db
   ```
   (Agregar `--rate <tasa>` si el usuario indicó una tasa mensual distinta a `0.015`).
2. Opcionalmente consultar evolución previa de un modelo específico:
   ```powershell
   $env:PYTHONPATH="src"; python -m buscador show-history --sku "<CANONICAL_SKU>" --db data/history.db
   ```
3. Presentar al usuario:
   - Resumen ejecutivo con el Top ranking por Valor Presente (VP), mejor medio de pago, consumo energético de etiqueta (`kWh`), envío a CP `1425`, alertas históricas y tiendas en `manual_review_stores`.
   - Enlaces directos a los archivos generados con fecha: `reports/<run_id>/reporte_<categoria>_<YYYY-MM-DD>.xlsx`, `.html`, `.md` y `.csv`.
