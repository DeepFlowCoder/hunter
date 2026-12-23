/// Everything the person reads that the app draws itself; the pages inside the web view are the Mac's own.
enum Copy {
    static let pairTitle = "Emparejar con tu Mac"
    static let pairHelp = "En tu Mac abre Ajustes → Teléfono y pulsa «Emparejar teléfono»."
    static let scanTab = "Escanear QR"
    static let codeTab = "Escribir código"
    static let hostLabel = "Nombre de tu Mac en la tailnet"
    static let hostPlaceholder = "mac-ejemplo.colas-alfa.ts.net"
    static let codeLabel = "Código de 8 dígitos"
    static let pairButton = "Emparejar"
    static let cameraDenied = "Hunter no puede usar la cámara. Actívala en Ajustes → Hunter, o escribe el código."
    static let notHunterCode = "Ese QR no es de Hunter. Usa el que muestra tu Mac en Ajustes → Teléfono."
    static let invalidHost = "Escribe el nombre completo de tu Mac, sin https:// y con el nombre de tu tailnet: mac-ejemplo.colas-alfa.ts.net."
    static let invalidCode = "El código tiene 8 dígitos."
    static let pairFailed = "No pude emparejar. Pide otro código en tu Mac e inténtalo de nuevo."
    static let storeFailed = "No pude guardar el emparejamiento en este iPhone. Revisa que tenga un código de desbloqueo."
    static let lockedTitle = "Hunter está bloqueado"
    static let unlockReason = "Abrir Hunter"
    static let unlockButton = "Abrir con Face ID"
    static let unlockFailed = "No se pudo confirmar que eres tú."
    static let unpaired = "Esta app ya no está emparejada con tu Mac. Empareja de nuevo."
    static let outageTitle = "Tu Mac no contesta"
    static let outageChecks = [
        "Que tu Mac esté encendida y despierta.",
        "Que Hunter esté abierto en tu Mac.",
        "Que Tailscale esté encendido en tu iPhone y en tu Mac.",
        "Que tailscale serve siga activo: en tu Mac, tailscale serve status.",
    ]
    static let retry = "Reintentar"
    static let pairAgain = "Emparejar de nuevo"
    static let ok = "Aceptar"
    static let cancel = "Cancelar"

    // Por decidir
    static let deckEyebrow = "Oportunidades · Por decidir"
    static let deckFailed = "No pude leer tus vacantes por decidir."
    static let deckDone = "Al día: no hay vacantes por decidir."
    static let deckRegistering = "Registrando tus decisiones…"
    static let deckReload = "Actualizar"
    static let deckUnreachable = "No pude confirmar con tu Mac. Sigo intentando; tus decisiones esperan."
    static let deckUndo = "Deshacer"
    static let deckUndone = "Deshecho."
    static let deckRefused = "La Mac no aceptó esa decisión: la vacante vuelve."
    static let deckDiscard = "Descartar"
    static let deckLater = "En 7 días"
    static let deckApply = "Postular"
    static let deckSeeCase = "Ver el caso"
    static let deckWhy = "Ver por qué"
    static let deckCaution = "Ojo"
    static let deckOutOf100 = "de 100"
    static let deckAdjustments = "Ajustes"
    static let deckConsiderFrom = "considerar desde"
    static let deckApplyFrom = "postular desde"
    static let deckOpenCase = "Abre el caso para decidir."
    static let deckNoLongerListed = "Esa vacante ya no aparece en Por decidir."
    static let deckVerbApply = "Postular"
    static let deckVerbDiscard = "Descartada"
    static let deckVerbLater = "En 7 días"
    // Tabs
    static let tabDecide = "Por decidir"
    static let tabCurso = "En curso"
    static let tabDespues = "Después"
    static let tabHistorial = "Historial"
}
