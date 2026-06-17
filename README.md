# Zoho Mail Watcher

Automatización local en Python para revisar Zoho Mail gratis desde el webmail con Playwright y avisar por SMTP cuando aparezcan correos nuevos.

La contraseña de Zoho no se guarda en archivos. El primer login se hace manualmente en una ventana visible y la sesión queda persistida en `./browser_profile`.

## Requisitos

- macOS.
- Python 3.12 o superior.
- Una cuenta SMTP para enviar avisos. Puede ser Gmail, Outlook, un SMTP propio u otro proveedor. Usá una app password si tu proveedor lo permite.

## Instalación

```bash
cd /Users/ivanrodriguez/Documents/Automatizaciones/zoho-mail-agent
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
python -m playwright install chromium
```

## Configuración

```bash
cp .env.example .env
```

Editá `.env`:

```dotenv
ZOHO_INBOX_URL=https://mail.zoho.com/zm/#mail/folder/inbox
CHECK_INTERVAL_MINUTES=120
HEADLESS=false
DATABASE_PATH=./data/state.sqlite
BROWSER_PROFILE_DIR=./browser_profile
NOTIFY_TO_EMAIL=mi_email_frecuente@example.com
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_USERNAME=bot@example.com
SMTP_PASSWORD=app-password-o-password-smtp
SMTP_FROM_EMAIL=bot@example.com
SMTP_USE_TLS=true
MAX_EMAILS_TO_CHECK=20
```

`SMTP_PASSWORD` es la credencial del servicio SMTP que envía el aviso, no la contraseña de Zoho Mail web. El login de Zoho se hace manualmente.

## Uso

1. Abrí Zoho Mail y logueate manualmente:

```bash
python -m zoho_mail_watcher.cli setup-login
```

2. Marcá los correos actuales como ya vistos. Este paso evita mandar avisos por correos viejos:

```bash
python -m zoho_mail_watcher.cli run-once --mark-existing-seen
```

3. Ejecutá una revisión puntual:

```bash
python -m zoho_mail_watcher.cli run-once
```

4. Ejecutá el daemon local:

```bash
python -m zoho_mail_watcher.cli daemon
```

El intervalo lo define `CHECK_INTERVAL_MINUTES`.

## Debugging de selectores

Si Zoho cambia la UI o el scraping falla:

```bash
python -m zoho_mail_watcher.cli debug-selectors
```

El comando abre el navegador visible y muestra por consola los primeros correos detectados. Si no puede detectar filas, guarda screenshots en `./debug/`. Los logs quedan en `./logs/zoho_mail_watcher.log`.

## Comportamiento esperado

- `setup-login` abre Zoho Mail en Chromium visible usando el perfil persistente `./browser_profile`.
- Si Zoho pide login, CAPTCHA o 2FA, la automatización no intenta evadirlo. Mostrará: `Iniciá sesión manualmente y luego volvé a ejecutar`.
- `run-once --mark-existing-seen` guarda los correos visibles en SQLite sin enviar notificaciones.
- `run-once` compara contra SQLite y solo avisa por correos no vistos.
- Cada correo se identifica con `sha256(sender + subject + date + snippet)`.
- La notificación SMTP incluye remitente, asunto, fecha, snippet y link a Zoho Mail. No incluye el contenido completo del correo.

## Grafo LangGraph

El flujo de una revisión usa estos nodos:

```text
load_state
open_zoho
ensure_logged_in
scrape_inbox
filter_new_messages
send_notifications
persist_seen_messages
finish
```

Estado principal:

- `started_at`
- `raw_messages`
- `new_messages`
- `notifications_sent`
- `errors`
- `run_status`

## Tests

```bash
source .venv/bin/activate
python -m pytest
```

Los tests cubren fingerprinting, persistencia SQLite y envío SMTP mockeado.

## launchd en macOS

Este ejemplo ejecuta `run-once` cada 7200 segundos. Reemplazá `/Users/ivanrodriguez/Documents/Automatizaciones/zoho-mail-agent` si movés el proyecto.

Guardalo como:

```bash
~/Library/LaunchAgents/com.local.zoho-mail-watcher.plist
```

Contenido:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.local.zoho-mail-watcher</string>

  <key>WorkingDirectory</key>
  <string>/Users/ivanrodriguez/Documents/Automatizaciones/zoho-mail-agent</string>

  <key>ProgramArguments</key>
  <array>
    <string>/Users/ivanrodriguez/Documents/Automatizaciones/zoho-mail-agent/.venv/bin/python</string>
    <string>-m</string>
    <string>zoho_mail_watcher.cli</string>
    <string>run-once</string>
  </array>

  <key>StartInterval</key>
  <integer>7200</integer>

  <key>RunAtLoad</key>
  <true/>

  <key>StandardOutPath</key>
  <string>/Users/ivanrodriguez/Documents/Automatizaciones/zoho-mail-agent/logs/launchd.out.log</string>

  <key>StandardErrorPath</key>
  <string>/Users/ivanrodriguez/Documents/Automatizaciones/zoho-mail-agent/logs/launchd.err.log</string>
</dict>
</plist>
```

Cargar el agente:

```bash
launchctl unload ~/Library/LaunchAgents/com.local.zoho-mail-watcher.plist 2>/dev/null || true
launchctl load ~/Library/LaunchAgents/com.local.zoho-mail-watcher.plist
launchctl start com.local.zoho-mail-watcher
```

Ver logs:

```bash
tail -f logs/zoho_mail_watcher.log logs/launchd.out.log logs/launchd.err.log
```

Antes de activar `launchd`, ejecutá al menos una vez:

```bash
python -m zoho_mail_watcher.cli setup-login
python -m zoho_mail_watcher.cli run-once --mark-existing-seen
```
