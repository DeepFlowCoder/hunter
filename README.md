# Hunter

**Hunter es un copiloto de búsqueda de empleo que corre en tu propia Mac.** Encuentra
vacantes en tableros públicos, las califica contra tu perfil, te prepara para cada paso
y te muestra cómo va tu búsqueda. Tus datos se quedan en tu computadora.

Es gratis y de código abierto (licencia MIT). No tiene relación con hunter.io, el
buscador de correos para ventas.

## Lo que hace

- **Busca** en tableros públicos de Greenhouse, Lever, Ashby, Workday y otros, y en los
  sitios de empleo de las empresas que tú eliges. Nunca abre linkedin.com: LinkedIn entra
  solo por los correos de tus alertas y por tu exportación oficial de contactos.
- **Califica cada vacante contra tu perfil** antes de gastar esfuerzo en ella. Por debajo
  del puntaje mínimo no te deja postular, salvo con una recomendación confirmada.
- **Te prepara**: CV y nota de presentación a partir de tu CV maestro, y entrevistas de
  práctica con tus propias historias.
- **Te muestra cómo va**: qué decidir hoy, qué espera respuesta y qué se atoró.

## Lo que nunca hace

- **Nunca envía sin tu permiso**: ningún mensaje ni seguimiento sale solo. Hoy llena la página
  oficial de la empresa y la deja lista, y tú presionas Enviar. En la ventana de Hunter puedes guardar
  un permiso por vacante (una vez, tras ver lo que saldría) para cuando Hunter pueda enviar con él;
  mientras tanto el clic sigue siendo tuyo.
- No inventa logros: todo lo que dice tu CV sale de tu CV maestro.
- No sube tus datos a ningún servidor. No hay cuentas ni nube de Hunter.

## Qué sale de tu Mac

Nada, salvo lo que tú autorizas con tu **propia llave** de un modelo de IA (Anthropic o
DeepSeek, a elegir por uso en *Ajustes → Claude y gastos*). Hunter funciona sin ninguna
llave: califica solo con reglas. Si pones una, cada pantalla dice qué empresa recibe qué
texto, y hay un tope diario de gasto. Las llaves viven en el Llavero de tu Mac, nunca en
un archivo. Las grabaciones de entrevistas no salen de tu computadora.

If you pair an iPhone and upload your own Apple notice key (optional, Ajustes → Teléfono, box «Avisos en el
iPhone»), your Mac sends a notice to `api.push.apple.com` every weekday. That notice only says «Hunter tiene
algo para ti»: neither the day's sentence nor anything from your search travels through Apple; the iPhone asks
your Mac for it over your private Tailscale network. What Apple receives is the iPhone's notice address and that text.

Gmail es opcional, de solo lectura y con tu propio proyecto de Google: la guía paso a paso
está dentro de la app y en [`docs/gmail.md`](docs/gmail.md).

## Install

Requires macOS 12 or later, Apple silicon or Intel.

Download Hunter from the [download page](https://deepflowcoder.github.io/hunter/download/): pick
the file for your Mac (Apple chip or Intel), drag Hunter to Applications and follow the page's three
steps for the first open. Or build it yourself, with the Xcode command line tools
(`xcode-select --install`):

```sh
git clone https://github.com/DeepFlowCoder/hunter.git
cd hunter
sh tooling/empaquetar.sh      # builds dist/Hunter.app with its own Python
```

Hunter.app is not signed with an Apple certificate. On macOS Sequoia (15), open it with a double click,
press **Listo** (Done), then go to *Ajustes del Sistema → Privacidad y seguridad → Seguridad → Abrir igualmente*
(System Settings → Privacy & Security → Security → Open Anyway). The full steps and daily use are in
[`docs/compartir.md`](docs/compartir.md) and [`docs/app.md`](docs/app.md).

The first time you open it, Hunter offers to bring the data you exported from another Hunter or
to start from scratch; starting from scratch opens the Bienvenida, which asks what you look for,
in which country and in which cities. Your data lives in `~/Library/Application Support/Mi búsqueda/`.

## Para quien quiere entender o aportar

| Qué | Dónde |
|---|---|
| La idea y la visión del producto | [`STRATEGY.md`](STRATEGY.md), [`docs/methodology.md`](docs/methodology.md) |
| Cómo se califica una vacante | [`docs/rubric.md`](docs/rubric.md) |
| Descubrimiento de vacantes | [`docs/discovery.md`](docs/discovery.md) |
| Architecture and modules | [`docs/architecture.md`](docs/architecture.md) |
| Notas para quien programa | [`AGENTS.md`](AGENTS.md) |

Las pruebas no usan internet ni datos reales: `python3 -m pytest -q` (necesita Python 3,
`PyYAML` y `openpyxl`; ver `requirements.txt`).

## Licencia

MIT, ver [`LICENSE`](LICENSE).

## Contributing

Outside contributions are welcome under a few rules (no personal data, an issue first for big changes, pull requests
raised through no-mistakes): see [`CONTRIBUTING.md`](CONTRIBUTING.md). Report vulnerabilities privately, as
[`SECURITY.md`](SECURITY.md) explains.
