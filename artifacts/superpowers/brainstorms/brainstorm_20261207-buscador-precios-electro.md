# Buscador de Precios de Electrodomésticos en Tiempo Real (CABA)
**Task ID:** `20261207-buscador-precios-electro`

### Goal
Construir un sistema investigador en tiempo real (on-demand) para relevar, normalizar y comparar ofertas online de **heladeras** y **lavasecarropas** con envío a domicilio en CABA, integrando:
1. Un **catálogo exhaustivo de tiendas argentinas** (~25–30 tiendas entre retail, supermercados, tiendas oficiales de marcas, Mercado Libre y tiendas bancarias).
2. Un **flujo agéntico en 2 fases** usando el navegador integrado de Antigravity (sin scrapers frágiles que mantener) para recolectar precios en vivo y verificar stock, envío a CABA y cuotas/promociones reales.
3. Un **motor financiero y analítico en Python** que calcule el **Valor Presente (VP)** de cada opción descontando las cuotas al **1.5% mensual** (tasa configurable por plazo fijo, 1ra cuota a 30 días) más costo de envío y reintegros efectivos, guarde **historial local de precios** para detectar descuentos falsos/inflados y genere reportes comparativos (**Excel/CSV + Markdown/HTML**).

---

### Constraints
- **Productos y filtros técnicos**:
  - **Heladeras**: capacidad objetivo **300–340 L** (rango flexible ±10%: **270–374 L**), **Inverter obligatorio**, **No Frost obligatorio**, disposición de freezer indistinta (arriba o abajo).
  - **Lavasecarropas**: capacidad de lavado objetivo **11–13 kg** (rango flexible ±10%: **9.9–14.3 kg**, capacidad de secado indiferente), **Inverter obligatorio**.
  - **Marcas**: foco prioritario en **LG, Samsung, Electrolux, Whirlpool, BGH y Drean**; abierto a incluir otras marcas marcadas explícitamente aparte si presentan una oferta destacada que cumpla tecnología y capacidad.
- **Logística**:
  - Solo **envío a domicilio en CABA** (CP configurable, default genérico `1425`).
- **Medios de pago y promociones**:
  - **Operables por el usuario**: Transferencia/Efectivo (descuentos 1 pago), **Banco Galicia** (tarjetas **Visa y Mastercard**), **MODO** (vía Banco Galicia, contemplando cuotas y reintegros con tope), **Mercado Pago** (cuotas/saldo) y **Tienda Galicia**.
  - **Solo referencia**: otras tiendas bancarias (**Tienda BNA+, Provincia Compras, ICBC Mall**) se relevan únicamente como referencia de mercado y deben etiquetarse claramente para no mezclarse con el ranking accionable.
- **Modelo financiero**:
  - Tasa de descuento mensual configurable (default `r = 0.015` / `1.5%` mensual).
  - Primera cuota vencida a 30 días ($k = 1 \dots N$).
  - Fórmula de Valor Presente (VP):
    $$\text{VP}_{\text{cuotas}} = \sum_{k=1}^{N} \frac{C}{(1 + r)^k} + E - R_{\text{efectivo}}$$
    $$\text{VP}_{\text{contado}} = P_{\text{contado}} + E - R_{\text{efectivo}}$$
    donde $C$ es el valor de cada cuota, $N$ la cantidad de cuotas, $E$ el costo de envío a CABA (en $t=0$) y $R_{\text{efectivo}}$ el reintegro neto efectivo (respetando topes de promo, ej. MODO/Galicia).
  - Para cada publicación se evalúan todas las modalidades disponibles (contado/transferencia y planes de cuotas) y se destaca la de menor VP.
- **Arquitectura sin mantenimiento de scrapers**:
  - Recolección 100% agéntica vía navegador integrado (`browser` subagent) + búsqueda web de apoyo, sin parsers HTML específicos por tienda que se rompan ante cambios de UI.
  - Respeto estricto de barreras de acceso: nunca evadir CAPTCHAs, protecciones anti-bot ni pantallas de login; pausar para intervención del usuario o marcar como `requiere_verificacion_manual`.
- **Entorno y repositorio**:
  - Windows / Python local en `c:\Users\mario.palencia\OneDrive - Insud Pharma, S.L\Programas Python\Buscador de precios`.
  - Reportes exportables localmente en Excel (`.xlsx`), CSV, Markdown y HTML interactivo, respaldados por persistencia histórica local.

---

### Known Context
- **Estado actual del workspace**: directorio completamente vacío (proyecto greenfield). No existe código previo, dependencias ni archivos de configuración.
- **Universo inicial de tiendas identificadas para el catálogo maestro** (a profundizar y validar en la fase de implementación):
  - *Retail Electro & Hogar*: Frávega, Casa del Audio, Rodó, OnCity (ex Musimundo), Megatone, Cetrogar, Naldo, Pardo, Coppel, Hendel, Diggit, Start_, Easy, Sodimac.
  - *Supermercados / Hipermercados*: Carrefour, Coto Digital, Jumbo, Vea, Disco, Día, Más Online (ChangoMás).
  - *Tiendas Oficiales de Marcas*: Samsung Shop AR, LG Online Store, Whirlpool Store AR, Electrolux AR, BGH Store, Drean Store.
  - *Marketplaces*: Mercado Libre (solo Tiendas Oficiales o vendedores con reputación verde / MercadoLíder).
  - *Tiendas Bancarias (operables)*: Tienda Galicia.
  - *Tiendas Bancarias (solo referencia)*: Tienda BNA+, Provincia Compras, ICBC Mall.
  - *Agregadores de descubrimiento (apoyo Fase 1)*: Historial.com.ar, Baratómetro, Precialo.

---

### Risks & Mitigations
| Riesgo | Impacto | Mitigación |
| :--- | :--- | :--- |
| **Lentitud y consumo de contexto al navegar 25–30 tiendas en vivo** | Corridas largas (>15 min) o saturación de tokens. | **Estrategia en 2 fases + lotes en paralelo**: Fase 1 divide el catálogo en lotes de 4–6 tiendas en subagentes paralelos (usando `flash`) para recolectar candidatos; Fase 2 solo hace verificación profunda (carrito/envío/cuotas Galicia-MODO) sobre el Top 5–10 candidatos por VP. |
| **Bloqueos anti-bot, CAPTCHAs o login obligatorio** (ej. Tienda Galicia, Coto Digital) | Interrupción de la corrida o datos faltantes. | Nunca intentar evadirlos. Si la tienda exige login (ej. Tienda Galicia) se ofrece al usuario iniciar sesión en el navegador o se marca en el reporte como `requiere_verificacion_manual` sin detener el resto de las tiendas. |
| **Inconsistencia en nombres de modelos/SKU entre tiendas** | Dificultad para comparar el mismo producto "manzanas con manzanas" y cruzar historial. | Normalizador en Python basado en `(marca + código_modelo_alfanumérico)` (ej. `SAMSUNG RT32K5930SL`, `LG WD11VVC4S6`) con limpieza de sufijos comerciales y agrupación por SKU canónico + fallback por `(marca, categoría, capacidad)`. |
| **Promociones bancarias complejas (topes de reintegro MODO/Galicia, cuotas solo ciertos días)** | VP distorsionado si se asume un descuento sin tope o no vigente. | El esquema de datos separa `precio_lista`, `precio_contado_transferencia`, `planes_cuotas[]` (cuotas, valor_cuota, banco/medio) y `promo_reintegro` (`porcentaje`, `tope`, `condiciones`). El reporte muestra tanto el VP base como el VP con promo MODO/Galicia aclarando condiciones. |
| **Precios inflados antes de eventos ("falso descuento")** | Comprar creyendo que hay oferta cuando el precio fue subido previamente. | Base de datos histórica local (SQLite) que registra cada snapshot por `(tienda, sku_normalizado, fecha)`. El reporte calcula variación vs mínimo histórico y promedio histórico cuando existen corridas previas. |
| **Costo de envío oculto hasta el checkout** | Ranking inicial impreciso si el envío varía mucho (\$15.000 vs \$80.000 o gratis). | En Fase 1 se marca `envio_estimado` / `pendiente_confirmacion`; en Fase 2 se ingresa CP `1425` en el producto/carrito del Top candidatos para reemplazar con `envio_confirmado`. |

---

### Options (2–4)

#### Opción A — Sistema Agéntico en 2 Fases + Motor Analítico/Histórico en Python (Local)
- **Descripción**:
  - **Configuración declarativa** (`config/stores.yaml`, `config/search_profiles.yaml`): catálogo maestro de ~30 tiendas con URLs de búsqueda, tier, bandera operable/referencia y parámetros financieros (`tasa_mensual = 0.015`, `cp_caba = 1425`).
  - **Playbook / Skill operativa en el workspace**: define el protocolo exacto en 2 fases (Fase 1: barrido por lotes en paralelo con subagentes de navegador; Fase 2: verificación profunda de stock, envío CABA y cuotas Galicia/MODO del Top candidatos) para que el usuario solo diga *"busquemos heladeras"* o *"busquemos lavasecarropas"*.
  - **Motor Python local** (`src/`): validación de datos recolectados (JSON), cálculo exacto de VP, normalización de SKUs, persistencia histórica en **SQLite**, detección de falsos descuentos y generación automática de reportes (**Excel `.xlsx`, CSV, Markdown y HTML interactivo**).
- **Pros**: Cero scrapers que mantener (inmune a cambios de HTML/DOM), cálculos financieros 100% deterministas y auditables en Python (sin errores aritméticos de LLM), historial persistente en SQLite y reportes ricos listos para abrir.
- **Contras**: Cada corrida depende de ejecutar el agente en Antigravity (no corre sola por cron sin agente) y toma algunos minutos en navegador en vivo.
- **Complejidad**: Baja–Media.

#### Opción B — Sistema 100% Agéntico sin código Python (solo navegador + Markdown)
- **Descripción**: El agente navega las tiendas, hace los cálculos de VP en su contexto y escribe una tabla Markdown en un archivo por corrida.
- **Pros**: Implementación casi instantánea, cero código que mantener.
- **Contras**: Alto riesgo de errores de cálculo financiero en cuotas/topes, sin normalización consistente de SKUs, sin base histórica confiable para detectar precios inflados y sin exportación nativa a Excel/HTML interactivo.
- **Complejidad**: Muy baja.

#### Opción C — Híbrido Agente + Scrapers API/VTEX en Python
- **Descripción**: Construir conectores Python contra APIs públicas (VTEX, Mercado Libre) para las tiendas compatibles y usar navegador solo para el resto.
- **Pros**: Barrido más rápido (<30 segundos en tiendas VTEX).
- **Contras**: Requiere mantener conectores ante cambios de endpoints/tokens/Cloudflare; descartada por preferencia explícita del usuario de evitar mantenimiento de scrapers.
- **Complejidad**: Alta.

---

### Recommendation
Se recomienda **Opción A (Sistema Agéntico en 2 Fases + Motor Analítico/Histórico en Python)** porque alinea exactamente la preferencia de no mantener scrapers (100% navegación agéntica adaptable a cualquier UI) con la precisión matemática, trazabilidad histórica y calidad de reportes que requiere una compra de alto valor:
- **El agente hace lo que mejor sabe hacer**: navegar tiendas reales, interpretar banners de promociones de Galicia/MODO/Mercado Pago, cotizar envío a CABA y manejar excepciones de UI.
- **Python hace lo que mejor sabe hacer**: validar esquemas, calcular el Valor Presente exacto al 1.5% mensual (configurable), normalizar modelos entre tiendas, comparar contra el historial en SQLite para detectar descuentos inflados y exportar Excel/CSV/Markdown/HTML en segundos.

---

### Acceptance Criteria
1. **Catálogo maestro validado**: Existe `config/stores.yaml` con al menos **25 tiendas activas en Argentina con envío a CABA** (incluyendo las 12 mencionadas por el usuario, tiendas oficiales de las 6 marcas, Mercado Libre, Tienda Galicia y tiendas bancarias de referencia), cada una con URL de búsqueda/categoría, tier, categoría y bandera `operable` vs `solo_referencia`.
2. **Perfiles de búsqueda configurables**: Existe `config/search_profiles.yaml` definiendo los perfiles `heladeras` (300–340L ±10%, Inverter, No Frost) y `lavasecarropas` (11–13kg ±10%, Inverter), marcas prioritarias, CP CABA (`1425`) y tasa mensual por defecto (`0.015`).
3. **Motor financiero verificado por tests**: El módulo Python calcula correctamente el Valor Presente (VP) para:
   - Pago contado/transferencia en $t=0$ + envío.
   - Cuotas con 1ra cuota a 30 días ($k=1 \dots N$) descontadas a tasa configurable (default 1.5% mensual) + envío.
   - Reintegros con porcentaje y tope máximo (ej. MODO/Galicia).
   - Selección automática de la mejor modalidad de pago por oferta.
   - Todo cubierto por tests unitarios (`pytest`) que pasen al 100%.
4. **Normalización y detección histórica**: El sistema persiste cada corrida en una base **SQLite** local, normaliza SKUs/modelos para agrupar el mismo producto entre distintas tiendas y calcula la variación respecto al mínimo histórico registrado (marcando posibles precios inflados cuando hay corridas previas).
5. **Generación de reportes multi-formato**: A partir de un archivo de corrida (JSON), un comando CLI genera automáticamente:
   - Reporte **Excel (`.xlsx`)** con formato legible y pestañas separadas (Ranking Operable, Comparativa por Modelo, Referencia Otros Bancos, Historial).
   - Archivo **CSV** plano.
   - Resumen **Markdown** y **HTML interactivo** con links directos, desglose de VP, cuotas, envío y etiquetas de marca preferida / oferta externa / solo referencia.
6. **Playbook / Skill operativo listo para uso on-demand**: Existe una guía/skill operativa documentada en el proyecto que detalla el protocolo en 2 fases (barrido por lotes en paralelo + verificación profunda del Top candidatos + manejo de login/CAPTCHA + invocación del motor Python) y se valida con al menos una corrida end-to-end (o prueba con datos reales de muestra).
