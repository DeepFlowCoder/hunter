"""The words Hunter recognises in what the person types for the copilot: their questions and the titles, places and
names of their own search profiles.

A word is safe only when it is listed here or is a technology, place or month of agente.SAFE_WORDS, and is not also
somebody's name (NAMESAKES); any other word, capitalised or not, may be a person, so what holds it is left out. The
company and title of a role the visit shows are fields of its own row and make no word safe. The list is
closed on purpose: a longer one would let more through, never fewer."""
import re
import unicodedata

CURRENCIES = frozenset("MXN USD EUR GBP CAD BRL ARS CLP COP PEN UYU CHF JPY CNY INR AUD NZD SEK NOK DKK PLN CZK".split())

_WORDS = """
a al algo algún alguna algunas alguno algunos ahora antes aquí así aún ayer bien buen buena buenas bueno buenos cada casi
cerca como cómo con contra cual cuál cuales cuáles cuando cuándo cuanto cuánto cuántas cuántos de del desde después
donde dónde dos durante e el ella ellas ello ellos en entre era eres es esa esas ese eso esos esta está están estas
este esto estos estoy fue fui ha hace hacer hacia han hasta hay hoy la las le les lo los más mañana me mejor menos mi
mientras mis mismo mucho muchos muy nada ni ningún ninguna ninguno no nos nosotros o os otra otras otro otros para pero
poco por porque pues qué que quien quién quienes quiénes se sea según ser si sí sido siempre sin sobre solo son su sus
también tan tanto te tengo tiene tienes tienen todas todavía todo todos tres tu tus un una unas uno unos usted ustedes
va vas ve ver veo voy vuelvo y ya yo
abrir aplicar ayuda ayúdame ayudar buscar busco busca cambiar cerrar comparar compara contactar contesta contestar
contestó cuenta cuéntame debo debería decidir dime dame dar da dejar demasiado empezar empiezo empieza enfriando enfriar
entender enviar escribir esperar espero explica explicar falta faltan hago haz mandar mando mira mostrar muéstrame
necesito necesita pasar pasó pasa pedir pido piensas pienso poder podría podrías poner postular postulé postulo postula
postulado postuladas preparar preparo prepara prepárame priorizar prioriza priorizo quiero quieres quisiera
recomiendas recomiendo repasar repaso repasa resume resumir revisar reviso revisa saber sé sabes seguir sigo sigue
sugieres tener tocar toca tomar tomo usar uso
actividad actividades agenda análisis anuncio anuncios aplicación aplicaciones búsqueda búsquedas calificación
candidatura carta cartas casa cifras cita citas competencia conteos contacto contactos conversación correo correos cv
decisión decisiones día días tardes noches diferencia empresa empresas entrevista entrevistas entrevistador entrevistadora escrito
etapa etapas experiencia fecha fechas funnel futuro historia historial historias importante lista listas llamada
llamadas mensaje mensajes mes meses nota notas número oferta ofertas opción opciones orden paso pasos perfil perfiles
persona personas plan plazo plazos postulación postulaciones prioridad pregunta preguntas primera primero proceso
próximo próxima próximos puesto puestos puntaje puntajes referencia referencias respuesta respuestas resultado
resultados rol roles salario semana semanas sueldo sueldos tarea tarjeta tarjetas tema temas tiempo trabajo trabajos
umbral umbrales vacante vacantes vez vuelta vueltas
alta alto bajo baja claro corto corta diferente distinto fácil fuerte grande largo listo mala malo nueva nuevo nuevas
nuevos pendiente pendientes posible rápido reciente recientes siguiente siguientes última último últimos últimas
urgente urgentes
abril agosto diciembre domingo enero febrero jueves julio junio lunes marzo martes mayo miércoles noviembre octubre
sábado septiembre viernes
analista analistas analyst analysts asistente asociado asociada auditor auditora coordinador coordinadora consultor
consultora científico científica datos data dato desarrollador desarrolladora diseñador diseñadora director directora
especialista gerente ingeniero ingeniera ingeniería jefe jefa líder operaciones producto productos proyecto proyectos
manager managers engineer engineers developer designer product project operations finance financiero financiera
marketing ventas sales business negocio negocios comercial contabilidad contador administrador administradora
administración recursos humanos legal software hardware sistemas soporte técnico técnica ciencia ciencias junior
senior sr jr lead principal staff intern practicante becario becaria trainee remoto remota híbrido híbrida
presencial remote hybrid onsite
primero segundo tercero cuarto quinto sexto séptimo octavo noveno décimo intento intentos fallo otra una
reclutador reclutadora recruiter recruiters hola gracias favor llamar segunda tercera cuarta quinta sexta séptima octava novena décima
omitido omitida enlace teléfono fragmento valor
tipo nivel niveles lugar lugares ciudad ciudades país países objetivo títulos título moneda mínimo máximo año años
"""


def fold(word):
    """A word without accents or capitals, so «Cuál» and «cual» are one."""
    return "".join(c for c in unicodedata.normalize("NFD", word.casefold()) if unicodedata.category(c) != "Mn")


COURTESY = frozenset({"hola", "gracias", "favor", "por", "buen", "buenos", "buenas", "dias", "tardes", "noches"})  # greetings carry no request
FILLER = frozenset({"tu", "tus", "mi", "mis", "ayuda", "de", "la", "el", "a", "un", "una", "me", "te", "mucho", "muchas", "nuevo", "vez", "otra", "y", "e", "o", "u", "ni"})  # words that only decorate a courtesy
# Words that are also somebody's name, in any case: never recognised on their own, because a sentence cannot tell
# «abril» the month from «Abril» the person.
NAMESAKES = frozenset(fold(w) for w in ("abril mayo marzo junio julio agosto domingo ruby swift april may march june july august "
                      "america kafka jenkins django").split())
WORDS = frozenset(fold(w) for w in _WORDS.split())
_TOKEN = re.compile(r"[^\W\d_]+", re.UNICODE)
_LABELS = re.compile(r"\b(?:vacante|persona)\s+(?:[A-Z]{1,2}|\d+)\b")


def unknown_words(text, known=()):
    """The words of `text` that are neither listed here, nor in `known` (folded), nor part of a «vacante A» or
    «persona 1» label, nor a number: what could be somebody's name."""
    text = _LABELS.sub(" ", text or "")
    return [w for w in _TOKEN.findall(text)
            if (fold(w) not in WORDS or fold(w) in NAMESAKES) and fold(w) not in known]
