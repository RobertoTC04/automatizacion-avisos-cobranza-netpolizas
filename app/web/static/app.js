// Nada elegido al entrar: primero la compañía, recién después la entrada.
let selectedCompany = null;
let selectedType = null;
let previewId = null;
let currentJobId = null;
let pendingManualPdfs = [];
let pendingLaPositivaBoletas = new Map();

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];
const alertBox = $('#alert');

function escapeHtml(value) {
  return String(value ?? '—')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#039;');
}

const TEXTO_TXT = 'Arrastra o selecciona un archivo TXT';

function showAlert(message) {
  alertBox.textContent = message;
  alertBox.classList.remove('hidden');
  setTimeout(() => alertBox.classList.add('hidden'), 7000);
}

function setStep(number) {
  $$('.step').forEach(step =>
    step.classList.toggle('active', Number(step.dataset.step) <= number)
  );
}

function resetInputForCompanyChange() {
  $('#textArea').value = '';
  $('#txtFile').value = '';
  $('#txtFileName').textContent = TEXTO_TXT;
  $('#imageFile').value = '';
  $('#fileName').textContent = 'Ningún archivo seleccionado';
  $('#pdfFile').value = '';
  $('#pdfFileName').textContent = 'Se leen sus registros sin copiar ni pegar';
  $('#avisosPdfFiles').value = '';
  $('#avisosPdfInfo').textContent = TEXTO_AVISOS_PDF_BASE;
  previewId = null;
  currentJobId = null;
  pendingManualPdfs = [];
  pendingLaPositivaBoletas = new Map();
  $('#previewSection').classList.add('hidden');
  $('#progressSection').classList.add('hidden');
  $('#previewHead').innerHTML = '';
  $('#previewBody').innerHTML = '';
  $('#recordCount').textContent = '0';
  setStep(1);
}

// Volver a hacer clic en la compañía elegida la quita y bloquea otra vez las entradas.
function quitarCompania() {
  resetInputForCompanyChange();
  $$('.company-card').forEach(item => item.classList.remove('selected'));
  selectedCompany = null;
  selectedType = null;
  $('.source-switch').classList.add('locked');
  $$('.source').forEach(item => item.classList.remove('active'));
  $$('[data-solo-company]').forEach(item => item.classList.add('hidden'));
  $$('.input-zone').forEach(zone => zone.classList.add('hidden'));
}

$$('.company-card').forEach(card => card.addEventListener('click', () => {
  const nextCompany = card.dataset.company;
  if (nextCompany === selectedCompany) {
    quitarCompania();
    return;
  }
  if (nextCompany !== selectedCompany) {
    resetInputForCompanyChange();
  }
  $$('.company-card').forEach(item => item.classList.remove('selected'));
  card.classList.add('selected');
  selectedCompany = nextCompany;
  $('.source-switch').classList.remove('locked');
  // Entradas propias de algunas compañías (ej. "PDF de avisos": Sanitas y Protecta).
  $$('[data-solo-company]').forEach(item => {
    const visible = item.dataset.soloCompany.split(' ').includes(selectedCompany);
    item.classList.toggle('hidden', !visible);
    if (!visible && item.classList.contains('active')) {
      item.classList.remove('active');
      selectedType = null;
      $$('.input-zone').forEach(zone => zone.classList.add('hidden'));
    }
  });
  if (selectedType === 'avisos_pdf') {
    TEXTO_AVISOS_PDF = `${AYUDA_AVISOS_PDF[selectedCompany] || ''} ${TEXTO_AVISOS_PDF_BASE}`.trim();
    $('#avisosPdfInfo').textContent = TEXTO_AVISOS_PDF;
  }
}));

$$('.source').forEach(button => button.addEventListener('click', () => {
  if (!selectedCompany) {
    showAlert('Selecciona una compañía primero');
    return;
  }
  $$('.source').forEach(item => item.classList.remove('active'));
  button.classList.add('active');
  selectedType = button.dataset.type;
  $('#textInput').classList.toggle('hidden', selectedType !== 'text');
  $('#imageInput').classList.toggle('hidden', selectedType !== 'image');
  $('#pdfInput').classList.toggle('hidden', selectedType !== 'pdf');
  $('#avisosPdfInput').classList.toggle('hidden', selectedType !== 'avisos_pdf');
  if (selectedType === 'avisos_pdf' && !$('#avisosPdfFiles').files.length) {
    TEXTO_AVISOS_PDF = `${AYUDA_AVISOS_PDF[selectedCompany] || ''} ${TEXTO_AVISOS_PDF_BASE}`.trim();
    $('#avisosPdfInfo').textContent = TEXTO_AVISOS_PDF;
  }
  setStep(2);
}));

const AYUDA_AVISOS_PDF = {
  qualitas: 'PDFs de los avisos (boletas/facturas) y de las pólizas, sueltos o en el .zip que descargas de Quálitas.',
  sanitas: 'Proformas SCTR, boletas o facturas de Potestativo / Plan Regular.',
  protecta: 'Avisos de cobranza SCTR (AC-SCTR).',
  pacifico: 'Avisos o facturas Pacífico (Seguros o EPS).',
  rimac: 'Avisos, boletas o facturas Rímac.',
  mapfre: 'Recibos MAPFRE (en Vida Ley eliges la compañía al ejecutar).',
};
const TEXTO_AVISOS_PDF_BASE = $('#avisosPdfInfo').textContent;
let TEXTO_AVISOS_PDF = TEXTO_AVISOS_PDF_BASE;

$('#avisosPdfFiles').addEventListener('change', event => {
  const archivos = [...event.target.files];
  $('#avisosPdfInfo').textContent = archivos.length
    ? `${archivos.length} PDF(s): ${archivos.map(file => file.name).join(', ')}`
    : TEXTO_AVISOS_PDF;
});

$('#imageFile').addEventListener('change', event => {
  $('#fileName').textContent =
    event.target.files[0]?.name || 'Ningún archivo seleccionado';
});

$('#pdfFile').addEventListener('change', event => {
  $('#pdfFileName').textContent =
    event.target.files[0]?.name || 'Se leen sus registros sin copiar ni pegar';
});

// Arrastrar y soltar archivos desde el Explorador de archivos.
// Al soltar, los archivos pasan al mismo campo que el clic, así que todo sigue igual.
function traeArchivos(event) {
  return [...(event.dataTransfer?.types || [])].includes('Files');
}

function permitirArrastrar(inputId, extensiones, zonaSelector = null) {
  const input = $(`#${inputId}`);
  const zona = zonaSelector ? $(zonaSelector) : input?.closest('.dropzone');
  if (!input || !zona) return;

  const aceptado = file => extensiones.some(ext => file.name.toLowerCase().endsWith(ext));

  zona.addEventListener('dragover', event => {
    if (!traeArchivos(event)) return;
    event.preventDefault();
    zona.classList.add('arrastrando');
  });
  zona.addEventListener('dragleave', event => {
    if (!zona.contains(event.relatedTarget)) zona.classList.remove('arrastrando');
  });
  zona.addEventListener('drop', event => {
    if (!traeArchivos(event)) return;
    event.preventDefault();
    zona.classList.remove('arrastrando');
    let archivos = [...event.dataTransfer.files].filter(aceptado);
    if (!archivos.length) {
      return showAlert(`Solo se aceptan archivos ${extensiones.join(', ')}`);
    }
    if (!input.multiple) archivos = archivos.slice(0, 1);
    const lista = new DataTransfer();
    archivos.forEach(file => lista.items.add(file));
    input.files = lista.files;
    input.dispatchEvent(new Event('change', { bubbles: true }));
  });
}

permitirArrastrar('pdfFile', ['.pdf']);
permitirArrastrar('avisosPdfFiles', ['.pdf', '.zip']);
permitirArrastrar('avisoPdfs', ['.pdf', '.zip']);
permitirArrastrar('imageFile', ['.png', '.jpg', '.jpeg']);
permitirArrastrar('txtFile', ['.txt'], '#textInput');

$('#txtFile').addEventListener('change', event => {
  $('#txtFileName').textContent = event.target.files[0]?.name || TEXTO_TXT;
});

// Si un archivo se suelta fuera de una caja, el navegador no lo abre.
['dragover', 'drop'].forEach(tipo => window.addEventListener(tipo, event => {
  if (traeArchivos(event)) event.preventDefault();
}));

function omittedIndexes() {
  return $$('#previewBody [data-omitir]:checked').map(input => Number(input.dataset.omitir));
}

function updateRecordCount() {
  const total = $$('#previewBody [data-omitir]').length;
  $('#recordCount').textContent = total - omittedIndexes().length;
}

$('#previewBody').addEventListener('change', event => {
  const check = event.target.closest('[data-omitir]');
  if (!check) return;
  check.closest('tr').classList.toggle('omitted', check.checked);
  updateRecordCount();
});

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    // Respaldo para navegadores sin acceso al portapapeles moderno.
    const area = document.createElement('textarea');
    area.value = text;
    area.style.position = 'fixed';
    area.style.opacity = '0';
    document.body.appendChild(area);
    area.select();
    document.execCommand('copy');
    area.remove();
  }
}

$('#previewBody').addEventListener('click', async event => {
  const cell = event.target.closest('.copy-cell');
  if (!cell) return;
  await copyText(decodeURIComponent(cell.dataset.copy));
  cell.classList.add('copied', 'ya-copiado');
  setTimeout(() => cell.classList.remove('copied'), 900);
});

function displayPreview(data) {
  prepararAvisoPdfs(data);
  const records = (data.records || []).map(record => {
    // Si la compañía trae el cliente dentro de "Concepto" ("1/1 EMPRESA DEMO SAC"),
    // se muestra como Cliente.
    if ((record.cliente === null || record.cliente === undefined || record.cliente === '') && record.concepto) {
      return { ...record, cliente: String(record.concepto).replace(/^\s*\d+\s*\/\s*\d+\s+/, '').trim() };
    }
    return record;
  });
  $('#recordCount').textContent = records.length;

  const keys = [...new Set(records.flatMap(record => Object.keys(record)))];
  // Mismo orden para todas las compañías: Póliza, Aviso, Cliente, montos,
  // fecha, ramo/producto y compañía. Lo propio de cada compañía va al final.
  const priority = [
    'poliza_certf',
    'aviso_original',
    'aviso_limpio',
    'cliente',
    'prima_neta',
    'comision',
    'monto_comision',
    'fecha_pago',
    'ramo',
    'producto',
    'compania',
    'tipo_documento',
    'es_nota_credito',
    'ruc'
  ];
  // El aviso que se usa en NetPolizas es el limpio ("LQ-7399031847" → "7399031847");
  // mostrar ambos es repetir el mismo dato.
  const hidden = keys.includes('aviso_limpio') ? ['aviso_original'] : [];
  // Datos internos que no sirven para revisar la liquidación.
  hidden.push('documento_legal', 'compania_ruc', 'it', 'prod', 'ram', 'importe_liquidacion');
  // El Concepto ya se muestra como Cliente ("1/1 EMPRESA DEMO SAC" → "EMPRESA DEMO SAC").
  if (records.length && records.every(record =>
    !record.concepto || (record.cliente && String(record.concepto).includes(record.cliente))
  )) hidden.push('concepto');
  // Solo las columnas que este PDF/texto trae: una columna vacía en todos no se muestra.
  const hasData = key => records.some(record => {
    const value = record[key];
    return value !== null && value !== undefined && String(value).trim() !== '';
  });
  const ordered = [
    ...priority.filter(key => keys.includes(key)),
    ...keys.filter(key => !priority.includes(key))
  ].filter(key => !hidden.includes(key) && hasData(key));
  // Una columna que repite exactamente a otra en todos los registros
  // (ej. "aviso original" = "aviso limpio") no se muestra dos veces.
  // Dos columnas vacías no cuentan como repetidas (ej. "Ramo" y "Producto" sin datos).
  // Los montos nunca se esconden: % comisión 10 e importe 10 son datos distintos.
  const numeric = ['prima_neta', 'comision', 'monto_comision', 'prima_total', 'fecha_pago'];
  const sameColumn = (a, b) =>
    !numeric.includes(a) && !numeric.includes(b) &&
    records.some(record => String(record[a] ?? '') !== '') &&
    records.every(record => String(record[a] ?? '') === String(record[b] ?? ''));
  const visibleKeys = ordered
    .filter((key, index) => !ordered.slice(0, index).some(prev => sameColumn(prev, key)))
    .slice(0, 12);

  const labels = {
    aviso_limpio: 'Aviso',
    aviso_original: 'Aviso',
    poliza_certf: 'Póliza',
    documento_legal: 'Doc. legal',
    tipo_documento: 'Tipo doc.',
    es_nota_credito: 'Nota de crédito',
    ruc: 'RUC',
    cliente: 'Cliente',
    prima_neta: 'Prima neta',
    comision: '% Comisión',
    monto_comision: 'Importe comisión',
    fecha_pago: 'Fecha pago',
    ramo: 'Ramo',
    producto: 'Producto',
    compania: 'Compañía',
    nombre_ramo: 'Nombre ramo',
    estado_recibo: 'Estado recibo',
  };
  // Pacífico con liquidación: cada aviso se puede registrar sin PDF (fechas a mano).
  const conSinPdf = data.company === 'pacifico' && data.input_type !== 'avisos_pdf';
  const monedaLiquidacion = data.moneda || records.find(record => record.moneda)?.moneda || '';
  $('#previewHead').innerHTML =
    `<tr><th>Omitir</th>${conSinPdf ? '<th>Sin PDF</th>' : ''}${visibleKeys.map(key =>
      `<th>${escapeHtml(labels[key] || key.replaceAll('_', ' '))}</th>`
    ).join('')}</tr>`;

  // "Omitir": para avisos que ya se registraron a mano; no se procesan.
  // Cada celda se copia con un clic.
  $('#previewBody').innerHTML = records.map((record, index) =>
    `<tr>
      <td><input type="checkbox" class="omit-check" data-omitir="${index}"
                 aria-label="Omitir este registro"></td>
      ${conSinPdf ? `<td><input type="checkbox" class="sin-pdf-preview-check" data-sin-pdf-index="${index}"
                 aria-label="Registrar este aviso sin PDF" ${esDevolucion(record) ? 'checked' : ''}></td>` : ''}
      ${visibleKeys.map(key => {
        const value = record[key];
        const copiable = value !== null && value !== undefined && String(value) !== '';
        return copiable
          ? `<td class="copy-cell" data-copy="${encodeURIComponent(String(value))}"
                 title="Clic para copiar">${escapeHtml(value)}</td>`
          : `<td>${escapeHtml(value)}</td>`;
      }).join('')}
    </tr>
    ${conSinPdf ? filaSinPdfPreview(record, index, visibleKeys.length + 2, monedaLiquidacion) : ''}`
  ).join('');
  if (conSinPdf) bindSinPdfPreview();
  updateRecordCount();

  $('#previewSection').classList.remove('hidden');
  $('#progressSection').classList.add('hidden');
  setStep(3);
}

// "Registrar sin PDF" (Pacífico): fila con las fechas que no trae la liquidación.
// La Trama siempre necesita vigencia y emisión, exista o no la póliza.
// Devolución (prima negativa): en Pacífico no trae PDF, así que "Sin PDF" ya viene marcado.
function esDevolucion(record) {
  return Number(record.prima_neta) < 0;
}

function filaSinPdfPreview(record, index, columnas, moneda) {
  const monedaFila = /US|\$|DOL/i.test(String(record.moneda || moneda || '')) ? 'US$' : 'S/.';
  const aviso = record.aviso_limpio || record.aviso_original || '';
  const devolucion = esDevolucion(record);
  return `<tr class="sin-pdf-preview ${devolucion ? '' : 'hidden'}" data-sin-pdf-fila="${index}" data-aviso="${escapeHtml(aviso)}">
    <td colspan="${columnas}">
      <div class="sin-pdf-preview-campos">
        <strong>${devolucion ? 'Devolución (sin PDF)' : 'Sin PDF'} · aviso ${escapeHtml(aviso)}</strong>
        <label class="sin-pdf-date">Vigencia inicio<input type="date" data-sp-inicio></label>
        <label class="sin-pdf-date">Vigencia fin<input type="date" data-sp-fin></label>
        <label class="sin-pdf-date">Emisión<input type="date" data-sp-emision></label>
        <label class="sin-pdf-date">Moneda
          <select data-sp-moneda>
            <option value="S/." ${monedaFila === 'S/.' ? 'selected' : ''}>S/.</option>
            <option value="US$" ${monedaFila === 'US$' ? 'selected' : ''}>US$</option>
          </select>
        </label>
        <label class="sin-pdf-date">DNI/RUC (opcional)<input type="text" inputmode="numeric" maxlength="11" data-sp-documento placeholder="Para buscar al cliente"></label>
      </div>
    </td>
  </tr>`;
}

function bindSinPdfPreview() {
  document.querySelectorAll('.sin-pdf-preview-check').forEach(check => check.addEventListener('change', () => {
    const fila = document.querySelector(`[data-sin-pdf-fila="${check.dataset.sinPdfIndex}"]`);
    fila.classList.toggle('hidden', !check.checked);
  }));
  // Emisión: por defecto la vigencia inicio (se puede cambiar).
  document.querySelectorAll('.sin-pdf-preview').forEach(fila => {
    const inicio = fila.querySelector('[data-sp-inicio]');
    const emision = fila.querySelector('[data-sp-emision]');
    inicio.addEventListener('change', () => {
      if (!emision.value || emision.dataset.auto === '1') {
        emision.value = inicio.value;
        emision.dataset.auto = '1';
      }
    });
    emision.addEventListener('input', () => { emision.dataset.auto = '0'; });
  });
}

function collectSinPdfPreview() {
  const omitidos = new Set(omittedIndexes().map(String));
  return [...document.querySelectorAll('.sin-pdf-preview-check')]
    .filter(check => check.checked && !omitidos.has(check.dataset.sinPdfIndex))
    .map(check => {
      const fila = document.querySelector(`[data-sin-pdf-fila="${check.dataset.sinPdfIndex}"]`);
      return {
        aviso: fila.dataset.aviso,
        vigencia_inicio: fila.querySelector('[data-sp-inicio]').value,
        vigencia_fin: fila.querySelector('[data-sp-fin]').value,
        fecha_emision: fila.querySelector('[data-sp-emision]').value,
        moneda: fila.querySelector('[data-sp-moneda]').value,
        documento: fila.querySelector('[data-sp-documento]').value.replace(/\D/g, ''),
      };
    });
}

$('#previewForm').addEventListener('submit', async event => {
  event.preventDefault();

  if (!selectedCompany) return showAlert('Selecciona una compañía primero');
  if (!selectedType) return showAlert('Selecciona la entrada: texto, imagen o PDF de liquidación');

  const button = $('#previewBtn');
  button.disabled = true;
  button.querySelector('span').textContent =
    selectedType === 'image' ? 'Procesando OCR...' : 'Analizando...';

  const form = new FormData();
  form.append('company', selectedCompany);
  form.append('input_type', selectedType);

  if (selectedType === 'text') {
    form.append('text', $('#textArea').value);
    const txt = $('#txtFile').files[0];
    if (txt) form.append('file', txt);
  } else if (selectedType === 'pdf') {
    const pdf = $('#pdfFile').files[0];
    if (pdf) form.append('file', pdf);
  } else if (selectedType === 'avisos_pdf') {
    [...$('#avisosPdfFiles').files].forEach(pdf => form.append('files', pdf));
  } else {
    const image = $('#imageFile').files[0];
    if (image) form.append('file', image);
  }

  try {
    const response = await fetch('/api/preview', {
      method: 'POST',
      body: form
    });
    const data = await response.json();

    if (!response.ok) {
      throw new Error(data.detail || 'No se pudo analizar la entrada');
    }

    previewId = data.preview_id;
    displayPreview(data);

    if (data.warnings?.length) {
      showAlert(data.warnings.join(' · '));
    }
  } catch (error) {
    showAlert(error.message);
  } finally {
    button.disabled = false;
    button.querySelector('span').textContent = 'Analizar entrada';
  }
});

function summaryCards(result) {
  const candidates = [
    ['total_detectados', 'Detectados'],
    ['total_con_pdf', 'Con PDF'],
    ['success_count', 'Exitosos'],
    ['fallidos_count', 'Fallidos'],
    ['pendientes_cliente_count', 'Requieren atención']
  ];

  return candidates.map(([key, label]) =>
    `<div class="result-card">
      <b>${escapeHtml(result?.[key] ?? 0)}</b>
      <span>${escapeHtml(label)}</span>
    </div>`
  ).join('');
}

function detailRow(label, value) {
  const copiable = value !== null && value !== undefined && String(value).trim() !== '' && value !== '—';
  return `<div class="detail-row">
    <span>${escapeHtml(label)}</span>
    <strong${copiable ? ` class="copy-value" data-copy="${encodeURIComponent(String(value))}" title="Clic para copiar"` : ''}>${escapeHtml(value)}</strong>
  </div>`;
}

// Resultados: un clic copia el dato y lo deja marcado (discreto) para saber qué ya se copió.
document.addEventListener('click', async event => {
  const dato = event.target.closest('.copy-value');
  if (!dato) return;
  await copyText(decodeURIComponent(dato.dataset.copy));
  dato.classList.add('ya-copiado');
});

function renderItems(items, type, company) {
  if (!items?.length) {
    return '<p class="empty-result">No hay registros en esta sección.</p>';
  }

  return items.map((item, index) => {
    const copyButton = item.whatsapp_text
      ? `<button class="copy-whatsapp"
           data-copy="${encodeURIComponent(item.whatsapp_text)}">
           Copiar para WhatsApp
         </button>`
      : '';

    const isLaPositivaSuccess = company === 'la_positiva' && type === 'success';
    const boletaKey = `${String(item.poliza || '').replace(/\D/g, '')}|${String(item.aviso || '').replace(/\D/g, '')}`;
    const boletaControl = isLaPositivaSuccess
      ? (item.boleta_subida
        ? `<div class="boleta-status success">${escapeHtml(item.boleta_mensaje || 'Boleta/factura subida correctamente. No es necesario volver a subirla.')}</div>`
        : `<div class="boleta-card-action">
            <label class="boleta-file-button">
              <input type="file" accept="application/pdf,.pdf" data-boleta-key="${escapeHtml(boletaKey)}" data-boleta-index="${index}">
              <span>Seleccionar boleta/factura</span>
            </label>
            <small class="boleta-file-name" data-boleta-name="${escapeHtml(boletaKey)}">${item.boleta_mensaje ? escapeHtml(item.boleta_mensaje) : 'Opcional · 1 PDF'}</small>
          </div>`)
      : '';

    return `<article class="result-item ${type}">
      <div class="result-item-head">
        <strong>${escapeHtml(item.cliente || 'Cliente sin nombre')}</strong>
        <span>${escapeHtml(item.estado || type)}</span>
      </div>
      <div class="detail-grid">
        ${detailRow('Póliza', item.poliza)}
        ${detailRow('Aviso', item.aviso)}
        ${detailRow('RUC / identificación', item.documento)}
        ${item.documento_legal ? detailRow('Documento Legal', item.documento_legal) : ''}
        ${item.es_nota_credito ? detailRow('Tipo', 'Nota de Crédito / Devolución') : ''}
        ${detailRow('Prima neta', item.prima)}
        ${detailRow('Fecha de pago', item.fecha_pago)}
        ${item.compania ? detailRow('Compañía', item.compania) : ''}
        ${item.ramo ? detailRow('Ramo', item.ramo) : ''}
        ${item.producto ? detailRow('Producto', item.producto) : ''}
        ${item.moneda ? detailRow('Moneda', item.moneda) : ''}
        ${detailRow('PDF', item.pdf_estado)}
        ${detailRow('Póliza creada', item.poliza_creada ? 'Sí' : 'No')}
      </div>
      ${item.mensaje
        ? `<p class="result-message">${mensajeConAlertas(item.mensaje)}</p>`
        : ''}
      ${item.accion_recomendada?.trim()
        ? `<p class="result-action"><b>Acción:</b>
           ${escapeHtml(item.accion_recomendada)}</p>`
        : ''}
      ${copyButton}
      ${boletaControl}
    </article>`;
  }).join('');
}

// En la tarjeta, el aviso de que el importe de comisión no se pudo corregir
// sale en rojo para que no pase desapercibido.
function mensajeConAlertas(mensaje) {
  return escapeHtml(mensaje).replace(
    /((?:Importe de comisión del aviso|No se pudo revisar el importe de comisión)[^]*?manualmente\.)/g,
    '<span class="nota-alerta">$1</span>',
  );
}

function renderExcelFiles(files, jobId) {
  if (!files?.length) {
    return '<p class="empty-result">No se encontró un Excel generado para esta ejecución.</p>';
  }

  return files.map((file, index) =>
    `<a class="excel-download"
        href="/api/jobs/${encodeURIComponent(jobId)}/excel/${index}">
      <span>Excel utilizado en Trama Primas</span>
      <strong>${escapeHtml(file.name)}</strong>
      <small>Descargar archivo</small>
    </a>`
  ).join('');
}

function hasMissingGmailPdf(result) {
  return (result?.fallidos || []).some(item =>
    String(item.estado || '').toUpperCase() === 'PDF_NO_ENCONTRADO_GMAIL'
  );
}

function manualPdfKey(file) {
  return `${file.name}:${file.size}:${file.lastModified}`;
}

function renderPendingManualPdfs() {
  const list = $('#manualPdfList');
  const submit = $('#manualPdfSubmit');
  const count = $('#manualPdfCount');
  if (!list || !submit || !count) return;

  count.textContent = String(pendingManualPdfs.length);
  updateManualSubmit();

  list.innerHTML = pendingManualPdfs.length
    ? pendingManualPdfs.map((file, index) => `
      <div class="manual-pdf-file">
        <span title="${escapeHtml(file.name)}">${escapeHtml(file.name)}</span>
        <small>${(file.size / 1024 / 1024).toFixed(2)} MB</small>
        <button type="button" data-remove-manual-pdf="${index}" aria-label="Quitar archivo">×</button>
      </div>
    `).join('')
    : '<p class="empty-result">Aún no seleccionaste PDFs.</p>';

  list.querySelectorAll('[data-remove-manual-pdf]').forEach(button => {
    button.addEventListener('click', () => {
      pendingManualPdfs.splice(Number(button.dataset.removeManualPdf), 1);
      renderPendingManualPdfs();
    });
  });
}

function stageManualPdfs(files) {
  const selected = [...files].filter(file =>
    file.type === 'application/pdf' || /\.(pdf|zip)$/i.test(file.name)
  );
  const byKey = new Map(pendingManualPdfs.map(file => [manualPdfKey(file), file]));
  selected.forEach(file => byKey.set(manualPdfKey(file), file));
  // Sin límite: se pueden subir todos los PDFs (o .zip) que falten.
  pendingManualPdfs = [...byKey.values()];
  renderPendingManualPdfs();
}

// ---- "No tiene PDF" (Pacífico): registrar con vigencia escrita a mano ------

function renderSinPdfRows(result) {
  const pendientes = (result.fallidos || []).filter(item =>
    String(item.estado || '').toUpperCase() === 'PDF_NO_ENCONTRADO_GMAIL'
  );
  if (!pendientes.length) return '';

  return `<div class="sin-pdf-list">
    <small>¿Alguno no tiene PDF? Márcalo y escribe su vigencia y emisión (si dejas la emisión vacía,
      se usa la vigencia inicio). El DNI/RUC es opcional: sirve para buscar al cliente.
      Los que no tengan PDF ni fechas se omiten y quedan pendientes.</small>
    ${pendientes.map(item => `
      <div class="sin-pdf-row" data-aviso="${escapeHtml(item.aviso || '')}">
        <div class="sin-pdf-info">
          <strong>Póliza ${escapeHtml(item.poliza || '—')}</strong>
          <span>Aviso ${escapeHtml(item.aviso || '—')} · ${escapeHtml(item.cliente || '')}</span>
        </div>
        <label class="sin-pdf-check"><input type="checkbox" data-sin-pdf-check> No tiene PDF</label>
        <label class="sin-pdf-date">Vigencia inicio<input type="date" data-sin-pdf-inicio disabled></label>
        <label class="sin-pdf-date">Vigencia fin<input type="date" data-sin-pdf-fin disabled></label>
        <label class="sin-pdf-date">Emisión<input type="date" data-sin-pdf-emision disabled></label>
        <label class="sin-pdf-date">Moneda
          <select data-sin-pdf-moneda disabled>
            <option value="S/.">S/.</option>
            <option value="US$">US$</option>
          </select>
        </label>
        <label class="sin-pdf-date">DNI/RUC<input type="text" inputmode="numeric" maxlength="11" data-sin-pdf-documento disabled placeholder="Opcional"></label>
      </div>
    `).join('')}
  </div>`;
}

function collectSinPdf() {
  return $$('.sin-pdf-row').filter(row => row.querySelector('[data-sin-pdf-check]').checked).map(row => ({
    aviso: row.dataset.aviso,
    vigencia_inicio: row.querySelector('[data-sin-pdf-inicio]').value,
    vigencia_fin: row.querySelector('[data-sin-pdf-fin]').value,
    fecha_emision: row.querySelector('[data-sin-pdf-emision]').value,
    moneda: row.querySelector('[data-sin-pdf-moneda]').value,
    documento: row.querySelector('[data-sin-pdf-documento]').value.replace(/\D/g, ''),
  }));
}

function updateManualSubmit() {
  const submit = $('#manualPdfSubmit');
  if (!submit) return;
  const sinPdf = collectSinPdf();
  const completos = sinPdf.filter(item => item.vigencia_inicio && item.vigencia_fin).length;
  const partes = [];
  if (pendingManualPdfs.length) {
    partes.push(`${pendingManualPdfs.length} PDF${pendingManualPdfs.length === 1 ? '' : 's'}`);
  }
  if (completos) partes.push(`${completos} sin PDF`);
  submit.disabled = !partes.length || completos !== sinPdf.length;
  submit.textContent = partes.length ? `Enviar ${partes.join(' + ')}` : 'Enviar PDFs';
}

function bindSinPdfRows() {
  $$('.sin-pdf-row').forEach(row => {
    const check = row.querySelector('[data-sin-pdf-check]');
    const campos = row.querySelectorAll(
      '[data-sin-pdf-inicio], [data-sin-pdf-fin], [data-sin-pdf-emision], [data-sin-pdf-moneda], [data-sin-pdf-documento]'
    );
    check.addEventListener('change', () => {
      campos.forEach(campo => { campo.disabled = !check.checked; });
      row.classList.toggle('active', check.checked);
      updateManualSubmit();
    });
    campos.forEach(campo => campo.addEventListener('input', updateManualSubmit));
  });
}

async function reintentarClientes(jobId) {
  const button = $('#reintentarClientes');
  if (button) {
    button.disabled = true;
    button.textContent = 'Enviando...';
  }
  try {
    const response = await fetch(`/api/jobs/${encodeURIComponent(jobId)}/reintentar-clientes`, { method: 'POST' });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'No se pudo reintentar');
    currentJobId = data.job_id;
    $('#progressTitle').textContent = 'Registrando avisos con clientes ya creados';
    $('#jobSteps').innerHTML = '';
    $('#jobLogs').textContent = '';
    mostrarPestanaJob('avance');
    $('.spinner').classList.remove('hidden');
    $('#progressSection').scrollIntoView({ behavior: 'smooth' });
    pollJob(data.job_id);
  } catch (error) {
    showAlert(error.message);
    if (button) {
      button.disabled = false;
      button.textContent = 'Ya están creados: registrar estos avisos';
    }
  }
}

async function uploadManualPdfs(jobId, files) {
  const sinPdf = collectSinPdf();
  if (!files.length && !sinPdf.length) return showAlert('Selecciona al menos un PDF o marca "No tiene PDF"');
  if (sinPdf.some(item => !item.vigencia_inicio || !item.vigencia_fin)) {
    return showAlert('Completa vigencia inicio y fin de los avisos marcados como "No tiene PDF"');
  }

  const form = new FormData();
  files.forEach(file => form.append('files', file, file.name));
  if (sinPdf.length) form.append('sin_pdf', JSON.stringify(sinPdf));

  const button = $('#manualPdfSubmit');
  button?.classList.add('loading');
  if (button) {
    button.disabled = true;
    button.textContent = 'Enviando...';
  }

  try {
    const response = await fetch(`/api/jobs/${encodeURIComponent(jobId)}/manual-pdfs`, {
      method: 'POST',
      body: form
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'No se pudieron procesar los PDFs');

    pendingManualPdfs = [];
    currentJobId = data.job_id;
    $('#progressTitle').textContent = 'Reintentando registros pendientes';
    $('#jobLogs').textContent =
      `Se enviaron ${files.length} PDF(s) y ${sinPdf.length} registro(s) sin PDF. Preparando reintento...`;
    $('.spinner').classList.remove('hidden');
    $('#progressSection').scrollIntoView({ behavior: 'smooth' });
    pollJob(data.job_id);
  } catch (error) {
    showAlert(error.message);
    button?.classList.remove('loading');
    renderPendingManualPdfs();
  }
}


function stageLaPositivaBoleta(file, item, key) {
  if (!file) return;
  if (!(file.type === 'application/pdf' || file.name.toLowerCase().endsWith('.pdf'))) {
    return showAlert('La boleta/factura debe ser un archivo PDF');
  }
  pendingLaPositivaBoletas.set(key, { file, item });
  const name = document.querySelector(`[data-boleta-name="${CSS.escape(key)}"]`);
  if (name) name.textContent = file.name;
  updateLaPositivaBoletaSubmit();
}

function updateLaPositivaBoletaSubmit() {
  const button = $('#laPositivaBoletasSubmit');
  const count = $('#laPositivaBoletasCount');
  if (count) count.textContent = String(pendingLaPositivaBoletas.size);
  if (!button) return;
  button.disabled = pendingLaPositivaBoletas.size === 0;
  button.textContent = pendingLaPositivaBoletas.size
    ? `Validar y subir ${pendingLaPositivaBoletas.size} comprobante${pendingLaPositivaBoletas.size === 1 ? '' : 's'}`
    : 'Validar y subir comprobantes';
}

async function uploadLaPositivaBoletas(jobId) {
  if (!pendingLaPositivaBoletas.size) {
    return showAlert('Selecciona al menos una boleta/factura en un registro exitoso');
  }

  const entries = [...pendingLaPositivaBoletas.values()];
  const form = new FormData();
  const targets = [];
  entries.forEach(({ file, item }) => {
    form.append('files', file, file.name);
    targets.push({
      poliza: item.poliza,
      aviso: item.aviso,
      compania: item.compania,
      ramo: item.ramo,
      producto: item.producto,
      cliente: item.cliente
    });
  });
  form.append('targets', JSON.stringify(targets));

  const button = $('#laPositivaBoletasSubmit');
  button?.classList.add('loading');
  if (button) {
    button.disabled = true;
    button.textContent = 'Validando comprobantes...';
  }

  try {
    const response = await fetch(`/api/jobs/${encodeURIComponent(jobId)}/la-positiva-boletas`, {
      method: 'POST',
      body: form
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'No se pudieron procesar las boletas/facturas');

    pendingLaPositivaBoletas = new Map();
    currentJobId = data.job_id;
    $('#progressTitle').textContent = 'Validando y subiendo boletas/facturas';
    $('#jobLogs').textContent = 'Comprobantes enviados. Validando BOLETA/FACTURA, POLIZA y N° CUPON...';
    $('.spinner').classList.remove('hidden');
    $('#progressSection').scrollIntoView({ behavior: 'smooth' });
    pollJob(data.job_id);
  } catch (error) {
    showAlert(error.message);
    button?.classList.remove('loading');
    updateLaPositivaBoletaSubmit();
  }
}

function renderDetailedResults(result, jobId) {
  const container = $('#detailedResults');
  pendingLaPositivaBoletas = new Map();

  container.innerHTML = `
    <section class="result-section">
      <div class="result-section-title">
        <h3>Subidos exitosamente</h3>
        <b>${result.exitosos?.length || 0}</b>
      </div>
      ${renderItems(result.exitosos, 'success', result.company)}
    </section>

    <section class="result-section">
      <div class="result-section-title">
        <h3>Fallidos</h3>
        <b>${result.fallidos?.length || 0}</b>
      </div>
      ${renderItems(result.fallidos, 'failure', result.company)}
    </section>

    <section class="result-section">
      <div class="result-section-title">
        <h3>Requiere atención</h3>
        <b>${result.requiere_atencion?.length || 0}</b>
      </div>
      ${renderItems(result.requiere_atencion, 'attention', result.company)}
      ${(result.requiere_atencion || []).some(item => String(item.estado || '').toUpperCase() === 'CLIENTE_NO_EXISTE') ? `
        <div class="reintento-clientes">
          <small>¿Ya crearon los clientes? Se registran solo estos avisos, sin volver a revisar los demás ni buscar en Gmail.</small>
          <button id="reintentarClientes" class="manual-pdf-submit" type="button">Ya están creados: registrar estos avisos</button>
        </div>` : ''}
    </section>

    <section class="result-section">
      <div class="result-section-title">
        <h3>Archivos Excel</h3>
        <b>${result.excel_files?.length || 0}</b>
      </div>
      <div class="excel-list">
        ${renderExcelFiles(result.excel_files, jobId)}
      </div>
    </section>


    ${result.company === 'la_positiva' && (result.exitosos?.length || 0) > 0 ? `
      <section class="la-positiva-boleta-panel">
        <div>
          <strong>Boletas / facturas electrónicas · La Positiva</strong>
          <small>Opcional. Selecciona 1 PDF desde cada registro exitoso; se validará BOLETA/FACTURA, POLIZA y N° CUPON antes de subir.</small>
        </div>
        <div class="la-positiva-boleta-actions">
          <span><b id="laPositivaBoletasCount">0</b> seleccionados</span>
          <button id="laPositivaBoletasSubmit" class="manual-pdf-submit" type="button" disabled>Validar y subir comprobantes</button>
        </div>
      </section>
    ` : ''}

    ${hasMissingGmailPdf(result) ? `
      <section class="manual-pdf-recovery">
        <div class="manual-pdf-header">
          <div>
            <strong>Subir PDFs no encontrados</strong>
            <small>Selecciona todos los PDFs que necesites (sueltos o en .zip); cada uno se une con su aviso.</small>
          </div>
          <b><span id="manualPdfCount">0</span> PDF(s)</b>
        </div>
        <div id="manualPdfList" class="manual-pdf-list">
          <p class="empty-result">Aún no seleccionaste PDFs.</p>
        </div>
        ${result.company === 'pacifico' ? renderSinPdfRows(result) : ''}
        <div class="manual-pdf-actions">
          <label class="manual-pdf-button">
            <input id="manualPdfInput" type="file" accept="application/pdf,.pdf,.zip" multiple>
            <span>Seleccionar PDFs</span>
          </label>
          <button id="manualPdfSubmit" class="manual-pdf-submit" type="button" disabled>Enviar PDFs</button>
        </div>
      </section>
    ` : ''}
  `;

  container.classList.remove('hidden');

  $('#reintentarClientes')?.addEventListener('click', () => reintentarClientes(jobId));
  container.querySelectorAll('.copy-whatsapp').forEach(button => {
    button.addEventListener('click', async () => {
      const text = decodeURIComponent(button.dataset.copy);
      await navigator.clipboard.writeText(text);
      const previous = button.textContent;
      button.textContent = 'Copiado';
      button.classList.add('ya-copiado');
      setTimeout(() => button.textContent = `${previous.trim()} ✓`, 1800);
    });
  });


  if (result.company === 'la_positiva') {
    container.querySelectorAll('[data-boleta-key]').forEach(input => {
      input.addEventListener('change', event => {
        const index = Number(input.dataset.boletaIndex);
        const item = result.exitosos?.[index];
        const key = input.dataset.boletaKey;
        stageLaPositivaBoleta(event.target.files?.[0], item, key);
        event.target.value = '';
      });
    });
    $('#laPositivaBoletasSubmit')?.addEventListener('click', () => {
      uploadLaPositivaBoletas(jobId);
    });
    updateLaPositivaBoletaSubmit();
  }

  pendingManualPdfs = [];
  $('#manualPdfInput')?.addEventListener('change', event => {
    stageManualPdfs(event.target.files);
    event.target.value = '';
  });
  permitirArrastrar('manualPdfInput', ['.pdf', '.zip'], '.manual-pdf-recovery');
  $('#manualPdfSubmit')?.addEventListener('click', () => {
    uploadManualPdfs(jobId, [...pendingManualPdfs]);
  });
  bindSinPdfRows();
  updateManualSubmit();
}

let confirmKey = null;

function renderConfirmacion(jobId, pregunta) {
  const panel = $('#confirmPanel');
  if (!pregunta) {
    confirmKey = null;
    panel.classList.add('hidden');
    panel.innerHTML = '';
    return;
  }
  // Se dibuja una sola vez por pregunta para no borrar lo que el usuario eligió.
  const key = `${jobId}:${JSON.stringify(pregunta.items || [])}`;
  if (key === confirmKey) return;
  confirmKey = key;

  const opciones = (lista, actual) => (lista || []).map(valor =>
    `<option value="${escapeHtml(valor)}" ${valor === actual ? 'selected' : ''}>${escapeHtml(valor)}</option>`
  ).join('');
  const mensajes = (pregunta.mensajes || []).map(m =>
    `<p class="confirm-warning">${escapeHtml(m)}</p>`
  ).join('');

  // "elegir: ramo": póliza nueva sin ramo conocido; el producto se pide después.
  const eligeRamo = pregunta.elegir === 'ramo';
  const filas = (pregunta.items || []).map(item => `
    <tr data-aviso="${escapeHtml(item.aviso)}">
      <td>${escapeHtml(item.poliza || '—')}</td>
      <td>${escapeHtml(item.aviso)}</td>
      <td>${escapeHtml(item.cliente || '—')}</td>
      <td>
        <select data-campo="compania">
          ${item.compania ? '' : '<option value="">Elige la compañía</option>'}
          ${opciones(pregunta.opciones_compania, item.compania)}
        </select>
        <small class="confirm-origin">${escapeHtml(item.compania_origen || '')}</small>
      </td>
      <td>${eligeRamo ? `
        <select data-campo="ramo">
          <option value="">Elige el ramo</option>
          ${opciones(pregunta.opciones_ramo, null)}
        </select>` : escapeHtml(item.ramo || '')}</td>
      <td>${eligeRamo ? '<small class="confirm-origin">Se elige después del ramo</small>' : `
        <select data-campo="producto">
          ${item.producto ? '' : '<option value="">Elige el producto</option>'}
          ${opciones(pregunta.opciones_producto, item.producto)}
        </select>
        <small class="confirm-origin">${item.producto_en_pdf ? 'Según el PDF' : 'Sugerido'}</small>`}
      </td>
    </tr>`).join('');

  panel.innerHTML = `
    <div class="confirm-head">
      <strong>${escapeHtml(pregunta.titulo || 'Confirma los datos')}</strong>
      <p>${escapeHtml(pregunta.descripcion || '')}</p>
      ${mensajes}
    </div>
    <div class="table-shell">
      <table>
        <thead><tr>
          <th>Póliza</th><th>Aviso</th><th>Cliente</th>
          <th>Compañía</th><th>Ramo</th><th>Producto</th>
        </tr></thead>
        <tbody>${filas}</tbody>
      </table>
    </div>
    <button type="button" id="confirmSubmit" class="primary-button compact">
      <span>Confirmar y registrar</span><b>✓</b>
    </button>`;
  panel.classList.remove('hidden');
  panel.scrollIntoView({ behavior: 'smooth', block: 'center' });

  $('#confirmSubmit').addEventListener('click', async () => {
    const items = {};
    for (const fila of panel.querySelectorAll('tbody tr')) {
      const compania = fila.querySelector('[data-campo="compania"]').value;
      if (!compania) {
        return showAlert(`Elige la compañía del aviso ${fila.dataset.aviso}`);
      }
      if (eligeRamo) {
        const ramo = fila.querySelector('[data-campo="ramo"]').value;
        if (!ramo) {
          return showAlert(`Elige el ramo del aviso ${fila.dataset.aviso}`);
        }
        items[fila.dataset.aviso] = { compania, ramo };
        continue;
      }
      const producto = fila.querySelector('[data-campo="producto"]').value;
      if (!producto) {
        return showAlert(`Elige el producto del aviso ${fila.dataset.aviso}`);
      }
      items[fila.dataset.aviso] = { compania, producto };
    }
    const boton = $('#confirmSubmit');
    boton.disabled = true;
    const form = new FormData();
    form.append('respuesta', JSON.stringify({ items }));
    try {
      const response = await fetch(`/api/jobs/${encodeURIComponent(jobId)}/confirmacion`, {
        method: 'POST',
        body: form
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || 'No se pudo confirmar');
      panel.classList.add('hidden');
    } catch (error) {
      boton.disabled = false;
      showAlert(error.message);
    }
  });
}

// Avance simple: cada línea técnica conocida se traduce a un paso que se entiende.
// El registro completo queda en "Ver detalle técnico".
const PASOS_AMIGABLES = [
  [/Iniciando Playwright/i, () => 'Abriendo el navegador'],
  [/Iniciando sesión en NetP/i, () => 'Entrando a NetPolizas'],
  [/\[(\d+)\/(\d+)\] Verificando si el aviso .*?(\S+) ya está registrado/i,
    m => `Aviso ${m[1]} de ${m[2]}: revisando si ${m[3]} ya está registrado`],
  [/Aviso .*?(\S+) ya registrado en NetPolizas/i, m => `El aviso ${m[1]} ya estaba registrado: se omite`],
  [/Todos los avisos .* ya estaban registrados/i, () => 'Todos los avisos ya estaban registrados'],
  [/\[(\d+)\/(\d+)\] Descargando PDF[^:]*:\s*(\S+)/i,
    m => `Aviso ${m[1]} de ${m[2]}: buscando el PDF de ${m[3]} en Gmail`],
  [/Excel masivo generado/i, () => 'Trama de primas preparada'],
  [/Subiendo Excel de Trama Primas/i, () => 'Subiendo la Trama de primas a NetPolizas'],
  [/\[(\d+)\/(\d+)\] Validando aviso[^:]*:\s*(\S+)/i,
    m => `Aviso ${m[1]} de ${m[2]}: trabajando ${m[3]}`],
  [/Buscando cliente por documento\/nombre:\s*(.+)/i, m => `Buscando el cliente ${m[1]}`],
  [/Creando póliza[^:]*:\s*(\S+)/i, m => `Creando la póliza ${m[1]}`],
  [/Póliza .*guardada correctamente:\s*(\S+)/i, m => `Póliza ${m[1]} creada`],
  [/PDF subido correctamente/i, () => 'PDF del aviso subido'],
  [/Buscando en Factura Comisiones/i, () => 'Revisando la factura de comisiones'],
  [/Navegador cerrado/i, () => 'Navegador cerrado'],
];

function pasoDeLinea(linea) {
  const partes = linea.split(' - ');
  const mensaje = partes.length > 1 ? partes.slice(1).join(' - ') : linea;
  if (mensaje.includes('[PERF]')) return null;
  for (const [patron, texto] of PASOS_AMIGABLES) {
    const match = mensaje.match(patron);
    if (match) return { texto: texto(match), tipo: 'ok' };
  }
  // Avisos y errores del flujo (no los reintentos internos del navegador).
  if (/\|\s*(ERROR|CRITICAL)\s*\|/.test(linea)) return { texto: mensaje.split('\n')[0], tipo: 'error' };
  if (/\|\s*WARNING\s*\|\s*app\.(workflows|application)\./.test(linea)) {
    return { texto: mensaje.split('\n')[0], tipo: 'aviso' };
  }
  return null;
}

// Pestañas del proceso: Avance (pasos simples) y Consola (registro técnico).
// Las dos se llenan en cada actualización; solo cambia cuál se ve.
function mostrarPestanaJob(nombre) {
  document.querySelectorAll('[data-job-tab]').forEach(tab => {
    const activa = tab.dataset.jobTab === nombre;
    tab.classList.toggle('active', activa);
    tab.setAttribute('aria-selected', activa ? 'true' : 'false');
  });
  document.querySelectorAll('[data-job-panel]').forEach(panel => {
    panel.classList.toggle('hidden', panel.dataset.jobPanel !== nombre);
  });
  if (nombre === 'consola') $('#jobLogs').scrollTop = $('#jobLogs').scrollHeight;
}

document.querySelectorAll('[data-job-tab]').forEach(tab =>
  tab.addEventListener('click', () => mostrarPestanaJob(tab.dataset.jobTab))
);

function renderPasos(logs, status) {
  const pasos = [];
  logs.forEach(linea => {
    const paso = pasoDeLinea(String(linea));
    if (paso && pasos[pasos.length - 1]?.texto !== paso.texto) pasos.push(paso);
  });
  const lista = $('#jobSteps');
  const enCurso = status === 'running' || status === 'queued';
  if (!pasos.length) {
    // La pestaña Avance no queda vacía mientras arranca el proceso.
    lista.innerHTML = enCurso ? '<li class="job-step actual">Preparando la automatización…</li>' : '';
    return;
  }
  lista.innerHTML = pasos.slice(-12).map((paso, i, visibles) => {
    const actual = enCurso && i === visibles.length - 1 ? ' actual' : '';
    return `<li class="job-step ${paso.tipo}${actual}">${escapeHtml(paso.texto)}</li>`;
  }).join('');
}

async function pollJob(jobId) {
  const response = await fetch(`/api/jobs/${jobId}`);
  const job = await response.json();

  renderConfirmacion(job.status === 'running' ? jobId : null, job.status === 'running' ? job.confirmacion : null);

  $('#progressTitle').textContent = job.message;
  renderPasos(job.logs || [], job.status);
  $('#jobLogs').textContent =
    (job.logs || []).slice(-80).join('\n') || job.message;
  $('#jobLogs').scrollTop = $('#jobLogs').scrollHeight;
  // Si algo falló, se muestra la consola para poder revisarlo.
  if (job.status === 'failed') mostrarPestanaJob('consola');

  if (job.status === 'completed') {
    $('.spinner').classList.add('hidden');
    $('#resultCards').innerHTML = summaryCards(job.result);
    $('#resultCards').classList.remove('hidden');
    currentJobId = jobId;
    renderDetailedResults(job.result, jobId);
    return;
  }

  if (job.status === 'failed') {
    $('.spinner').classList.add('hidden');
    showAlert(job.error || 'El proceso terminó con error');
    return;
  }

  setTimeout(() => pollJob(jobId), 1800);
}

// PDFs subidos antes de ejecutar:
// - Pacífico: PDFs de los avisos (la póliza del PDF manda).
// - Protecta Vida Ley Trabajadores: PDFs de las pólizas (vigencia y emisión).
// - Protecta SOAT: boletas/facturas B005/F005 (DNI/RUC, vigencia y emisión).
let avisoPdfs = [];
let modoPdfs = null;
const TEXTOS_PDFS = {
  pacifico: {
    titulo: 'Arrastra o sube los PDFs de los avisos',
    ayuda: 'La póliza se toma del PDF aunque la liquidación diga otra. Los avisos sin PDF se buscan en Gmail.',
    listos: 'Se asocian a cada aviso por su número.',
  },
  qualitas: {
    titulo: 'Sube los PDFs de los avisos y de las pólizas',
    ayuda: 'Por cada aviso: su boleta/factura y el PDF de su póliza (sueltos o en .zip). Si la liquidación dice Recibo 0000000000, el recibo real se toma del PDF del aviso. De la póliza sale la placa para el Extracto. Las filas sin PDF del aviso no se cargan.',
    listos: 'Avisos por número de recibo (o por póliza si el recibo es 0000000000); pólizas por número de póliza.',
  },
  avisos: {
    titulo: 'Sube los PDFs de los avisos (opcional)',
    ayuda: 'Si ya tienes los PDFs (sueltos o en .zip), súbelos aquí: no se buscarán en Gmail. Los avisos sin PDF se buscan en Gmail como siempre.',
    listos: 'Se asocian a cada aviso por su número.',
  },
  vida_ley: {
    titulo: 'Arrastra o sube los PDFs de las pólizas Vida Ley',
    ayuda: 'De cada PDF se toman la vigencia y la emisión, estén en la hoja que estén. Las filas sin PDF no se cargan.',
    listos: 'Se asocian a cada fila por su póliza.',
  },
  soat: {
    titulo: 'Arrastra o sube las boletas/facturas SOAT',
    ayuda: 'Descárgalas de la plataforma de Protecta. De cada PDF se toman el DNI/RUC, la vigencia y la emisión. Las filas sin PDF no se cargan.',
    listos: 'Se asocian a cada fila por su número de factura (B005/F005).',
  },
};

function esVidaLey(data) {
  return (data?.records || []).some(record => record.tipo_documento === 'VIDA LEY TRABAJADORES');
}

function esSoat(data) {
  return (data?.records || []).some(record => record.tipo_documento === 'SOAT');
}

function renderAvisoPdfs() {
  $('#avisoPdfsList').innerHTML = avisoPdfs.map((file, index) => `
    <span class="aviso-pdf-chip">${escapeHtml(file.name)}
      <button type="button" data-quitar-pdf="${index}" aria-label="Quitar ${escapeHtml(file.name)}">×</button>
    </span>`).join('');
  const textos = TEXTOS_PDFS[modoPdfs] || TEXTOS_PDFS.pacifico;
  $('#avisoPdfsTitulo').textContent = textos.titulo;
  $('#avisoPdfsInfo').textContent = avisoPdfs.length
    ? `${avisoPdfs.length} PDF(s) listos. ${textos.listos}`
    : textos.ayuda;
  $$('[data-quitar-pdf]').forEach(button => button.addEventListener('click', event => {
    event.preventDefault();
    avisoPdfs = avisoPdfs.filter((_, index) => index !== Number(button.dataset.quitarPdf));
    renderAvisoPdfs();
  }));
}

function prepararAvisoPdfs(data) {
  avisoPdfs = [];
  // Con "PDF de avisos" los PDFs ya se subieron al analizar: no se piden otra vez.
  // Sanitas, Protecta SCTR, Rímac y MAPFRE: PDFs opcionales; lo que falte se busca en Gmail.
  // La Positiva no: su flujo de boletas es distinto y sigue buscando en Gmail.
  modoPdfs = data?.input_type === 'avisos_pdf'
    ? null
    : selectedCompany === 'pacifico'
      ? 'pacifico'
      : selectedCompany === 'qualitas'
        ? 'qualitas'
        : selectedCompany === 'protecta' && esVidaLey(data)
          ? 'vida_ley'
          : selectedCompany === 'protecta' && esSoat(data)
            ? 'soat'
            : ['sanitas', 'protecta', 'rimac', 'mapfre'].includes(selectedCompany)
              ? 'avisos'
              : null;
  renderAvisoPdfs();
  $('#avisoPdfsBox').classList.toggle('hidden', !modoPdfs);
}

$('#avisoPdfs').addEventListener('change', event => {
  const vistos = new Set(avisoPdfs.map(file => `${file.name}:${file.size}`));
  for (const file of event.target.files) {
    if (!vistos.has(`${file.name}:${file.size}`)) avisoPdfs.push(file);
  }
  event.target.value = '';
  renderAvisoPdfs();
});

$('#runBtn').addEventListener('click', async () => {
  if (!previewId) {
    return showAlert('Primero genera una vista previa');
  }
  const sinPdfPreview = collectSinPdfPreview();
  const incompleto = sinPdfPreview.find(item => !item.vigencia_inicio || !item.vigencia_fin);
  if (incompleto) {
    return showAlert(`Aviso ${incompleto.aviso} sin PDF: falta la vigencia inicio o fin`);
  }
  const alReves = sinPdfPreview.find(item => item.vigencia_inicio > item.vigencia_fin);
  if (alReves) {
    return showAlert(`Aviso ${alReves.aviso} sin PDF: la vigencia inicio es posterior a la vigencia fin`);
  }
  const docMal = sinPdfPreview.find(item => item.documento && ![8, 11].includes(item.documento.length));
  if (docMal) {
    return showAlert(`Aviso ${docMal.aviso} sin PDF: el DNI debe tener 8 dígitos o el RUC 11`);
  }
  const activos = document.querySelectorAll('#previewBody [data-omitir]').length - omittedIndexes().length;
  const todosSinPdf = sinPdfPreview.length > 0 && sinPdfPreview.length === activos;
  if (selectedCompany === 'pacifico' && !avisoPdfs.length && !todosSinPdf &&
      !confirm('No subiste PDFs de los avisos. En Pacífico la póliza de la liquidación puede no coincidir con la del aviso. ¿Ejecutar igual y buscar los PDFs en Gmail?')) {
    return;
  }
  if (modoPdfs === 'qualitas' && !avisoPdfs.length &&
      !confirm('No subiste las boletas de los recibos Quálitas. Sin boleta ninguna fila se puede cargar (de ahí salen la vigencia, la emisión y el DNI/RUC). ¿Ejecutar igual?')) {
    return;
  }
  if (modoPdfs === 'vida_ley' && !avisoPdfs.length &&
      !confirm('No subiste los PDFs de las pólizas Vida Ley. Sin PDF ninguna fila se puede cargar (de ahí salen la vigencia y la emisión). ¿Ejecutar igual?')) {
    return;
  }
  if (modoPdfs === 'soat' && !avisoPdfs.length &&
      !confirm('No subiste las boletas/facturas SOAT. Sin PDF ninguna fila se puede cargar (de ahí salen el DNI/RUC, la vigencia y la emisión). ¿Ejecutar igual?')) {
    return;
  }

  const omitidos = omittedIndexes();
  if (omitidos.length && omitidos.length === $$('#previewBody [data-omitir]').length) {
    return showAlert('Marcaste todos los registros como omitidos; no hay nada que ejecutar');
  }

  const form = new FormData();
  form.append('preview_id', previewId);
  form.append(
    'permitir_crear_poliza',
    $('#allowCreate').checked ? 'true' : 'false'
  );
  if (omitidos.length) form.append('omitir', JSON.stringify(omitidos));
  if (sinPdfPreview.length) form.append('sin_pdf', JSON.stringify(sinPdfPreview));
  if (modoPdfs) {
    avisoPdfs.forEach(file => form.append('pdfs', file));
  }

  try {
    const response = await fetch('/api/run', {
      method: 'POST',
      body: form
    });
    const data = await response.json();

    if (!response.ok) {
      throw new Error(data.detail || 'No se pudo iniciar');
    }

    currentJobId = data.job_id;
    $('#progressSection').classList.remove('hidden');
    $('#jobSteps').innerHTML = '';
    $('#jobLogs').textContent = '';
    mostrarPestanaJob('avance');
    $('#resultCards').classList.add('hidden');
    $('#detailedResults').classList.add('hidden');
    $('.spinner').classList.remove('hidden');
    setStep(4);
    $('#progressSection').scrollIntoView({ behavior: 'smooth' });
    pollJob(data.job_id);
  } catch (error) {
    showAlert(error.message);
  }
});


let selectedHistoryCompany = '';

function companyLabel(company) {
  const labels = {
    protecta: 'Protecta',
    sanitas: 'Sanitas',
    pacifico: 'Pacífico',
    rimac: 'Rímac',
    mapfre: 'MAPFRE',
    la_positiva: 'La Positiva',
    qualitas: 'Quálitas'
  };
  return labels[company] || company;
}

function formatFileSize(bytes) {
  const value = Number(bytes || 0);
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`;
  return `${(value / (1024 * 1024)).toFixed(1)} MB`;
}

function formatHistoryDate(value) {
  if (!value) return 'Fecha no disponible';
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? value
    : date.toLocaleString('es-PE');
}

async function loadExcelHistory() {
  const list = $('#excelHistoryList');
  list.innerHTML = '<p class="empty-result">Cargando historial...</p>';

  const params = new URLSearchParams();
  if (selectedHistoryCompany) {
    params.set('company', selectedHistoryCompany);
  }
  params.set('limit', '100');

  try {
    const response = await fetch(`/api/excel-history?${params.toString()}`);
    const data = await response.json();

    if (!response.ok) {
      throw new Error(data.detail || 'No se pudo cargar el historial');
    }

    const items = data.items || [];
    if (!items.length) {
      list.innerHTML = '<p class="empty-result">No hay Excel disponibles para este filtro.</p>';
      return;
    }

    const grouped = items.reduce((acc, item) => {
      (acc[item.company] ||= []).push(item);
      return acc;
    }, {});

    list.innerHTML = Object.entries(grouped).map(([company, files]) => `
      <section class="history-company-group">
        <div class="history-company-title">
          <h3>${escapeHtml(companyLabel(company))}</h3>
          <span>${files.length} archivo${files.length === 1 ? '' : 's'}</span>
        </div>
        <div class="history-file-grid">
          ${files.map(file => `
            <a class="history-file-card"
               href="/api/excel-history/${file.id}/download">
              <span class="history-file-company">
                ${escapeHtml(companyLabel(file.company))}
              </span>
              <strong>${escapeHtml(file.name)}</strong>
              <small>${escapeHtml(formatHistoryDate(file.created_at))}</small>
              <small>${escapeHtml(formatFileSize(file.size_bytes))}</small>
              <b>Descargar Excel</b>
            </a>
          `).join('')}
        </div>
      </section>
    `).join('');
  } catch (error) {
    list.innerHTML = `<p class="empty-result">${escapeHtml(error.message)}</p>`;
  }
}

$$('.history-tab').forEach(button => {
  button.addEventListener('click', () => {
    $$('.history-tab').forEach(item => item.classList.remove('active'));
    button.classList.add('active');
    selectedHistoryCompany = button.dataset.company || '';
    loadExcelHistory();
  });
});

$('#refreshHistoryBtn')?.addEventListener('click', loadExcelHistory);

loadExcelHistory();


function renderImageWithoutWhiteBackground(sourceId, canvasId) {
  const image = document.getElementById(sourceId);
  const canvas = document.getElementById(canvasId);
  if (!image || !canvas) return;

  const draw = () => {
    const size = 720;
    canvas.width = size;
    canvas.height = size;

    const context = canvas.getContext('2d', { willReadFrequently: true });
    context.clearRect(0, 0, size, size);

    const ratio = Math.min(size / image.naturalWidth, size / image.naturalHeight);
    const width = image.naturalWidth * ratio;
    const height = image.naturalHeight * ratio;
    const x = (size - width) / 2;
    const y = (size - height) / 2;

    context.drawImage(image, x, y, width, height);
    const imageData = context.getImageData(0, 0, size, size);
    const pixels = imageData.data;

    for (let index = 0; index < pixels.length; index += 4) {
      const red = pixels[index];
      const green = pixels[index + 1];
      const blue = pixels[index + 2];

      const brightness = (red + green + blue) / 3;
      const spread = Math.max(red, green, blue) - Math.min(red, green, blue);

      if (brightness > 246 && spread < 12) {
        pixels[index + 3] = 0;
      } else if (brightness > 232 && spread < 18) {
        pixels[index + 3] = Math.max(
          0,
          Math.round(255 * (246 - brightness) / 14)
        );
      }
    }

    context.putImageData(imageData, 0, 0);
  };

  if (image.complete && image.naturalWidth) {
    draw();
  } else {
    image.addEventListener('load', draw, { once: true });
  }
}

const athenaCoin = document.getElementById('athenaCoin');
athenaCoin?.addEventListener('dblclick', () => {
  athenaCoin.classList.toggle('flipped');
});
athenaCoin?.addEventListener('keydown', event => {
  if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault();
    athenaCoin.classList.toggle('flipped');
  }
});

renderImageWithoutWhiteBackground('athenaMainSource', 'athenaMainCanvas');


// Botón para volver arriba: aparece al bajar en la página.
(function () {
  const boton = document.getElementById('btnSubir');
  if (!boton) return;
  const actualizar = () => boton.classList.toggle('visible', window.scrollY > 400);
  window.addEventListener('scroll', actualizar, { passive: true });
  boton.addEventListener('click', () => window.scrollTo({ top: 0, behavior: 'smooth' }));
  actualizar();
})();
