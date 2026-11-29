#!/bin/bash
# Arranca la plataforma y la publica en internet con Cloudflare Tunnel (gratis, sin cuenta),
# igual que el bot del sindicato. Muestra el link https://….trycloudflare.com y un código QR.
# Mientras corra, la Mac no se duerme. Ctrl+C lo detiene todo.
set -e
cd "$(dirname "$0")"
if ! command -v cloudflared >/dev/null; then
  if command -v brew >/dev/null; then echo "Instalando cloudflared…"; brew install cloudflared
  else echo "Instala cloudflared:  brew install cloudflared"; exit 1; fi
fi
# Primera vez (o si cambiaron las dependencias): instala todo automáticamente.
if [ ! -x .venv/bin/python ] || [ ! -f .venv/.instalado ] || [ requirements.txt -nt .venv/.instalado ]; then
  echo "Primera ejecución: instalando la plataforma…"
  ./instalar.sh || exit 1
fi
PUERTO=$(grep -E '^PUERTO=' .env 2>/dev/null | cut -d= -f2)
PUERTO=${PUERTO:-8010}
LOG_DIR="${TMPDIR:-/tmp}/pmi"
mkdir -p "$LOG_DIR"

cleanup() {
  echo -e "\nDeteniendo…"
  [ -n "$TUNNEL_PID" ] && kill "$TUNNEL_PID" 2>/dev/null || true
  [ -n "$SERVER_PID" ] && kill "$SERVER_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

caffeinate -dimsu -w $$ &   # evita que la Mac se duerma

# 1) Servidor (si ya corre, se reutiliza)
if curl -s "localhost:$PUERTO/api/v1/salud" >/dev/null 2>&1; then
  echo "El servidor ya estaba corriendo; lo reutilizo."
else
  echo "Arrancando servidor…"
  ./iniciar.sh > "$LOG_DIR/servidor.log" 2>&1 &
  SERVER_PID=$!
fi

echo -n "Cargando modelo"
for i in $(seq 1 300); do
  SALUD=$(curl -s "localhost:$PUERTO/api/v1/salud" || true)
  if echo "$SALUD" | grep -q '"modelo_listo":true'; then echo " ✓"; break; fi
  if echo "$SALUD" | grep -q '"modelo_error":"'; then
    echo; echo "✗ El modelo no pudo cargar. Últimas líneas del registro:"
    tail -15 databases/monitoreo/pmi.log; exit 1
  fi
  if [ -n "$SERVER_PID" ] && ! kill -0 "$SERVER_PID" 2>/dev/null; then
    echo; echo "El servidor se detuvo. Revisa $LOG_DIR/servidor.log"; exit 1
  fi
  echo -n "."; sleep 1
done

# 2) Túnel de Cloudflare (http2 aguanta mejor redes que bloquean UDP/QUIC)
echo "Abriendo túnel de Cloudflare…"
cloudflared tunnel --no-autoupdate --protocol http2 --url "http://localhost:$PUERTO" > "$LOG_DIR/tunel.log" 2>&1 &
TUNNEL_PID=$!

URL=""
for i in $(seq 1 60); do
  URL=$(grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' "$LOG_DIR/tunel.log" | head -1)
  [ -n "$URL" ] && break
  sleep 1
done
[ -z "$URL" ] && { echo "No se pudo abrir el túnel. Revisa $LOG_DIR/tunel.log"; exit 1; }

echo "$URL" > "$LOG_DIR/url.txt"
echo
echo "════════════════════════════════════════════════════════"
echo "  PMI publicada en:  $URL"
echo "════════════════════════════════════════════════════════"
.venv/bin/python -c "
import qrcode, sys
q = qrcode.QRCode(border=1); q.add_data(sys.argv[1]); q.print_ascii(invert=True)
" "$URL"
echo "Ábrelo desde otra computadora o escanea el QR. (El link puede tardar ~30 s en responder la primera vez.)"
echo "Cualquiera con el link puede crear su cuenta («Crear cuenta») y usarla; cada quien ve solo lo suyo."
echo "Deja esta ventana abierta y la Mac conectada a la corriente. Ctrl+C para detener."
wait "$TUNNEL_PID"
