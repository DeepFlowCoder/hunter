"""Human labels for presentation only; stored values and evidence stay unchanged."""
import datetime
import math
import re

try:
    import providers
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import providers

MONTHS = ('ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic')
WEEKDAYS = ('lun', 'mar', 'mié', 'jue', 'vie', 'sáb', 'dom')
LANES = {'strategy-ops': 'Estrategia y operaciones', 'program-ops': 'Gestión de programas',
         'ai-adjacent': 'Tecnología aplicada', 'ai-fde': 'Inteligencia artificial aplicada',
         'program-strategy-ops': 'Programas y operaciones', 'adjacent': 'Puestos afines',
         'primary': 'Puestos principales', 'ai-deployment': 'Implementación de inteligencia artificial',
         'ai-transformation': 'Transformación con inteligencia artificial',
         'marketplace-ops': 'Operaciones de plataformas de compraventa'}
MODELS = {model: info['name'] for model, info in providers.CATALOG.items()}


def n(count, one, many):
    """'1 vacante', '3 vacantes': the count with its noun in the right number."""
    return f'{count} {one if count == 1 else many}'


def rate(screened, n):
    """The app's one rate format: «5 de 20 (25 %)», with a non-breaking space before the percent sign."""
    if not n:
        return "sin postulaciones"
    return f"{screened} de {n} ({round(100 * screened / n)}\u00a0%)"


def cents(value):
    """Cost per use in whole cents, rounded up so an estimate never understates a charge: '3 ¢', '< 1 ¢' under one cent."""
    if value is None:
        return 'sin precio'
    scaled = round(float(value) * 100, 8)
    return f'{math.ceil(scaled)} ¢' if scaled >= 1 else '< 1 ¢'


def usd(value):
    """A dollar amount as typed in forms and read in sentences: US$1.25."""
    cents = math.ceil(round(float(value) * 100, 8))  # up, like money(): an estimate never understates a charge
    return f'US${cents / 100:,.2f}'


def date(value):
    """Dates in text, never form values. Unknown or absent dates do not leak raw strings."""
    try:
        day = datetime.date.fromisoformat(str(value)[:10])
    except (ValueError, TypeError):
        return 'sin fecha'
    return f'{day.day} {MONTHS[day.month - 1]} {day.year}'


def short_date(value):
    """«24 nov»: a day without its year, for lists where the year is clutter; unknown dates say «sin fecha»."""
    try:
        day = datetime.date.fromisoformat(str(value)[:10])
    except (ValueError, TypeError):
        return 'sin fecha'
    return f'{day.day} {MONTHS[day.month - 1]}'


def mail_date(entry):
    """«entrevista el jue 3 dic, 10:00 CST» or «plazo el jue 10 dic»: a date a mail named, its hour as written.

    A day that close says more by its weekday than by its year; the hour keeps the mail's own zone, never converted."""
    try:
        day = datetime.date.fromisoformat(str(entry.get('date'))[:10])
    except (ValueError, TypeError):
        return 'sin fecha'
    what = {'interview': 'entrevista', 'deadline': 'plazo'}.get(entry.get('on'), 'fecha')
    return (f"{what} el {WEEKDAYS[day.weekday()]} {day.day} {MONTHS[day.month - 1]}"
            + (f", {entry['time']}" if entry.get('time') else ''))


def related_cap(result):
    """Whether a CONSIDER verdict comes from the profile's related-role cap rather than the score. triage adds the
    cap only to a score at or over the apply threshold, so a capped role is never below it."""
    return any(delta['name'] == 'adjacent_lane_cap' for delta in result['deltas'])


def referral_reason(result):
    """Why a CONSIDER verdict needs a confirmed referral, as the clause after "because"."""
    if related_cap(result):
        return 'tu perfil lo lista como puesto afín'
    return 'este puntaje está por debajo del umbral de postular de tu perfil'


def referral_requirement(result):
    return f'Necesitas una referencia confirmada para postular porque {referral_reason(result)}.'


def referral_confirmed(result):
    return f'Tu referencia está confirmada, así que puedes postular aunque {referral_reason(result)}.'


def lane(value):
    return LANES.get(value, 'Otros puestos')


def own_label(prof, name=''):
    """What the person called a profile: the words they typed in Bienvenida (`label`), else its file name made readable."""
    typed = str((prof or {}).get('label') or '').strip()
    return typed or str(name or '').strip().replace('-', ' ').replace('_', ' ').capitalize()


def own_labels():
    """{profile name: what the person calls it}; built once by a caller that names many roles."""
    try:
        import triage
    except ImportError:  # pragma: no cover - exercised when imported as a package
        from tooling import triage
    return {n: own_label(prof, n) for n, prof in triage.load_profiles() if n}


def profile(value, labels=None):
    """A result's profile name as a person reads it: a shipped example's Spanish name, else the name they gave it."""
    if value in LANES:
        return LANES[value]
    return (own_labels() if labels is None else labels).get(value) or 'Tu búsqueda'


def money(value):
    """Round up to cents for review estimates without understating a possible charge."""
    if value is None:
        return 'precio no disponible'
    cents = math.ceil(round(float(value) * 100, 8))
    if not cents:
        return 'sin gasto'
    dollars, remainder = divmod(cents, 100)
    parts = []
    if dollars:
        parts.append(f'{dollars} {"dólar" if dollars == 1 else "dólares"}')
    if remainder:
        parts.append(f'{remainder} {"centavo" if remainder == 1 else "centavos"}')
    return ' con '.join(parts) + ' de dólar' if not dollars else ' con '.join(parts) + ' estadounidenses'


def sentence(text):
    for key, label in LANES.items():
        text = text.replace(key, label)
    return text.replace('al carril ', 'a los puestos de ').replace('Mi perfil', 'Lo que busco')


VARIANTS = {'Program-Regulated': 'CV para programas y operaciones',
            'Process-Improvement': 'CV para mejora de procesos',
            'AI-Change': 'CV para transformación con inteligencia artificial',
            'AI-Builder': 'CV para tecnología aplicada', 'Data-GTM': 'CV para datos y negocio'}


def document(value):
    """Describe generated files; preserve a person's own filenames without folders."""
    name = str(value).rsplit('/', 1)[-1]
    stem, _, extension = name.rpartition('.')
    kind = 'PDF' if extension.lower() == 'pdf' else 'editable'
    version = re.search(r'_v([0-9]+)$', stem)
    suffix = f' · versión {version[1]}' if version else ''
    sent = re.search(r'_enviado(_v[0-9]+)?$', stem)
    if stem == 'cambios':
        return 'Registro de cambios'
    if stem.startswith('CV_'):
        return f'CV enviado{suffix} · {kind}' if sent else f'CV de esta vacante{suffix} · {kind}'
    if stem.startswith('CoverLetter_'):
        return f'Nota enviada{suffix} · {kind}' if sent else f'Nota de presentación{suffix} · {kind}'
    if str(value).startswith('Prep/') and date(stem[:10]) != 'sin fecha':
        return f'Preparación de entrevista · {date(stem[:10])} · {kind}'
    if stem == 'maestro':
        return f'CV maestro · {kind}'
    if stem in VARIANTS:
        return f'{VARIANTS[stem]} · {kind}'
    if len(name) > 10 and date(name[:10]) != 'sin fecha':
        return f'Documento enviado · {date(name[:10])} · {kind}'
    return name
