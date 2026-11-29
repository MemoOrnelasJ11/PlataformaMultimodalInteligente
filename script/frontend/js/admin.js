// Administración: Monitoreo (RF007 / CU-007) y Usuarios (RF008 / CU-008).
import { api } from "./api.js";
import { $, el, aviso, confirmar, dialogo, fecha } from "./ui.js";

const pct = (x) => (x == null ? "—" : `${Math.round(x * 100)} %`);
const ms = (x) => (x == null ? "—" : x >= 1000 ? `${(x / 1000).toFixed(1)} s` : `${Math.round(x)} ms`);
const num = (x) => (x == null ? "—" : Number(x).toLocaleString("es-MX"));
const TIPOS = { consulta: "Consulta", analisis: "Análisis de archivo", instruccion: "Instrucción sobre archivo", ingesta: "Procesamiento de archivo" };
const ESTADOS = { ok: "Correcta", error: "Error", rechazada: "Rechazada", sin_informacion: "Sin información" };
// Causas específicas (docs/ERRORES.md) que se muestran en la columna Estado
const MOTIVOS = { SIN_ARCHIVOS: "Sin archivos", ARCHIVOS_EN_PROCESO: "Archivos en proceso", ARCHIVOS_CON_ERROR: "Archivos con error",
  FUERA_DE_TEMA: "Fuera de tema", SIN_RESPUESTA_EN_ARCHIVOS: "Sin respuesta en archivos", MODELO_CARGANDO: "Modelo cargando",
  MODELO_NO_DISPONIBLE: "Modelo no disponible", TIEMPO_EXCEDIDO: "Tiempo excedido", FALLA_GENERACION: "Falla del modelo", CONSULTA_RECHAZADA: "Rechazada (inyección)" };
const etiquetaEstado = (s) => {
  const codigo = (s.error || "").split(":")[0];
  return MOTIVOS[codigo] || ESTADOS[s.estado] || s.estado;
};

// ------------------------------------------------------------------ monitoreo
export function iniciarMonitoreo() {
  $("#mon-actualizar").addEventListener("click", cargarMonitoreo);
}

export async function cargarMonitoreo() {
  const desde = $("#mon-desde").value, hasta = $("#mon-hasta").value;
  const q = new URLSearchParams();
  if (desde) q.set("desde", desde);
  if (hasta) q.set("hasta", hasta);
  let m, ev;
  try {
    [m, ev] = await Promise.all([api(`/monitoreo?${q}`), api("/monitoreo/eventos")]);
  } catch (e) { aviso(e.message, "mal"); return; }
  const r = m.resumen, c = m.calidad;
  $("#monitoreo-verificado").textContent = `Estado general: ${m.salud.estado} · verificado ${fecha(m.salud.verificado)}`;
  const kpi = (t, v, s = "") => el("div", { class: "kpi" }, el("small", {}, t), el("strong", {}, v), s ? el("span", {}, s) : null);
  $("#kpis").replaceChildren(
    kpi("Solicitudes", num(r.solicitudes), Object.entries(r.por_tipo || {}).map(([k, v]) => `${TIPOS[k] || k}: ${v}`).join(" · ")),
    kpi("Tiempo de respuesta medio", ms(r.latencia_media), `p95 ${ms(r.p95_latencia_ms)} (sin ingesta)`),
    kpi("Tokens consumidos", num((r.tokens_entrada || 0) + (r.tokens_salida || 0)), `entrada ${num(r.tokens_entrada)} · salida ${num(r.tokens_salida)}`),
    kpi("Costo", `$${(r.costo || 0).toFixed(4)}`, "Modelo local: sin costo por API"),
    kpi("Tasa de errores", pct(c.tasa_errores), `${num(r.errores)} errores · ${num(r.rechazadas)} rechazadas`),
    kpi("Relevancia media", pct(c.relevancia_media), "similitud de los fragmentos usados"),
    kpi("Apego a las fuentes", pct(c.apego_fuentes), "respuestas con citas válidas"),
    kpi("Satisfacción", pct(c.satisfaccion), `👍 ${c.calificaciones.utiles} · 👎 ${c.calificaciones.no_utiles}`),
  );
  $("#servicios").replaceChildren(...m.salud.servicios.map((s) => el("div", { class: "servicio" },
    el("div", { class: "fila" }, el("strong", {}, s.servicio), el("span", { class: `estado ${s.estado}` }, s.estado)),
    el("small", {}, s.detalle))));
  const tb = $("#tabla-solicitudes tbody");
  tb.replaceChildren(...m.solicitudes.map((s) => el("tr", { class: "clic", title: s.resumen || "", onclick: () => verTraza(s.id) },
    el("td", {}, fecha(s.inicio)), el("td", {}, s.usuario || "—"), el("td", {}, TIPOS[s.tipo] || s.tipo), el("td", {}, (s.ruta || []).join(" + ") || "—"),
    el("td", {}, ms(s.latencia_ms)), el("td", {}, `${num(s.tokens_entrada)} / ${num(s.tokens_salida)}`),
    el("td", {}, num(s.fragmentos)), el("td", {}, pct(s.relevancia)), el("td", {}, pct(s.apego)),
    el("td", {}, el("span", { class: `estado ${s.estado}`, title: s.error || "" }, etiquetaEstado(s))))));
  if (!m.solicitudes.length) tb.append(el("tr", {}, el("td", { colspan: 10, class: "nota" }, "Sin solicitudes en el periodo.")));
  $("#tabla-eventos tbody").replaceChildren(...ev.eventos.slice(0, 80).map((e) => el("tr", {},
    el("td", {}, fecha(e.momento)), el("td", {}, e.usuario), el("td", {}, e.accion.replaceAll("_", " ")),
    el("td", { class: "nota" }, JSON.stringify(e.detalle).slice(0, 120)))));
}

async function verTraza(id) {
  let t;
  try { t = await api(`/monitoreo/solicitudes/${id}`); } catch (e) { aviso(e.message, "mal"); return; }
  const total = Math.max(1, t.latencia_ms || 1);
  const cuerpo = el("div", {},
    el("dl", { class: "def" }, [
      ["Usuario", t.usuario || "—"], ["Tipo", TIPOS[t.tipo] || t.tipo], ["Resumen", t.resumen || "—"], ["Estado", etiquetaEstado(t)],
      ["Error", t.error || "—"], ["Ruta", (t.ruta || []).join(" + ") || "—"], ["Modelo", t.modelo],
      ["Llamadas al modelo", t.llamadas_modelo], ["Tokens", `${num(t.tokens_entrada)} entrada / ${num(t.tokens_salida)} salida`],
      ["Latencia total", ms(t.latencia_ms)], ["Relevancia / apego", `${pct(t.relevancia)} / ${pct(t.apego)}`],
    ].flatMap(([k, v]) => [el("dt", {}, k), el("dd", {}, String(v))])),
    el("h4", {}, "Pasos"),
    el("div", { class: "traza" }, t.pasos.flatMap((p) => [
      el("div", { class: "paso" }, el("span", {}, p.nombre),
        el("div", { class: "barra-t" }, el("i", { style: `left:${(p.desfase_ms / total) * 100}%;width:${(p.duracion_ms / total) * 100}%` })),
        el("span", { class: "nota" }, ms(p.duracion_ms))),
      Object.keys(p.detalle || {}).length ? el("pre", {}, JSON.stringify(p.detalle, null, 1)) : null,
    ])));
  dialogo({ titulo: "Traza de la solicitud", cuerpo, ancho: "min(760px, 94vw)" });
}

// ------------------------------------------------------------------ usuarios
let yo = null;
export function iniciarUsuarios(usuario) {
  yo = usuario;
  $("#btn-nuevo-usuario").addEventListener("click", nuevoUsuario);
}

export async function cargarUsuarios() {
  let lista;
  try { ({ usuarios: lista } = await api("/usuarios")); } catch (e) { aviso(e.message, "mal"); return; }
  $("#tabla-usuarios tbody").replaceChildren(...lista.map((u) => {
    const perfil = el("select", { onchange: (e) => cambiar(u, { perfil: e.target.value }), disabled: u.id === yo.id },
      el("option", { value: "usuario", selected: u.perfil === "usuario" }, "Usuario de consulta"),
      el("option", { value: "administrador", selected: u.perfil === "administrador" }, "Administrador"));
    return el("tr", {},
      el("td", { class: "nombre" }, u.nombre + (u.id === yo.id ? " (tú)" : "")), el("td", {}, u.correo), el("td", {}, perfil),
      el("td", {}, el("span", { class: `estado ${u.activo ? "ok" : "error"}` }, u.activo ? "Activa" : "Desactivada"),
        u.debe_cambiar_password ? el("small", { class: "nota" }, " · contraseña temporal") : null),
      el("td", {}, fecha(u.ultimo_acceso)),
      el("td", {},
        u.id === yo.id ? null : el("button", { class: `btn ${u.activo ? "peligro" : ""}`, onclick: () => activar(u) }, u.activo ? "Desactivar" : "Reactivar"),
        " ", el("button", { class: "btn", onclick: () => restablecer(u) }, "Restablecer contraseña")));
  }));
}

async function cambiar(u, cambios) {
  try { await api(`/usuarios/${u.id}`, { metodo: "PATCH", json: cambios }); aviso("Cambios guardados", "ok"); }
  catch (e) { aviso(e.message, "mal"); }
  cargarUsuarios();
}

async function activar(u) {
  if (u.activo && !await confirmar("Desactivar cuenta",
    `${u.nombre} ya no podrá ingresar y se cerrarán sus sesiones activas. Sus archivos permanecen en la base.`, "Desactivar")) return;
  cambiar(u, { activo: !u.activo });
}

async function restablecer(u) {
  if (!await confirmar("Restablecer contraseña", `Se generará una contraseña temporal para ${u.nombre} y se cerrarán sus sesiones.`, "Restablecer", false)) return;
  try {
    const r = await api(`/usuarios/${u.id}/restablecer`, { metodo: "POST" });
    mostrarTemporal(u.correo, r.password_temporal);
  } catch (e) { aviso(e.message, "mal"); }
}

function mostrarTemporal(correo, clave) {
  const copiar = el("button", { class: "btn", onclick: async () => { try { await navigator.clipboard.writeText(clave); aviso("Copiada"); } catch { aviso("Cópiala manualmente"); } } }, "Copiar");
  dialogo({ titulo: "Contraseña temporal", cuerpo: el("div", { class: "formulario" },
    el("p", {}, `Entrégala a ${correo}. Al ingresar por primera vez deberá definir una nueva.`),
    el("div", { class: "secreto" }, el("span", {}, clave), copiar),
    el("p", { class: "nota" }, "No se volverá a mostrar.")) });
}

async function nuevoUsuario() {
  const nombre = el("input", { required: true, maxlength: 120 });
  const correo = el("input", { type: "email", required: true });
  const perfil = el("select", {}, el("option", { value: "usuario" }, "Usuario de consulta"), el("option", { value: "administrador" }, "Administrador"));
  const err = el("p", { class: "error" });
  const cuerpo = el("div", { class: "formulario" }, el("label", {}, "Nombre", nombre), el("label", {}, "Correo", correo), el("label", {}, "Perfil", perfil), err);
  for (;;) {
    const ok = await dialogo({ titulo: "Nuevo usuario", cuerpo, botones: [{ texto: "Cancelar", valor: false }, { texto: "Crear cuenta", valor: true, clase: "primario" }] });
    if (!ok) return;
    try {
      const r = await api("/usuarios", { metodo: "POST", json: { nombre: nombre.value, correo: correo.value, perfil: perfil.value } });
      cargarUsuarios();
      mostrarTemporal(r.usuario.correo, r.password_temporal);
      return;
    } catch (e) {
      const campos = e.detalle?.campos || [];
      err.textContent = campos.length ? `${e.message} (${campos.join(", ")})` : e.message;
    }
  }
}
