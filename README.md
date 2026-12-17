<div align="center">

# Automatización de Avisos de Cobranza y Pólizas · NetPólizas

**RPA + extracción inteligente de documentos para un corredor de seguros**

Desarrollado para **ATHENA SERVICIOS ADMINISTRATIVOS E.I.R.L.** (Perú)

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![Playwright](https://img.shields.io/badge/Playwright-RPA-2EAD33?logo=playwright&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Web%20UI-009688?logo=fastapi&logoColor=white)
![Gmail API](https://img.shields.io/badge/Gmail%20API-OAuth2-EA4335?logo=gmail&logoColor=white)
![OCR](https://img.shields.io/badge/OCR-PaddleOCR%20%7C%20EasyOCR-6A5ACD)
![pandas](https://img.shields.io/badge/pandas-openpyxl-150458?logo=pandas&logoColor=white)

<br>

| Antes | Ahora | Ahorro |
|:---:|:---:|:---:|
| **~3 horas** para registrar ~20 avisos (y crear sus pólizas) a mano | **~1 hora** para el mismo lote, supervisando el proceso | **≈ 66 % menos tiempo** por lote |

</div>

---

## El problema

En el área de operaciones de un corredor de seguros, cada aseguradora (Rímac, Pacífico, MAPFRE, La Positiva, Protecta, Sanitas, Quálitas) envía **liquidaciones de comisiones** con decenas de avisos de cobranza. Cada aviso debía registrarse **manualmente** en la plataforma **NetPólizas**:

1. Leer la liquidación (PDF, texto o imagen) y copiar póliza, aviso, cliente, primas y comisión.
2. Buscar en el correo el PDF del aviso y de la póliza.
3. Revisar si el aviso **ya estaba registrado** para no duplicarlo.
4. Si la póliza **no existía**, crearla a mano: cliente, ramo, producto, vigencia, moneda, comisión…
5. Armar la **trama Excel** de primas y subirla, y adjuntar el PDF a cada aviso.

Un lote de ~20 avisos, que muchas veces exigía crear pólizas al mismo tiempo, tomaba **unas 3 horas** de trabajo repetitivo y propenso a errores de digitación.

## La solución

Diseñé y desarrollé una herramienta interna que **automatiza el flujo de punta a punta**: el usuario elige la aseguradora, pega o sube la liquidación, revisa una vista previa y presiona **Ejecutar**. El sistema se encarga del resto y muestra el avance en tiempo real.

<p align="center">
  <img src="docs/img/01-inicio.png" alt="Pantalla de inicio" width="88%">
</p>

| Pasos 1 y 2: compañía y entrada | Paso 3: vista previa antes de ejecutar |
|:---:|:---:|
| <img src="docs/img/02-entrada.png" alt="Elegir compañía y entrada" width="100%"> | <img src="docs/img/03-vista-previa.png" alt="Vista previa de registros" width="100%"> |

> Las capturas usan **datos ficticios**. Ningún dato real de clientes, pólizas ni credenciales forma parte de este repositorio.

---

## ¿Qué hace?

```mermaid
flowchart LR
    A[Liquidación<br/>TXT · PDF · Imagen] --> B[Extracción<br/>regex + OCR por aseguradora]
    B --> C[Vista previa<br/>validación y omitir filas]
    C --> D{¿Aviso ya<br/>registrado?}
    D -- Sí --> X[Se omite]
    D -- No --> E[Gmail API<br/>descarga PDF del aviso]
    E --> F{¿Existe la<br/>póliza?}
    F -- No --> G[Crea la póliza<br/>cliente · ramo · producto · vigencia]
    F -- Sí --> H
    G --> H[Genera trama Excel<br/>y la sube a NetPólizas]
    H --> I[Adjunta PDF al aviso]
    I --> J[Resumen e<br/>historial descargable]
```

**Funcionalidades principales**

- **7 aseguradoras y más de 15 tipos de producto** (SCTR, Vida Ley, EPS, Salud, SOAT, Vehicular, Potestativo, Plan Regular…), cada una con sus propias reglas de extracción.
- **3 formas de entrada:** texto/TXT pegado, **PDF de liquidación** o **imagen con OCR** (PaddleOCR / EasyOCR con normalización de errores típicos del OCR).
- **Descarga automática de PDFs desde Gmail** (Gmail API con OAuth2), con selectores por aseguradora que validan que el PDF corresponda al aviso correcto.
- **Detección de duplicados:** antes de cargar, revisa en NetPólizas si el aviso ya existe.
- **Creación automática de pólizas faltantes:** cliente (con búsqueda tolerante a "S.A.C.", "E.I.R.L.", etc.), ramo y producto según reglas por compañía, tipo de vigencia (anual, mensual o periódica) y verificación de fechas antes de guardar.
- **Generación de la trama Excel** sobre la plantilla oficial y carga masiva en NetPólizas, con **reintento** automático de pendientes.
- **Manejo de casos especiales:** notas de crédito y devoluciones (prima negativa), moneda soles/dólares, IGV, comisiones y recibos provisionales.
- **Interfaz web propia** (FastAPI + JS) con pasos guiados, vista previa editable, pausas para confirmar datos ambiguos, consola en vivo e **historial de Excel generados**.
- **Revisión cruzada PDF vs. liquidación** para detectar diferencias de montos o fechas antes de registrar.

---

## Arquitectura

Proyecto organizado por capas (≈ **23 000 líneas de Python** en 140+ módulos, más la interfaz web):

```text
app/
├── web/           # FastAPI: API, cola de trabajos, interfaz (HTML/CSS/JS)
├── application/   # Servicios de orquestación, historial, formateo de resultados
├── workflows/     # Un workflow por aseguradora/producto (lote completo)
├── automation/    # RPA con Playwright: login, búsqueda, avisos, pólizas, trama, PDFs
├── extractors/    # Lectura de liquidaciones y PDFs (pypdf, pdfplumber, regex)
├── ingestion/     # Fachada de entrada: texto, PDF, imagen + OCR y normalizadores
├── gmail/         # Gmail API: búsqueda, descarga y validación de adjuntos
├── excel/         # Generadores de la trama Excel por aseguradora (openpyxl)
├── models/        # Dataclasses de registros, PDFs y resultados
└── core/          # Utilidades: monedas, números, notas de crédito, logs, rutas
```

**Decisiones de diseño**

- **Registro de workflows** (`workflow_registry.py`): agregar una aseguradora nueva no toca a las demás.
- **Fachada de ingesta** con normalizadores por compañía: el mismo flujo acepta texto, PDF o imagen.
- **Ejecución en segundo plano** con un *job store* y consulta del avance desde la interfaz.
- **Credenciales fuera del código:** todo se lee desde variables de entorno (`.env`) y OAuth2 para Gmail.

## Tecnologías

| Área | Herramientas |
|---|---|
| Automatización (RPA) | Playwright (Chromium) |
| Backend / UI | FastAPI, Uvicorn, Jinja2, JavaScript, CSS |
| Documentos | pypdf, pdfplumber, pdf2image |
| OCR | PaddleOCR, EasyOCR, Pillow |
| Datos y Excel | pandas, openpyxl |
| Correo | Gmail API (google-api-python-client, OAuth2), IMAP |
| Otros | python-dotenv, loguru |

---

## Ejecución local

> El sistema opera sobre una plataforma privada (NetPólizas) y requiere una cuenta autorizada. Este repositorio se publica con fines de **portafolio**.

```powershell
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
pip install -r requirements_frontend.txt
playwright install chromium

copy .env.example .env   # completar con credenciales propias
python run_frontend.py   # http://127.0.0.1:8000
```

Variables necesarias (ver [`.env.example`](.env.example)): `NETPOLIZAS_URL`, `NETPOLIZAS_USER`, `NETPOLIZAS_PASSWORD`, `GMAIL_EMAIL`, `GMAIL_PASSWORD`, `IMAP_SERVER`, `IMAP_PORT`. Para Gmail API se usa un `credentials.json` propio de Google Cloud (no incluido).

## Confidencialidad

Esta versión pública fue **anonimizada**: se retiraron credenciales, tokens, archivos de clientes e historial interno, y los ejemplos en comentarios usan nombres y números ficticios. Solo se conservan los RUC públicos de las aseguradoras, necesarios para distinguir emisor y cliente.

---

<div align="center">

**Roberto Torres Casapia** · Desarrollo y automatización de procesos

[GitHub @RobertoTC04](https://github.com/RobertoTC04)

</div>
