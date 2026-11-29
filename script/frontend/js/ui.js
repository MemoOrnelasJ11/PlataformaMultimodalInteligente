// Utilidades de interfaz: creación de elementos, markdown seguro, avisos y diálogos.

export const $ = (sel, raiz = document) => raiz.querySelector(sel);
export const $$ = (sel, raiz = document) => [...raiz.querySelectorAll(sel)];

export function el(etiqueta, props = {}, ...hijos) {
  const n = document.createElement(etiqueta);
  for (const [k, v] of Object.entries(props)) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "class") n.className = v;
    else if (k === "text") n.textContent = v;
    else if (k === "html") n.innerHTML = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else if (k === "dataset") Object.assign(n.dataset, v);
    else n.setAttribute(k, v === true ? "" : v);
  }
  for (const h of hijos.flat(Infinity)) if (h !== null && h !== undefined && h !== false) n.append(h);
  return n;
}

export function escapar(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// Markdown mínimo y SEGURO: primero se escapa todo el HTML, luego se aplican formatos.
// (Validación de salida: el texto del modelo nunca se inserta como HTML sin escapar.)
export function markdown(texto) {
  const bloques = [];
  let s = escapar(texto).replace(/```[\w-]*\n?([\s\S]*?)```/g, (_, c) => {
    bloques.push(`<pre><code>${c}</code></pre>`);
    return `\u0000${bloques.length - 1}\u0000`;
  });
  const inline = (t) => t
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<em>$2</em>")
    .replace(/\[(\d{1,2})\]/g, '<span class="cita" data-n="$1">$1</span>');
  const lineas = s.split("\n");
  const out = [];
  let lista = null;
  let parrafo = [];
  const cerrarParrafo = () => { if (parrafo.length) { out.push(`<p>${inline(parrafo.join("<br>"))}</p>`); parrafo = []; } };
  const cerrarLista = () => { if (lista) { out.push(`</${lista}>`); lista = null; } };
  for (const l of lineas) {
    let m;
    if (/^\u0000\d+\u0000$/.test(l.trim())) { cerrarParrafo(); cerrarLista(); out.push(l.trim()); continue; }
    if (!l.trim()) { cerrarParrafo(); cerrarLista(); continue; }
    if (/^-{3,}$/.test(l.trim())) { cerrarParrafo(); cerrarLista(); out.push("<hr>"); continue; }
    if ((m = l.match(/^#{1,4}\s+(.*)/))) { cerrarParrafo(); cerrarLista(); out.push(`<h4>${inline(m[1])}</h4>`); continue; }
    if ((m = l.match(/^&gt;\s?(.*)/))) { cerrarParrafo(); cerrarLista(); out.push(`<blockquote>${inline(m[1])}</blockquote>`); continue; }
    if ((m = l.match(/^\s*[-*•]\s+(.*)/))) {
      cerrarParrafo(); if (lista !== "ul") { cerrarLista(); out.push("<ul>"); lista = "ul"; }
      out.push(`<li>${inline(m[1])}</li>`); continue;
    }
    if ((m = l.match(/^\s*\d+[.)]\s+(.*)/))) {
      cerrarParrafo(); if (lista !== "ol") { cerrarLista(); out.push("<ol>"); lista = "ol"; }
      out.push(`<li>${inline(m[1])}</li>`); continue;
    }
    cerrarLista();
    parrafo.push(l);
  }
  cerrarParrafo(); cerrarLista();
  return out.join("").replace(/\u0000(\d+)\u0000/g, (_, i) => bloques[+i]);
}

export function aviso(texto, tipo = "") {
  const n = el("div", { class: `aviso ${tipo}`, text: texto });
  $("#avisos").append(n);
  setTimeout(() => n.remove(), tipo === "mal" ? 7000 : 4000);
}

// Diálogo genérico. Devuelve una promesa con el botón elegido.
export function dialogo({ titulo, cuerpo, botones = [{ texto: "Cerrar", valor: null }], ancho }) {
  const dlg = $("#dlg-general");
  dlg.innerHTML = "";
  if (ancho) dlg.style.width = ancho; else dlg.style.width = "";
  return new Promise((resolver) => {
    const cerrar = (v) => { dlg.close(); resolver(v); };
    dlg.append(
      el("div", { class: "dialogo-cabecera" }, el("h2", { text: titulo }),
        el("button", { class: "icono", "aria-label": "Cerrar", onclick: () => cerrar(null) }, "✕")),
      el("div", { class: "dialogo-cuerpo" }, cuerpo),
      el("div", { class: "dialogo-pie" }, botones.map((b) =>
        el("button", { class: `btn ${b.clase || ""}`, onclick: () => cerrar(b.valor) }, b.texto))),
    );
    dlg.onclose = () => resolver(null);
    dlg.showModal();
  });
}

export function confirmar(titulo, texto, accion = "Confirmar", peligro = true) {
  return dialogo({
    titulo, cuerpo: el("p", { text: texto }),
    botones: [{ texto: "Cancelar", valor: false }, { texto: accion, valor: true, clase: peligro ? "peligro lleno" : "primario" }],
  });
}

export function fecha(iso, conHora = true) {
  if (!iso) return "—";
  const d = new Date(iso);
  return conHora
    ? d.toLocaleString("es-MX", { dateStyle: "medium", timeStyle: "short" })
    : d.toLocaleDateString("es-MX", { dateStyle: "medium" });
}

export function tamano(b) {
  if (b >= 1048576) return `${(b / 1048576).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(b / 1024))} KB`;
}

export const ICONO = { documento: "📄", texto: "📝", imagen: "🖼️", audio: "🎧" };
export const ESTADO = { en_cola: "En cola", procesando: "Procesando", listo: "Listo", error: "Error", cancelado: "Cancelado" };
