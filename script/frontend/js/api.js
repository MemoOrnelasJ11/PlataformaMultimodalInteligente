// Cliente de la API REST (/api/v1). Todas las peticiones que modifican datos llevan X-PMI: 1.

export class ErrorApi extends Error {
  constructor(estado, detalle) {
    // FastAPI devuelve una lista cuando falla la validación de datos (por ejemplo, texto demasiado largo)
    const msg = typeof detalle === "string" ? detalle
      : Array.isArray(detalle) ? "Algún dato no es válido (por ejemplo, la pregunta pasa de 4 000 caracteres)."
      : (detalle?.mensaje || "Error inesperado");
    super(msg);
    this.estado = estado;
    this.detalle = detalle;
  }
}

let alExpirar = () => {};
export function cuandoExpireSesion(fn) { alExpirar = fn; }

export async function api(ruta, { metodo = "GET", json, form, crudo = false } = {}) {
  const opciones = { method: metodo, headers: {}, credentials: "same-origin" };
  if (metodo !== "GET") opciones.headers["X-PMI"] = "1";
  if (json !== undefined) {
    opciones.headers["Content-Type"] = "application/json";
    opciones.body = JSON.stringify(json);
  } else if (form) {
    opciones.body = form;
  }
  let r;
  try {
    r = await fetch(`/api/v1${ruta}`, opciones);
  } catch {
    throw new ErrorApi(0, "No hay conexión con el servidor. Revisa tu red e intenta de nuevo.");
  }
  if (crudo) return r;
  let cuerpo = null;
  try { cuerpo = await r.json(); } catch { /* sin cuerpo */ }
  if (!r.ok) {
    if (r.status === 401 && !ruta.startsWith("/sesiones")) alExpirar();
    throw new ErrorApi(r.status, cuerpo?.detail ?? `Error ${r.status}`);
  }
  return cuerpo;
}

// Lee una respuesta NDJSON en streaming y llama a `alEvento` por cada línea.
export async function consultaEnVivo(cuerpo, alEvento, senal) {
  let r;
  try {
    r = await fetch("/api/v1/consultas", {
      method: "POST", credentials: "same-origin", signal: senal,
      headers: { "Content-Type": "application/json", "X-PMI": "1" }, body: JSON.stringify(cuerpo),
    });
  } catch (e) {
    if (e.name === "AbortError") return;
    throw new ErrorApi(0, "Se perdió la conexión con el servidor.");
  }
  if (!r.ok) {
    let det = null;
    try { det = (await r.json()).detail; } catch { /* nada */ }
    if (r.status === 401) alExpirar();
    throw new ErrorApi(r.status, det || `Error ${r.status}`);
  }
  const lector = r.body.getReader();
  const deco = new TextDecoder();
  let resto = "";
  for (;;) {
    const { value, done } = await lector.read();
    if (done) break;
    resto += deco.decode(value, { stream: true });
    let i;
    while ((i = resto.indexOf("\n")) >= 0) {
      const linea = resto.slice(0, i).trim();
      resto = resto.slice(i + 1);
      if (linea) alEvento(JSON.parse(linea));
    }
  }
  if (resto.trim()) alEvento(JSON.parse(resto));
}
