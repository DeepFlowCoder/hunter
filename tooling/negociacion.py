"""Negotiation coach, code only: the offer's terms read by rules and confirmed by the person,
compared with the figures they already gave Hunter, and a message whose every figure code inserts.

No model reads the offer here. The person confirms each term before anything is compared, and chooses the ask.
"""
import datetime
import re

try:
    import salary_text
except ImportError:
    from tooling import salary_text

CURRENCIES = ('MXN', 'USD', 'EUR')
PERIODS = {'month': 'al mes', 'year': 'al año'}
_PAY_WORD = re.compile(r'(?i)salary|salario|sueldo|compensation|compensaci')
_SENTENCES = re.compile(r'(?<=[.!?])\s+|\n+')
_BONUS = re.compile(r'(?i)(\d{1,3})\s*%\s*(?:annual\s+|target\s+)?bonus|bono[^.\n]{0,30}?(\d{1,3})\s*%')
_AGUINALDO = re.compile(r'(?i)(\d{1,2})\s*(?:d[ií]as\s+de\s+aguinaldo|days\s+(?:of\s+)?aguinaldo)')
_VACATION = re.compile(r'(?i)(\d{1,2})\s*(?:d[ií]as\s+(?:de\s+)?vacaciones|vacation\s+days|days\s+of\s+(?:paid\s+)?(?:vacation|pto))')
_REPLY = re.compile(r'(?i)(?:reply|respond|response|respuesta|responder|antes\s+del)[^.\n]{0,25}?(\d{4}-\d{2}-\d{2})')
_START = re.compile(r'(?i)(?:start|starting|begin|inicio|iniciar|empezar|incorporaci[oó]n)[^.\n]{0,25}?(\d{4}-\d{2}-\d{2})')
_EQUITY = re.compile(r'(?i)\d[\d,]*\s*(?:RSUs?|stock\s+options?|options?|shares|acciones|opciones)')


def _sentence_around(text, match):
    start = max(text.rfind('\n', 0, match.start()), text.rfind('. ', 0, match.start()))
    end_candidates = [i for i in (text.find('\n', match.end()), text.find('. ', match.end())) if i != -1]
    return text[start + 1 if start != -1 else 0:min(end_candidates) + 1 if end_candidates else len(text)].strip()


def extract_terms(text):
    """{field: {'value', 'quote'}} for each term the rules find in the offer's words, quote verbatim."""
    found = {}
    for sentence in _SENTENCES.split(text):
        if not _PAY_WORD.search(sentence):
            continue
        amounts = salary_text.extract_comp(sentence)
        currency = salary_text._comp_currency(sentence)
        if not amounts or currency not in CURRENCIES:
            continue
        period = 'month' if salary_text._MONTHLY_RE.search(sentence) else 'year' if salary_text._ANNUAL_RE.search(sentence) else ''
        found['base'] = {'value': {'amount': amounts[0], 'currency': currency, 'period': period}, 'quote': sentence.strip()}
        break
    for field, rx in (('bonus_pct', _BONUS), ('aguinaldo_days', _AGUINALDO), ('vacation_days', _VACATION), ('reply_by', _REPLY)):
        m = rx.search(text)
        if m:
            raw = next(g for g in m.groups() if g)
            found[field] = {'value': raw if field == 'reply_by' else int(raw), 'quote': _sentence_around(text, m)}
    equity = _EQUITY.search(text)
    if equity:
        found['equity'] = {'value': ' '.join(equity.group(0).split()), 'quote': _sentence_around(text, equity)}
    start = _START.search(text)
    if start:
        found['start_date'] = {'value': start.group(1), 'quote': _sentence_around(text, start)}
    return found


def _number(raw, name, low, high):
    try:
        value = float(str(raw).replace(',', '').strip())
    except ValueError:
        raise ValueError(f'{name}: escribe un número.') from None
    if not low <= value <= high:
        raise ValueError(f'{name}: debe estar entre {low:g} y {high:g}.')
    return value


def confirm(form):
    """The person's confirmed terms from the confirmation form; ValueError names the field that is wrong."""
    if form.get('base_currency') not in CURRENCIES or form.get('base_period') not in PERIODS:
        raise ValueError('Elige la moneda y si el sueldo base es al mes o al año.')
    terms: dict = {'base': {'amount': _number(form.get('base_amount', ''), 'Sueldo base', 1, 100_000_000),
                      'currency': form['base_currency'], 'period': form['base_period']}}
    for field, label, high in (('bonus_pct', 'Bono (%)', 200), ('aguinaldo_days', 'Aguinaldo (días)', 90), ('vacation_days', 'Vacaciones (días)', 90)):
        if form.get(field, '').strip():
            terms[field] = int(_number(form[field], label, 0, high))
    for field, label in (('reply_by', 'Fecha límite'), ('start_date', 'Fecha de inicio')):
        value = form.get(field, '').strip()
        if value:
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
                raise ValueError(f'{label}: usa el formato AAAA-MM-DD.')
            terms[field] = value
    equity = ' '.join(form.get('equity', '').split())
    if equity:
        if len(equity) > 60:
            raise ValueError('Acciones: descríbelas en pocas palabras.')
        terms['equity'] = equity
    return terms


def yearly(base):
    return base['amount'] * (12 if base['period'] == 'month' else 1)


def money(amount, currency):
    return f'{currency} {amount:,.0f}'


def term_rows(terms, date=lambda iso: iso):
    """Every confirmed term as {label, offer, yearly}: `offer` is how the offer states it, `yearly` its worth per year in
    the offer's currency (never converted) or None when it is not money. A bonus is a share of the base; the aguinaldo
    is days of the base's daily pay, a year taken as 365 days."""
    base = terms['base']
    year = yearly(base)
    rows = [{'label': 'Sueldo base', 'offer': f'{money(base["amount"], base["currency"])} {PERIODS[base["period"]]}', 'yearly': year}]
    if 'bonus_pct' in terms:
        rows.append({'label': 'Bono', 'offer': f'{terms["bonus_pct"]} % del sueldo base', 'yearly': year * terms['bonus_pct'] / 100})
    if 'aguinaldo_days' in terms:
        rows.append({'label': 'Aguinaldo', 'offer': f'{terms["aguinaldo_days"]} días de sueldo', 'yearly': year / 365 * terms['aguinaldo_days']})
    if 'vacation_days' in terms:
        rows.append({'label': 'Vacaciones', 'offer': f'{terms["vacation_days"]} días al año', 'yearly': None})
    if 'equity' in terms:
        rows.append({'label': 'Acciones u opciones', 'offer': terms['equity'], 'yearly': None})
    for field, label in (('start_date', 'Inicio'), ('reply_by', 'Responder antes de')):
        if field in terms:
            rows.append({'label': label, 'offer': date(terms[field]), 'yearly': None})
    return rows


def days_to_reply(terms, today):
    """Whole days from `today` to the confirmed reply-by date (negative once it passed); None without one."""
    if 'reply_by' not in terms:
        return None
    return (datetime.date.fromisoformat(terms['reply_by']) - datetime.date.fromisoformat(today)).days


def ask_line(terms, ask, date=lambda iso: iso):
    """One line comparing the chosen ask with the offer: «840,000 al año, 12.9 % sobre la oferta»."""
    if ask['kind'] == 'base':
        offer = yearly(terms['base'])
        asked = ask['amount'] * (12 if terms['base']['period'] == 'month' else 1)
        return f'{asked:,.0f} al año, {100 * (asked - offer) / offer:.1f} % sobre la oferta'
    if ask['kind'] == 'vacation':
        more = ask['days'] - terms.get('vacation_days', 0)
        return f'{ask["days"]} días' + (f', {more} más que la oferta' if 'vacation_days' in terms else '')
    line = f'hasta el {date(ask["until"])}'
    if 'reply_by' in terms:
        line += f', {(datetime.date.fromisoformat(ask["until"]) - datetime.date.fromisoformat(terms["reply_by"])).days} días más'
    return line


def comparison(terms, *, floor=None, target=None, posting=None, others=()):
    """Offer base against each reference the person already has, in the offer's own currency and per year.

    Each reference is {label, yearly, currency}. One in another currency is listed but never converted:
    Hunter has no exchange rate. -> rows {label, yearly, currency, comparable, gap_pct} where gap_pct is
    how much the offer is above (+) or below (-) that reference.
    """
    base = terms['base']
    offer = yearly(base)
    refs = [('Tu mínimo', floor), ('Lo que dijiste que buscas', target), ('Lo que publicó la vacante', posting)]
    refs += [(label, ref) for label, ref in others]
    rows = []
    for label, ref in refs:
        if not ref or not ref.get('yearly'):
            continue
        comparable = ref['currency'] == base['currency']
        rows.append({'label': label, 'yearly': ref['yearly'], 'currency': ref['currency'], 'comparable': comparable,
                     'gap_pct': round(100 * (offer - ref['yearly']) / ref['yearly']) if comparable else None})
    return rows


def posting_pay(jd_text):
    """The posting's own pay words and figure, by rules: {quote, yearly, currency} or None."""
    for sentence in _SENTENCES.split(jd_text or ''):
        amounts = salary_text.extract_comp(sentence)
        currency = salary_text._comp_currency(sentence)
        if amounts and currency in CURRENCIES and _PAY_WORD.search(sentence):
            figure = max(amounts)
            if salary_text._MONTHLY_RE.search(sentence):
                figure *= 12
            return {'quote': sentence.strip()[:300], 'yearly': figure, 'currency': currency}
    return None


ASKS = {'base': 'Subir el sueldo base', 'vacation': 'Más días de vacaciones', 'time': 'Más tiempo para responder'}


def ask_from(form, terms):
    """The person's chosen ask, validated against the confirmed terms."""
    kind = form.get('ask')
    if kind not in ASKS:
        raise ValueError('Elige qué quieres pedir.')
    if kind == 'base':
        figure = _number(form.get('ask_amount', ''), 'Sueldo que pides', 1, 100_000_000)
        if figure <= terms['base']['amount']:
            raise ValueError('El sueldo que pides debe ser mayor que el de la oferta.')
        return {'kind': kind, 'amount': figure}
    if kind == 'vacation':
        days = int(_number(form.get('ask_days', ''), 'Días de vacaciones que pides', 1, 90))
        if days <= terms.get('vacation_days', 0):
            raise ValueError('Los días que pides deben ser más que los de la oferta.')
        return {'kind': kind, 'days': days}
    until = form.get('ask_until', '').strip()
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', until):
        raise ValueError('Fecha para responder: usa el formato AAAA-MM-DD.')
    if terms.get('reply_by') and until <= terms['reply_by']:
        raise ValueError('La nueva fecha debe ser posterior a la de la oferta.')
    return {'kind': kind, 'until': until}


def ask_figures(terms, ask):
    """Every figure the message will carry, as the text code inserts it; the one list a model's draft is checked against."""
    base = terms['base']
    out = [money(base['amount'], base['currency'])]
    if ask['kind'] == 'base':
        out.append(money(ask['amount'], base['currency']))
    elif ask['kind'] == 'vacation':
        out += [str(ask['days'])] + ([str(terms['vacation_days'])] if 'vacation_days' in terms else [])
    else:
        out.append(ask['until'])
    return out


def message(terms, ask, *, company, title, lang='es'):
    """The template message. Every figure is inserted by code; the person copies and sends it themself."""
    base = terms['base']
    amount = money(base['amount'], base['currency'])
    per = PERIODS[base['period']] if lang == 'es' else {'month': 'per month', 'year': 'per year'}[base['period']]
    if lang == 'es':
        opening = (f'Hola, muchas gracias por la oferta para {title} en {company}. Me entusiasma la posibilidad de unirme al equipo.')
        if ask['kind'] == 'base':
            body = (f'Revisé las condiciones con cuidado. Para poder aceptar, ¿podríamos revisar el sueldo base de {amount} {per} '
                    f'a {money(ask["amount"], base["currency"])} {per}?')
        elif ask['kind'] == 'vacation':
            body = f'Para poder aceptar, ¿podríamos revisar los días de vacaciones a {ask["days"]} al año?'
        else:
            body = f'Para decidir con calma, ¿podría darme hasta el {ask["until"]} para responder?'
        return f'{opening}\n\n{body}\n\nQuedo atento. Gracias de nuevo.'
    opening = f'Hello, thank you for the offer for the {title} role at {company}. I am excited about joining the team.'
    if ask['kind'] == 'base':
        body = (f'I reviewed the terms carefully. To accept, could we revisit the base salary of {amount} {per} '
                f'to {money(ask["amount"], base["currency"])} {per}?')
    elif ask['kind'] == 'vacation':
        body = f'To accept, could we revisit vacation to {ask["days"]} days per year?'
    else:
        body = f'To decide with care, could I have until {ask["until"]} to reply?'
    return f'{opening}\n\n{body}\n\nLooking forward to your reply. Thank you again.'


def call_script(terms, ask, *, company, lang='es'):
    """A short outline for the phone call, from the same figures as the message; code inserts every one."""
    base = terms['base']
    amount = money(base['amount'], base['currency'])
    per = PERIODS[base['period']] if lang == 'es' else {'month': 'per month', 'year': 'per year'}[base['period']]
    if lang == 'es':
        want = {'base': f'subir el sueldo base de {amount} {per} a {money(ask.get("amount", 0), base["currency"])} {per}',
                'vacation': f'llegar a {ask.get("days")} días de vacaciones al año',
                'time': f'tener hasta el {ask.get("until")} para responder'}[ask['kind']]
        return ('1. Agradece la oferta y di que te entusiasma sumarte a ' + company + '.\n'
                f'2. Di lo que pides: {want}.\n'
                '3. Explica en una frase por qué (tu experiencia, lo que ya cubres del puesto).\n'
                '4. Calla y escucha: deja que respondan antes de ofrecer algo más.\n'
                '5. Si dicen que no, pregunta qué sí pueden mover y cuándo te responden.\n'
                '6. Cierra repitiendo lo acordado y que lo confirmas por escrito.')
    want = {'base': f'raise the base salary from {amount} {per} to {money(ask.get("amount", 0), base["currency"])} {per}',
            'vacation': f'reach {ask.get("days")} vacation days a year',
            'time': f'have until {ask.get("until")} to reply'}[ask['kind']]
    return ('1. Thank them for the offer and say you are excited to join ' + company + '.\n'
            f'2. Say what you ask for: {want}.\n'
            '3. Give one sentence of why (your experience, what you already cover of the role).\n'
            '4. Stop and listen: let them answer before offering anything else.\n'
            '5. If they say no, ask what they can move and when they will reply.\n'
            '6. Close by repeating what was agreed and that you will confirm it in writing.')
