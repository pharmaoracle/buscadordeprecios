# Playbook Operativo — Buscador de Precios Electro CABA

Este playbook documenta la operación completa de relevamiento, verificación y análisis financiero de electrodomésticos (`heladeras` y `lavasecarropas`) para entrega en **CABA (CP 1425)**.

## 1. Reglas de negocio y alcance

- **Categorías configuradas (`config/search_profiles.yaml`)**:
  - `heladeras`: capacidad nominal `300–340 L` con tolerancia `±10%` (`270–374 L`), **Inverter** y **No Frost** obligatorios.
  - `lavasecarropas`: capacidad nominal `11–13 kg` con tolerancia `±10%` (`9.9–14.3 kg`), **Inverter** obligatorio.
- **Marcas preferidas**: `LG`, `Samsung`, `Electrolux`, `Whirlpool`, `BGH`, `Drean`. Las publicaciones de otras marcas válidas técnicamente se conservan en el ranking etiquetadas como `"Otra marca"`.
- **Tiendas bancarias y billeteras**:
  - Solo se relevan tiendas bancarias de **Banco Galicia** (`tienda_galicia`) y **Banco Santander** (`tienda_santander`).
  - Se contemplan promociones y reintegros con **MODO**, **Galicia**, **Santander** y **Mercado Pago** (respetando topes `cap_ars`).
- **Política de Login / CAPTCHA / Bloqueos**:
  - Nunca evadir ni automatizar la resolución de CAPTCHAs, desafíos anti-bot o muros de autenticación.
  - Cuando una tienda requiera login (`requires_login: true`) o presente un bloqueo, se solicita al usuario autenticarse manualmente si desea incluirla o se registra la tienda en `manual_review_stores` dentro del JSON de corrida para que aparezca en los reportes.

## 2. Flujo de trabajo en 2 Fases + Procesamiento Final

### Preparación
Verificar los lotes disponibles en `config/stores.yaml`:
```powershell
$env:PYTHONPATH="src"; python -m buscador list-stores
```

### Fase 1 — Barrido en lotes paralelos (`runs/<run_id>_raw.json`)
1. Recorrer las tiendas habilitadas por `batch_id` (lotes de 4–6 tiendas en paralelo usando subagentes `browser` con modelo `flash`). Si una URL de categoría devuelve HTTP 404 o sin resultados, pasar inmediatamente al **buscador interno del sitio** (`"heladera inverter no frost"` / `"lavasecarropas inverter"`).
2. Consultar agregadores de apoyo (`historial_com_ar`, `baratometro`) y `mercado_libre` (priorizando tiendas oficiales) para descubrir modelos con buen precio base.
3. Registrar las publicaciones candidatas en `runs/<run_id>_raw.json` siguiendo estrictamente el esquema `SearchRunInput` (`src/buscador/models.py`): montos numéricos puros en ARS y `shipping.status` únicamente en `"free" | "confirmed" | "estimated" | "pending"`.

### Fase 2 — Verificación profunda del Top candidatos (`runs/<run_id>_verified.json`)
1. Correr un pre-ranking sobre el archivo crudo:
   ```powershell
   $env:PYTHONPATH="src"; python -m buscador process-run runs/<run_id>_raw.json --out reports/<run_id>_prelim
   ```
2. Tomar los **Top 5–10** candidatos válidos por VP y verificar en vivo en el sitio de cada tienda:
   - Stock real (`in_stock`).
   - Envío calculado para **CP `1425`** (`status: "free"` o `"confirmed"`).
   - **Modal obligatorio "Ver todos los medios de pago"**: nunca confiar en el titular genérico de cuotas del listado; cargar en `installment_plans` **únicamente** planes operables para **Banco Galicia (Visa/Mastercard), MODO, Mercado Pago o sin restricción bancaria** (las cuotas exclusivas de otros bancos como Patagonia, Nación, BBVA o Mi Carrefour Crédito se documentan solo en `notes`).
3. Actualizar los datos verificados en `runs/<run_id>_verified.json`.

### Fase 3 — Corrida definitiva y entrega
1. Ejecutar el pipeline definitivo guardando el historial en `data/history.db` y generando los 4 artefactos en `reports/<run_id>/`:
   ```powershell
   $env:PYTHONPATH="src"; python -m buscador process-run runs/<run_id>_verified.json --db data/history.db
   ```
2. Entregar al usuario el Top ranking y los enlaces directos a `reporte.xlsx` y `reporte.html` (además de `reporte.md` y `reporte.csv`).

## 3. Contrato JSON de entrada (`SearchRunInput`)

```json
{
  "run_id": "20261207-heladeras-01",
  "timestamp_iso": "2026-12-07T14:30:00Z",
  "category": "heladeras",
  "cp": "1425",
  "monthly_rate": 0.015,
  "offers": [
    {
      "store_id": "fravega",
      "store_name": "Frávega",
      "category": "heladeras",
      "brand": "Samsung",
      "model": "RT32K5930SL",
      "title": "Heladera No Frost Samsung RT32K5930SL/BG 321L Inverter",
      "url": "https://www.fravega.com/p/...",
      "capacity_value": 321.0,
      "capacity_unit": "L",
      "is_inverter": true,
      "is_no_frost": true,
      "in_stock": true,
      "list_price": 1399999.0,
      "cash_price": 1150000.0,
      "cash_promo": null,
      "installment_plans": [
        {
          "installments": 12,
          "installment_amount": 100000.0,
          "payment_method": "tarjeta_credito_galicia",
          "interest_free": true,
          "promo": {
            "label": "MODO Galicia 15%",
            "percent": 15.0,
            "cap_ars": 50000.0,
            "payment_method": "modo_galicia"
          }
        }
      ],
      "shipping": {
        "cost_ars": 0.0,
        "status": "free",
        "cp": "1425"
      },
      "verification_status": "verified"
    }
  ],
  "manual_review_stores": []
}
```
