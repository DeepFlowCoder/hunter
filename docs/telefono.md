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
3. **Emparejar teléfono (QR de un solo uso)**: point the phone's camera at the
   code. The link expires after five minutes and is spent on first use, right
   or wrong; if it fails, ask for another.

The phone is paired with a session like your browser's: same screens, same
buttons, five tabs at the bottom (no Apagar: Hunter shuts down only from the Mac). La app solo acepta el nombre
exacto que configuraste; cualquier otro encabezado `Host` se rechaza igual que
antes.

## Apagar o desvincular

- **Desvincular teléfono** (Ajustes → Teléfono): sus sesiones dejan de abrir la app;
  empareja de nuevo cuando quieras.
- **Apagar acceso** (Ajustes → Teléfono): la app vuelve a responder solo en esta Mac.
- Para dejar de servir el puerto en la tailnet: `tailscale serve --https=443 off`.

## El aviso diario

Entre semana, al terminar la búsqueda de las 6:30 llega **una** notificación:
«Va bien · 2 decisiones · 1 respondió · Entrevista: Kiln». Sábado y domingo no
hay aviso. No hay nada que configurar; vive en `tooling/daily_notice.py` y lo
manda el horario diario. En el teléfono, la misma frase es lo primero que ves
al abrir la **Conversación**.
