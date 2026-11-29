// Archivos: carga (RF002 / CU-002) y gestión (RF004 / CU-004).
import { api } from "./api.js";
import { $, $$, el, aviso, confirmar, dialogo, fecha, tamano, ICONO, ESTADO } from "./ui.js";

const estado = { docs: [], orden: "creado", desc: true, timer: null, usuario: null };

export function iniciarArchivos(usuario) {
  estado.usuario = usuario;
  for (const id of ["#filtro-texto", "#filtro-tipo", "#filtro-estado"]) $(id).addEventListener("input", pintar);
  $("#filtro-todos").addEventListener("change", cargar);
  $$("#tabla-archivos th[data-orden]").forEach((th) => th.addEventListener("click", () => {
    estado.desc = estado.orden === th.dataset.orden ? !estado.desc : false;
    estado.orden = th.dataset.orden;
    pintar();
  }));
  $("#btn-cargar").addEventListener("click", abrirCarga);
  $("#btn-cargar-vacio").addEventListener("click", abrirCarga);
  // ventana de carga: arrastrar o seleccionar
  const zona = $("#zona-soltar");
  $("#input-carga").addEventListener("change", (e) => { subir([...e.target.files]); e.target.value = ""; });
  zona.addEventListener("dragover", (e) => { e.preventDefault(); zona.classList.add("arrastrando"); });
  zona.addEventListener("dragleave", () => zona.classList.remove("arrastrando"));
  zona.addEventListener("drop", (e) => { e.preventDefault(); zona.classList.remove("arrastrando"); subir([...e.dataTransfer.files]); });
  $("#dlg-carga").addEventListener("close", () => { cargar(); });
}

export async function cargar() {
  const todos = $("#filtro-todos").checked;
  try {
    const r = await api(`/documentos${todos ? "?todos=true" : ""}`);
    estado.docs = r.documentos;
  } catch (e) { aviso(e.message, "mal"); return; }
  $("#archivos-sub").textContent = todos
    ? "Todos los archivos de la plataforma (vista de administrador)."
    : "Tu base de conocimiento: todo lo que cargas queda disponible para tus consultas.";
  $$(".col-prop").forEach((c) => (c.hidden = !todos));
  pintar();
  clearTimeout(estado.timer);
  if (estado.docs.some((d) => ["en_cola", "procesando"].includes(d.estado)) && !$("#vista-archivos").hidden) {
    estado.timer = setTimeout(cargar, 2000); // CU-004 paso 3: actualiza mientras haya archivos en proceso
  }
}

function pintar() {
  const texto = $("#filtro-texto").value.toLowerCase();
  const tipo = $("#filtro-tipo").value;
  const est = $("#filtro-estado").value;
  const todos = $("#filtro-todos").checked;
  let docs = estado.docs.filter((d) => (!texto || d.nombre.toLowerCase().includes(texto))
    && (!tipo || d.modalidad === tipo) && (!est || d.estado === est));
  const k = estado.orden;
  docs.sort((a, b) => (a[k] > b[k] ? 1 : a[k] < b[k] ? -1 : 0) * (estado.desc ? -1 : 1));
  const tbody = $("#tabla-archivos tbody");
  tbody.innerHTML = "";
  $("#archivos-vacio").hidden = estado.docs.length > 0;
  $("#tabla-archivos").closest(".tabla-envoltura").hidden = estado.docs.length === 0;
  for (const d of docs) {
    const etiquetaEstado = d.estado === "procesando" ? `${ESTADO[d.estado]} ${d.progreso}%` : ESTADO[d.estado] || d.estado;
    tbody.append(el("tr", { class: "clic", onclick: () => detalle(d.id) },
      el("td", { class: "nombre", title: d.nombre }, `${ICONO[d.modalidad] || "📎"} ${d.nombre}`),
      el("td", {}, `${d.formato}`),
      todos ? el("td", {}, d.propietario) : null,
      el("td", {}, tamano(d.tamano)),
      el("td", {}, fecha(d.creado)),
      el("td", {}, el("span", { class: `estado ${d.estado}`, title: d.error || d.etapa || "" }, etiquetaEstado)),
      el("td", {},
        el("button", { class: "icono", title: "Abrir original", onclick: (e) => { e.stopPropagation(); window.open(`/api/v1/documentos/${d.id}/archivo`, "_blank"); } }, "↗"),
        el("button", { class: "icono", title: "Eliminar", onclick: (e) => { e.stopPropagation(); eliminar(d); } }, "🗑"))));
  }
}

async function detalle(id) {
  let d, frags;
  try {
    [d, { fragmentos: frags }] = await Promise.all([api(`/documentos/${id}`), api(`/documentos/${id}/fragmentos`)]);
  } catch (e) { aviso(e.message, "mal"); return; }
  const m = d.meta || {};
  const filas = [
    ["Tipo", `${d.modalidad} · ${d.formato} (${d.mime})`], ["Tamaño", tamano(d.tamano)], ["Propietario", d.propietario],
    ["Fecha de carga", fecha(d.creado)], ["Estado", `${ESTADO[d.estado]}${d.estado === "procesando" ? ` · ${d.etapa}` : ""}`],
    m.paginas && ["Páginas", `${m.paginas}${m.paginas_escaneadas ? ` (${m.paginas_escaneadas} escaneadas)` : ""}`],
    m.ancho && ["Dimensiones", `${m.ancho} × ${m.alto} px`],
    m.duracion_s && ["Duración", `${Math.floor(m.duracion_s / 60)} min ${Math.round(m.duracion_s % 60)} s`],
    m.palabras && ["Palabras", m.palabras.toLocaleString("es-MX")],
    ["Fragmentos", frags.length],
    m.fragmentos_sospechosos && ["⚠️ Seguridad", `${m.fragmentos_sospechosos} fragmento(s) con posibles instrucciones incrustadas (se tratan solo como datos)`],
  ].filter(Boolean);
  const cuerpo = el("div", {},
    d.error ? el("p", { class: "error" }, d.error) : null,
    el("dl", { class: "def" }, filas.map(([k, v]) => [el("dt", {}, k), el("dd", {}, String(v))])),
    d.resumen ? [el("h4", {}, "Descripción generada"), el("p", { class: "nota" }, d.resumen)] : null,
    d.ruta_proc?.length ? [el("h4", {}, "Ruta de procesamiento"), el("ol", { class: "pasos-ruta" }, d.ruta_proc.map((p) => el("li", {}, p)))] : null,
    frags.length ? [el("h4", {}, "Contenido extraído"), el("div", { class: "detalle-fuentes" }, frags.slice(0, 30).map((f) =>
      el("div", { class: "fragmento", style: "grid-template-columns:1fr" }, el("div", {},
        el("div", { class: "cab" }, el("span", {}, f.etiqueta), el("span", { class: "relevancia" }, f.tipo_origen)),
        el("div", { class: "texto" }, f.texto)))))] : null,
  );
  const r = await dialogo({ titulo: d.nombre, cuerpo, ancho: "min(760px, 94vw)", botones: [
    { texto: "Eliminar", valor: "eliminar", clase: "peligro" },
    { texto: "Abrir original", valor: "abrir" }, { texto: "Cerrar", valor: null, clase: "primario" }] });
  if (r === "abrir") window.open(`/api/v1/documentos/${id}/archivo`, "_blank");
  if (r === "eliminar") eliminar(d);
}

async function eliminar(d) {
  const enProceso = ["en_cola", "procesando"].includes(d.estado);
  const ok = await confirmar("Eliminar archivo",
    `Se eliminará «${d.nombre}» junto con todo su contenido de la base de conocimiento.${enProceso ? " Su procesamiento se detendrá." : ""} Esta acción no se puede deshacer.`,
    "Eliminar");
  if (!ok) return;
  try {
    const r = await api(`/documentos/${d.id}`, { metodo: "DELETE" });
    aviso(r.mensaje, "ok");
  } catch (e) { aviso(e.message, "mal"); }
  cargar();
}

function abrirCarga() {
  $("#lista-carga").innerHTML = "";
  $("#dlg-carga").showModal();
}

async function subir(archivos) {
  const lista = $("#lista-carga");
  for (const f of archivos) {
    const li = el("li", {}, el("span", {}, `📎 ${f.name}`), el("span", { class: "nota" }, "Subiendo…"));
    lista.append(li);
    const form = new FormData();
    form.append("archivos", f);
    try {
      const r = await api("/documentos", { metodo: "POST", form });
      if (r.rechazados.length) li.lastChild.replaceWith(el("span", { class: "motivo" }, r.rechazados[0].motivo));
      else li.lastChild.replaceWith(el("span", { class: "estado en_cola" }, "En cola"));
    } catch (e) {
      li.lastChild.replaceWith(el("span", { class: "motivo" }, `${e.message} · intenta de nuevo`));
    }
  }
}
