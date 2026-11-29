// Chat: conversaciones (RF009), adjuntos por tipo (RF002/RF010), consultas en vivo (RF005/RF006).
import { api, consultaEnVivo } from "./api.js";
import { $, $$, el, markdown, aviso, confirmar, dialogo, ICONO, ESTADO } from "./ui.js";

const ACCEPT = {
  documento: ".pdf,.docx,.txt,.md,.csv",
  imagen: ".jpg,.jpeg,.png,.webp",
  audio: ".mp3,.wav,.m4a,.ogg,.flac",
  cualquiera: ".pdf,.docx,.txt,.md,.csv,.jpg,.jpeg,.png,.webp,.mp3,.wav,.m4a,.ogg,.flac",
};

const estado = {
  conversacion: null,      // id de la conversación abierta
  adjuntos: [],            // [{clave, nombre, estado, progreso, doc, motivo}]
  enCurso: null,           // AbortController de la respuesta en curso
};

// ------------------------------------------------------------------ conversaciones (RF009)
let listaConversaciones = [];

function grupoDe(iso) {
  const d = new Date(iso), hoy = new Date();
  const dias = Math.floor((new Date(hoy.toDateString()) - new Date(d.toDateString())) / 86400000);
  if (dias <= 0) return "Hoy";
  if (dias === 1) return "Ayer";
  if (dias < 7) return "Últimos 7 días";
  if (dias < 30) return "Últimos 30 días";
  return d.toLocaleDateString("es-MX", { month: "long", year: "numeric" });
}

export async function cargarConversaciones() {
  ({ conversaciones: listaConversaciones } = await api("/conversaciones"));
  pintarConversaciones();
}

function pintarConversaciones() {
  const filtro = ($("#buscar-conv")?.value || "").toLowerCase().trim();
  const ul = $("#lista-conversaciones");
  ul.innerHTML = "";
  const lista = listaConversaciones.filter((c) => !filtro || c.titulo.toLowerCase().includes(filtro));
  if (!lista.length) {
    ul.append(el("li", { class: "nota", style: "padding:.4rem .6rem" }, filtro ? "Sin resultados" : "Sin conversaciones aún"));
    return;
  }
  let grupo = null;
  for (const c of lista) {
    const g = grupoDe(c.actualizada);
    if (g !== grupo) { grupo = g; ul.append(el("li", { class: "grupo-conv" }, g)); }
    ul.append(el("li", { class: c.id === estado.conversacion ? "activa" : "", dataset: { id: c.id } },
      el("button", { class: "abrir", title: c.titulo, onclick: () => abrirConversacion(c.id) }, c.titulo),
      c.archivos ? el("span", { class: "clip-n", title: `${c.archivos} archivo(s) en esta conversación` }, `📎 ${c.archivos}`) : null,
      el("div", { class: "acciones" },
        el("button", { class: "icono", title: "Renombrar", onclick: () => renombrar(c) }, "✎"),
        el("button", { class: "icono", title: "Eliminar", onclick: () => eliminarConversacion(c) }, "🗑"))));
  }
}

// Cabecera de la conversación: título y archivos que se han usado en ella
function pintarCabecera(conv, archivos) {
  const cab = $("#cabecera-chat");
  if (!conv) { cab.hidden = true; return; }
  cab.hidden = false;
  $("#titulo-chat").textContent = conv.titulo;
  $("#archivos-chat").replaceChildren(...(archivos || []).map((a) => el("span", {
    class: `chip ${a.disponible ? "" : "no-disp"}`,
    title: a.disponible ? `Abrir ${a.nombre}` : "Archivo eliminado",
    onclick: () => { if (a.disponible) window.open(`/api/v1/documentos/${a.id}/archivo`, "_blank"); },
  }, ICONO[a.modalidad] || "📎", el("span", { class: "nombre" }, a.nombre), el("small", { class: "nota" }, a.formato))));
}

async function refrescarCabecera() {
  if (!estado.conversacion) return;
  try {
    const r = await api(`/conversaciones/${estado.conversacion}`);
    pintarCabecera(r.conversacion, r.archivos);
  } catch { /* sin cambios */ }
}

async function renombrar(c) {
  const input = el("input", { value: c.titulo, maxlength: 120, style: "width:100%" });
  const ok = await dialogo({ titulo: "Renombrar conversación", cuerpo: input,
    botones: [{ texto: "Cancelar", valor: false }, { texto: "Guardar", valor: true, clase: "primario" }] });
  if (!ok || !input.value.trim()) return;
  await api(`/conversaciones/${c.id}`, { metodo: "PATCH", json: { titulo: input.value.trim() } });
  cargarConversaciones();
}

async function eliminarConversacion(c) {
  if (!await confirmar("Eliminar conversación", `Se eliminará «${c.titulo}». Tus archivos se conservan.`, "Eliminar")) return;
  await api(`/conversaciones/${c.id}`, { metodo: "DELETE" });
  if (estado.conversacion === c.id) nuevaConversacion();
  cargarConversaciones();
  aviso("Conversación eliminada");
}

export function nuevaConversacion() {
  estado.enCurso?.abort();
  estado.conversacion = null;
  estado.adjuntos = [];
  pintarAdjuntos();
  $("#mensajes").innerHTML = "";
  $("#mensajes").append(bienvenida());
  $$("#lista-conversaciones li").forEach((li) => li.classList.remove("activa"));
  pintarCabecera(null);
  $("#entrada").focus();
}

let plantillaBienvenida = null;
function bienvenida() {
  const n = plantillaBienvenida.cloneNode(true);
  $$("[data-tipo]", n).forEach((b) => b.addEventListener("click", () => elegirArchivo(b.dataset.tipo)));
  return n;
}

export async function abrirConversacion(id) {
  estado.enCurso?.abort();
  const { mensajes, conversacion, archivos } = await api(`/conversaciones/${id}`);
  estado.conversacion = id;
  pintarCabecera(conversacion, archivos);
  const cont = $("#mensajes");
  cont.innerHTML = "";
  for (const m of mensajes) {
    if (m.rol === "user") cont.append(burbujaUsuario(m.contenido, m.adjuntos));
    else cont.append(burbujaAsistente(m).nodo);
  }
  $$("#lista-conversaciones li").forEach((li) => li.classList.toggle("activa", +li.dataset.id === id));
  cont.scrollTop = cont.scrollHeight;
  document.dispatchEvent(new CustomEvent("pmi:vista", { detail: "chat" }));
}

// ------------------------------------------------------------------ render de mensajes
function chipAdjunto(a) {
  const disponible = a.disponible !== false;
  return el("span", { class: "chip", title: disponible ? a.nombre : "Fuente ya no disponible" },
    ICONO[a.modalidad] || "📎", el("span", { class: "nombre" }, a.nombre),
    a.formato ? el("small", { class: "nota" }, a.formato) : null);
}

function burbujaUsuario(texto, adjuntos = []) {
  return el("div", { class: "msg usuario" },
    adjuntos.length ? el("div", { class: "chips-adjuntos" }, adjuntos.map(chipAdjunto)) : null,
    texto ? el("div", { class: "burbuja", text: texto }) : null);
}

function burbujaAsistente(m = {}) {
  const cuerpo = el("div", { class: "cuerpo" });
  const estadoProc = el("div", { class: "estado-proceso" });
  const meta = el("div", { class: "meta-respuesta" });
  const detalle = el("div", { class: "detalle-fuentes", hidden: true });
  const nodo = el("div", { class: "msg asistente" }, estadoProc, cuerpo, meta, detalle);
  const api_ = {
    nodo, texto: m.contenido || "", fuentes: m.fuentes || [], ruta: m.ruta || [], id: m.id, calificacion: m.calificacion,
    pintar(cursor = false) {
      cuerpo.innerHTML = markdown(this.texto);
      cuerpo.classList.toggle("cursor", cursor);
      $$(".cita", cuerpo).forEach((c) => c.addEventListener("click", () => this.resaltar(+c.dataset.n)));
    },
    resaltar(n) {
      detalle.hidden = false;
      pintarDetalle();
      $$(".fuente, .fragmento", nodo).forEach((f) => f.classList.toggle("resaltada", +f.dataset.n === n));
      $(`.fragmento[data-n="${n}"]`, nodo)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
    },
    pintarMeta() {
      meta.innerHTML = "";
      if (this.ruta.length) {
        meta.append(el("span", { class: "ruta", title: "Ruta de procesamiento" }, "Ruta: ",
          this.ruta.map((r, i) => [i ? " + " : "", el("span", { class: `etiqueta ${r}` }, r)])));
      }
      const citadas = this.fuentes.filter((f) => f.citado);
      const mostrar = citadas.length ? citadas : this.fuentes.slice(0, 4);
      if (mostrar.length) {
        meta.append(el("span", {}, "Fuentes:"), el("span", { class: "fuentes" }, mostrar.map((f) =>
          el("button", { class: `fuente ${f.citado ? "" : "no-citada"}`, dataset: { n: f.n }, onclick: () => this.resaltar(f.n),
            title: f.disponible === false ? "Fuente ya no disponible" : f.etiqueta }, `[${f.n}] ${f.etiqueta}`))));
        meta.append(el("button", { class: "enlace", onclick: () => { detalle.hidden = !detalle.hidden; pintarDetalle(); } }, "Ver detalle"));
      }
      if (this.id) {
        const cal = el("span", { class: "calificar" },
          el("button", { class: `icono ${this.calificacion === 1 ? "elegido" : ""}`, title: "Respuesta útil", onclick: () => calificar(1) }, "👍"),
          el("button", { class: `icono ${this.calificacion === -1 ? "elegido" : ""}`, title: "No fue útil", onclick: () => calificar(-1) }, "👎"));
        meta.append(cal);
      }
    },
    estado(lineas) {
      estadoProc.innerHTML = "";
      for (const l of lineas) estadoProc.append(el("div", { class: "linea" }, el("span", { class: "girando" }), l));
    },
    error(msg, reintentar) {
      cuerpo.classList.remove("cursor");
      estadoProc.innerHTML = "";
      cuerpo.append(el("p", { class: "error-msg" }, `⚠️ ${msg}`));
      if (reintentar) cuerpo.append(el("button", { class: "btn", onclick: reintentar }, "Reintentar"));
    },
  };
  const calificar = async (v) => {
    await api(`/consultas/${api_.id}/calificacion`, { metodo: "POST", json: { valor: v } });
    api_.calificacion = v;
    api_.pintarMeta();
    aviso("¡Gracias! Tu calificación ayuda a mejorar las respuestas.");
  };
  const pintarDetalle = () => {
    if (detalle.dataset.listo) return;
    detalle.dataset.listo = "1";
    for (const f of api_.fuentes) {
      const img = f.modalidad === "imagen" && f.disponible !== false
        ? el("img", { src: `/api/v1/documentos/${f.documento_id}/archivo`, alt: "", loading: "lazy", onerror: (e) => e.target.remove() }) : el("span");
      detalle.append(el("div", { class: "fragmento", dataset: { n: f.n } }, img,
        el("div", {},
          el("div", { class: "cab" }, el("span", {}, `[${f.n}] ${f.etiqueta}`),
            el("span", { class: "relevancia" }, f.disponible === false ? "Fuente ya no disponible"
              : f.relevancia != null ? `Relevancia ${Math.round(f.relevancia * 100)} %` : (f.citado ? "Citada" : ""))),
          el("div", { class: "texto" }, f.texto))));
    }
  };
  if (m.modo === "aviso") nodo.classList.add("es-aviso");
  if (m.contenido !== undefined) { api_.pintar(); api_.pintarMeta(); }
  return api_;
}

// ------------------------------------------------------------------ adjuntos (RF002)
async function elegirDeMisArchivos() {
  let docs;
  try { ({ documentos: docs } = await api("/documentos")); } catch (e) { aviso(e.message, "mal"); return; }
  docs = docs.filter((d) => d.estado === "listo" && !estado.adjuntos.some((a) => a.doc?.id === d.id));
  if (!docs.length) { aviso("No tienes archivos listos para reutilizar. Adjunta uno nuevo con 📎."); return; }
  const buscar = el("input", { type: "search", placeholder: "Buscar por nombre…", style: "width:100%" });
  const lista = el("ul", { class: "selector-archivos" });
  const pintar = () => {
    const f = buscar.value.toLowerCase();
    lista.replaceChildren(...docs.filter((d) => d.nombre.toLowerCase().includes(f)).map((d) => el("li", {},
      el("label", {}, el("input", { type: "checkbox", value: d.id }), `${ICONO[d.modalidad] || "📎"} ${d.nombre}`,
        el("small", {}, `${d.formato} · ${new Date(d.creado).toLocaleDateString("es-MX")}`)))));
  };
  buscar.addEventListener("input", pintar);
  pintar();
  const ok = await dialogo({ titulo: "Adjuntar de mis archivos", cuerpo: el("div", {}, buscar, lista),
    botones: [{ texto: "Cancelar", valor: false }, { texto: "Adjuntar", valor: true, clase: "primario" }] });
  if (!ok) return;
  const elegidos = new Set($$("input[type=checkbox]:checked", lista).map((c) => +c.value));
  for (const d of docs.filter((x) => elegidos.has(x.id))) {
    estado.adjuntos.push({ clave: crypto.randomUUID(), nombre: d.nombre, estado: "listo", progreso: 100, doc: d });
  }
  pintarAdjuntos();
  $("#entrada").focus();
}

export function elegirArchivo(tipo) {
  if (tipo === "mis-archivos") { elegirDeMisArchivos(); return; }
  const input = $("#input-archivo");
  input.accept = ACCEPT[tipo] || ACCEPT.cualquiera;
  input.click();
}

function pintarAdjuntos() {
  const cont = $("#adjuntos");
  cont.innerHTML = "";
  for (const a of estado.adjuntos) {
    const pct = a.estado === "listo" ? 100 : a.progreso || 0;
    const etiqueta = a.estado === "rechazado" ? a.motivo
      : a.estado === "subiendo" ? "Subiendo…" : a.estado === "error" ? (a.motivo || "Error") : ESTADO[a.estado] || a.estado;
    cont.append(el("span", { class: `chip ${["rechazado", "error"].includes(a.estado) ? "error" : ""}`, title: etiqueta },
      ICONO[a.doc?.modalidad] || "📎", el("span", { class: "nombre" }, a.nombre),
      ["rechazado", "error"].includes(a.estado) ? el("small", {}, etiqueta.slice(0, 60))
        : el("span", { class: "barra-prog", title: etiqueta }, el("i", { style: `width:${pct}%` })),
      el("button", { title: "Quitar", onclick: () => { estado.adjuntos = estado.adjuntos.filter((x) => x !== a); pintarAdjuntos(); } }, "✕")));
  }
  actualizarEnviar();
}

export async function adjuntar(archivos) {
  for (const f of archivos) {
    const a = { clave: crypto.randomUUID(), nombre: f.name, estado: "subiendo", progreso: 0 };
    estado.adjuntos.push(a);
    pintarAdjuntos();
    const form = new FormData();
    form.append("archivos", f);
    api("/documentos", { metodo: "POST", form }).then((r) => {
      if (r.rechazados.length) { a.estado = "rechazado"; a.motivo = r.rechazados[0].motivo; aviso(`${f.name}: ${a.motivo}`, "mal"); }
      else { a.doc = r.aceptados[0]; a.estado = a.doc.estado; vigilar(a); }
      pintarAdjuntos();
    }).catch((e) => { a.estado = "rechazado"; a.motivo = e.message; pintarAdjuntos(); });
  }
}

async function vigilar(a) {
  while (estado.adjuntos.includes(a) && ["en_cola", "procesando"].includes(a.estado)) {
    await new Promise((r) => setTimeout(r, 1500));
    try {
      const d = await api(`/documentos/${a.doc.id}`);
      a.estado = d.estado; a.progreso = d.progreso; a.motivo = d.error; a.doc = d;
      pintarAdjuntos();
    } catch { return; }
  }
}

function actualizarEnviar() {
  const listos = estado.adjuntos.some((a) => a.doc && a.estado !== "error");
  const subiendo = estado.adjuntos.some((a) => a.estado === "subiendo");
  $("#btn-enviar").disabled = !!estado.enCurso || subiendo || (!$("#entrada").value.trim() && !listos);
}

// ------------------------------------------------------------------ enviar consulta (CU-005)
export async function enviar(reintento) {
  const entrada = $("#entrada");
  const pregunta = reintento?.pregunta ?? entrada.value.trim();
  const adjuntos = reintento?.adjuntos ?? estado.adjuntos.filter((a) => a.doc && a.estado !== "error");
  if (!pregunta && !adjuntos.length) return;
  $("#bienvenida")?.remove();
  const cont = $("#mensajes");
  if (!reintento) {
    cont.append(burbujaUsuario(pregunta, adjuntos.map((a) => ({ nombre: a.nombre, modalidad: a.doc.modalidad, formato: a.doc.formato }))));
    entrada.value = "";
    entrada.style.height = "";
    estado.adjuntos = [];
    pintarAdjuntos();
  }
  const resp = burbujaAsistente();
  cont.append(resp.nodo);
  resp.estado([adjuntos.length ? "Preparando archivos…" : "Buscando en tus archivos…"]);
  cont.scrollTop = cont.scrollHeight;
  const ctrl = new AbortController();
  estado.enCurso = ctrl;
  actualizarEnviar();
  const procesos = new Map();
  const pegado = () => cont.scrollHeight - cont.scrollTop - cont.clientHeight < 120;
  try {
    await consultaEnVivo({ conversacion_id: estado.conversacion, pregunta, documentos: adjuntos.map((a) => a.doc.id) }, (e) => {
      const abajo = pegado();
      switch (e.tipo) {
        case "conversacion":
          estado.conversacion = e.id; cargarConversaciones(); break;
        case "estado":
          procesos.set(e.documento_id, `${e.nombre}: ${e.etapa || ESTADO[e.estado]} · ${e.progreso}%`);
          resp.estado([...procesos.values()]); break;
        case "aviso":
          aviso(e.mensaje, "mal"); break;
        case "ruta":
          resp.ruta = e.ruta; resp.estado([`Generando respuesta · ruta: ${e.ruta.join(" + ")}`]); break;
        case "token":
          if (!resp.texto) resp.estado([]);
          resp.texto += e.texto; resp.pintar(true); break;
        case "reemplazo":
          resp.texto = e.texto; resp.pintar(true); break;
        case "fuentes":
          resp.fuentes = e.fuentes; break;
        case "error":
          resp.nodo.classList.add("es-aviso");
          resp.error(e.mensaje, e.reintentar ? () => { resp.nodo.remove(); enviar({ pregunta, adjuntos }); } : null); break;
        case "fin":
          resp.id = e.mensaje_id; resp.estado([]); resp.pintar(false); resp.pintarMeta();
          if (e.motivo) resp.nodo.classList.add("es-aviso");
          refrescarCabecera(); cargarConversaciones(); break;
      }
      if (abajo) cont.scrollTop = cont.scrollHeight;
    }, ctrl.signal);
  } catch (e) {
    resp.error(e.message, () => { resp.nodo.remove(); enviar({ pregunta, adjuntos }); });
  } finally {
    estado.enCurso = null;
    actualizarEnviar();
  }
}

// ------------------------------------------------------------------ eventos de la vista
export function iniciarChat() {
  $("#buscar-conv").addEventListener("input", pintarConversaciones);
  plantillaBienvenida = $("#bienvenida").cloneNode(true);
  $("#bienvenida").replaceWith(bienvenida());
  const entrada = $("#entrada");
  entrada.addEventListener("input", () => {
    entrada.style.height = "auto";
    entrada.style.height = `${Math.min(entrada.scrollHeight, 200)}px`;
    actualizarEnviar();
  });
  entrada.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); if (!$("#btn-enviar").disabled) enviar(); }
  });
  $("#compositor").addEventListener("submit", (e) => { e.preventDefault(); enviar(); });
  const menu = $("#menu-tipos");
  $("#btn-clip").addEventListener("click", (e) => { e.stopPropagation(); menu.hidden = !menu.hidden; });
  document.addEventListener("click", () => { menu.hidden = true; });
  $$("[data-tipo]", menu).forEach((b) => b.addEventListener("click", () => { menu.hidden = true; elegirArchivo(b.dataset.tipo); }));
  $("#input-archivo").addEventListener("change", (e) => { adjuntar([...e.target.files]); e.target.value = ""; });
  // arrastrar y soltar sobre el chat
  const zona = $("#vista-chat");
  const fila = $(".fila-compositor");
  zona.addEventListener("dragover", (e) => { e.preventDefault(); fila.classList.add("arrastrando"); });
  zona.addEventListener("dragleave", (e) => { if (!zona.contains(e.relatedTarget)) fila.classList.remove("arrastrando"); });
  zona.addEventListener("drop", (e) => { e.preventDefault(); fila.classList.remove("arrastrando"); adjuntar([...e.dataTransfer.files]); });
}
