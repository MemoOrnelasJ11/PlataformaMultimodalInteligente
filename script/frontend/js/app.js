// Arranque de la interfaz: sesión (RF001), navegación entre vistas y estado de salud.
import { api, cuandoExpireSesion } from "./api.js";
import { $, $$, aviso } from "./ui.js";
import { iniciarChat, cargarConversaciones, nuevaConversacion } from "./chat.js";
import { iniciarArchivos, cargar as cargarArchivos } from "./archivos.js";
import { iniciarMonitoreo, cargarMonitoreo, iniciarUsuarios, cargarUsuarios } from "./admin.js";

let usuario = null;
let iniciada = false;

function mostrar(vista) {
  for (const v of ["login", "registro", "password", "app"]) $(`#vista-${v}`).hidden = v !== vista;
}

async function arrancar() {
  try {
    const c = await api("/sesiones/config");
    $("#nota-registro").hidden = !c.registro_abierto;
  } catch { /* sin configuración: se deja visible */ }
  try {
    ({ usuario } = await api("/sesiones/actual"));
  } catch {
    mostrar("login");
    return;
  }
  if (usuario.debe_cambiar_password) { mostrar("password"); return; }
  entrarApp();
}

function entrarApp() {
  mostrar("app");
  const admin = usuario.perfil === "administrador";
  $$(".solo-admin").forEach((n) => (n.hidden = !admin));  // CU-001 alt. 6a
  $("#usuario-nombre").textContent = usuario.nombre;
  $("#usuario-perfil").textContent = admin ? "Administrador" : "Usuario de consulta";
  $("#avatar").textContent = usuario.nombre.trim()[0]?.toUpperCase() || "?";
  if (!iniciada) {
    iniciada = true;
    iniciarChat();
    iniciarArchivos(usuario);
    iniciarMonitoreo();
    iniciarUsuarios(usuario);
    $$(".nav button").forEach((b) => b.addEventListener("click", () => irA(b.dataset.vista)));
    $("#btn-nueva").addEventListener("click", () => { nuevaConversacion(); irA("chat"); });
    $("#btn-menu").addEventListener("click", () => $("#barra").classList.toggle("abierta"));
    document.addEventListener("pmi:vista", (e) => irA(e.detail));
    salud();
  }
  cargarConversaciones();
  irA("chat");
}

function irA(vista) {
  for (const s of $$(".vista")) s.hidden = s.id !== `vista-${vista}`;
  $$(".nav button").forEach((b) => b.classList.toggle("activo", b.dataset.vista === vista));
  $("#barra").classList.remove("abierta");
  if (vista === "archivos") cargarArchivos();
  if (vista === "monitoreo") cargarMonitoreo();
  if (vista === "usuarios") cargarUsuarios();
  if (vista === "chat") $("#entrada").focus();
}

async function salud() {
  const n = $("#salud");
  let espera = 20000;
  try {
    const s = await api("/salud");
    n.classList.toggle("ok", s.estado === "Operativo");
    n.classList.toggle("mal", false);
    $(".texto", n).textContent = s.modelo_listo
      ? (s.estado === "Operativo" ? "Modelo listo" : `Degradado: ${s.afectados.join(", ")}`)
      : "Cargando modelo…";
    if (!s.modelo_listo) espera = 3000;
  } catch {
    n.classList.add("mal");
    $(".texto", n).textContent = "Sin conexión con el servidor";
    espera = 5000;
  }
  setTimeout(salud, espera);
}

// ------------------------------------------------------------------ formularios de sesión
$("#form-login").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = new FormData(e.target);
  $("#login-error").textContent = "";
  const boton = e.target.querySelector("button");
  boton.disabled = true;
  try {
    ({ usuario } = await api("/sesiones", { metodo: "POST", json: { correo: f.get("correo"), password: f.get("password") } }));
    e.target.reset();
    if (usuario.debe_cambiar_password) mostrar("password"); else entrarApp();
  } catch (err) {
    $("#login-error").textContent = err.message;  // CU-001 exc. 4a-4c
  } finally {
    boton.disabled = false;
  }
});

$("#btn-ir-registro").addEventListener("click", () => { mostrar("registro"); $("#form-registro input").focus(); });
$("#btn-ir-login").addEventListener("click", () => mostrar("login"));

$("#form-registro").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = new FormData(e.target);
  const err = $("#registro-error");
  err.textContent = "";
  if (f.get("password") !== f.get("password2")) { err.textContent = "Las contraseñas no coinciden."; return; }
  const boton = e.target.querySelector("button[type=submit]");
  boton.disabled = true;
  try {
    ({ usuario } = await api("/sesiones/registro", { metodo: "POST",
      json: { nombre: f.get("nombre"), correo: f.get("correo"), password: f.get("password") } }));
    e.target.reset();
    aviso(`¡Bienvenido, ${usuario.nombre}!`, "ok");
    entrarApp();
  } catch (x) {
    err.textContent = x.message;
  } finally {
    boton.disabled = false;
  }
});

$("#form-password").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = new FormData(e.target);
  if (f.get("nueva") !== f.get("nueva2")) { $("#password-error").textContent = "Las contraseñas nuevas no coinciden."; return; }
  try {
    ({ usuario } = await api("/sesiones/password", { metodo: "POST", json: { actual: f.get("actual"), nueva: f.get("nueva") } }));
    e.target.reset();
    aviso("Contraseña actualizada", "ok");
    entrarApp();
  } catch (err) {
    $("#password-error").textContent = err.message;
  }
});

$("#btn-salir").addEventListener("click", async () => {
  try { await api("/sesiones", { metodo: "DELETE" }); } catch { /* ya expirada */ }
  location.reload();
});

cuandoExpireSesion(() => { aviso("Tu sesión expiró. Vuelve a ingresar.", "mal"); mostrar("login"); });
arrancar();
