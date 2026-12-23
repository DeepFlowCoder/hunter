# La app en tu teléfono (Tailscale, solo tu red) — se configura una vez

La app sigue escuchando **solo en 127.0.0.1 de tu Mac**. Para abrirla desde tu
teléfono, Tailscale la alcanza dentro de tu red privada: nada se abre a
internet y ningún otro dispositivo la ve. Los comandos de Tailscale **los
corres tú**, una vez; la app nunca los ejecuta ni cambia tu tailnet.

## 1. Revisa qué está servido ya (importante)

Un `tailscale serve` anterior quedó sirviendo de más en esta Mac. Antes de
agregar nada, mira qué está expuesto hoy:

```sh
tailscale serve status
```

Si aparece algo que no reconoces (otros puertos, otros servicios), apágalo
tú antes de seguir. Para quitar un servicio concreto, por ejemplo el 443:

```sh
tailscale serve --https=443 off
```

(`tailscale serve --help` muestra la sintaxis exacta de tu versión; algunas
cambian el orden de las opciones.)

## 2. Sirve solo esta app, solo en tu tailnet

```sh
tailscale serve --bg 18094
```

Esto publica `https://<tu-mac>.<tu-cola>.ts.net` hacia el 127.0.0.1:18094 de la
app. Comprueba que quedó como esperabas:

```sh
tailscale serve status
```

It must list **only** port 18094. The address it prints, without `https://`, is
your Mac's full tailnet name; `tailscale status` shows only its first part.

**Si ya lo habías apuntado al 8094** (versiones anteriores de Hunter), vuelve a
apuntarlo; el 8094 es de otro programa (finco):

```sh
tailscale serve --https=443 off
tailscale serve --bg 18094
tailscale serve status
```

El teléfono emparejado sigue valiendo si el nombre de tu Mac no cambia; si la
página no abre, empareja de nuevo desde Ajustes → Teléfono.

**Nunca uses `tailscale funnel`**: eso sí abriría la app a todo internet.

## 3. Turn access on in the app

1. Open the app → **Ajustes → Teléfono**.
2. Type your Mac's full tailnet name, the address `tailscale serve status`
   printed in step 2 without `https://` (`mac-ejemplo.colas-alfa.ts.net`), and
   press **Encender**. The tailnet's name alone (`colas-alfa.ts.net`) is
   refused: no device answers there, so its QR would open nothing.
3. **Emparejar teléfono (QR y código de un solo uso)**: point the phone's camera at the
   code. The link expires after five minutes and is spent on first use, right
   or wrong; if it fails, ask for another. **Volver a Teléfono** goes back to
   Ajustes → Teléfono, which lists the paired phone.

A paired phone gets the same screens and buttons as the browser, with five
tabs at the bottom (no Apagar: Hunter shuts down only from the Mac). The app
accepts only the exact name you configured; any other `Host` header is refused.

## Staying paired, and pairing inside the home-screen app

Pairing gives the phone its own credential: a random 32-byte value kept only
in the phone's cookie (`HttpOnly; Secure; SameSite=Strict`, 90 days). The Mac
stores only its SHA-256 with an id, a label (iPhone, iPad…), the pairing date
and the last day it was used, in `data/phone.json`. Hunter restarting or
updating loses the in-memory sessions, but the next request from the phone
presents its credential on the paired tailnet Host and gets a new session with
the same CSRF and Origin rules. A device not used for 90 days expires;
`last_seen` is written at most once a day, and that write also renews the
cookie's 90 days. The credential is accepted only on the tailnet Host, never
on the Mac's own address. The device list stays on this Mac: `phone.json` is
one of `datos_zip.MACHINE_FILES`, so Tus datos never exports or imports it.

Safari and the iPhone's home-screen app keep **separate cookies**, so each must
be paired on its own. In Safari the QR does it. In the home-screen app, open
the app (it shows «Emparejar este teléfono») and type the 8-digit code the Mac
shows beside the QR (Ajustes → Teléfono → Emparejar teléfono). The QR and the
code are the same single-use pairing: either one spends both, the code is also
spent after 5 wrong tries, and both expire after five minutes.

## Apagar o desvincular

- **Desvincular** next to a device (Ajustes → Teléfono): that phone's sessions and
  credential stop working; the others stay.
- **Desvincular todos** (Ajustes → Teléfono, shown once a phone is paired): every
  paired device is dropped; pair again whenever you like.
- **Apagar acceso** (Ajustes → Teléfono): the app answers only on this Mac again
  and every paired device is dropped, so turning it on again needs a new pairing.
- To stop serving the port on the tailnet: `tailscale serve --https=443 off`.

## El aviso diario

Entre semana, al terminar la búsqueda de las 6:30 llega **una** notificación:
«Va bien · 2 decisiones · 1 respondió · Entrevista: Kiln». Sábado y domingo no
hay aviso. No hay nada que configurar; vive en `tooling/daily_notice.py` y lo
manda el horario diario.
