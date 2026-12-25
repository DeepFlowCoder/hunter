"""The one global rule for the `hidden` attribute, appended to `ui_base.CSS`.

The browser draws [hidden] as display:none only until a class sets a display of its own (`.btn`, `.timer`, `.row`
all do), so every control that waits for a script to show it was drawn before then. This rule wins over them all;
the scripts that show such a control clear the attribute (`el.hidden = false`), never a class."""

CSS = "[hidden]{display:none!important}\n"
