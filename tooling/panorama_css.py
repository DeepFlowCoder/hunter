"""Panorama's styles (panorama_ui), appended to `ui_base.CSS`. Colours come only from its tokens, so both themes and the
contrast test cover them; all motion, the light of a ring included, is the page script's one clock, so a pause, a
reduced-motion setting or a point out of view stops everything at once."""

CSS = """
.pano{display:grid;gap:var(--sp-3)}
.pano-top{display:flex;align-items:flex-end;justify-content:space-between;gap:var(--sp-3)}.pano-top>.home-head{min-width:0;margin:0}
.pano-vista{position:relative;flex:none}
.pano-vista>summary{position:relative;display:inline-flex;align-items:center;gap:var(--sp-1);min-height:32px;padding:0 var(--sp-3);border:1px solid var(--field);border-radius:var(--r-2);
background:var(--card);color:var(--fg);font-weight:500;font-size:var(--t-sm);line-height:1.2;white-space:nowrap;cursor:pointer;list-style:none}
.pano-vista>summary::-webkit-details-marker{display:none}.pano-vista>summary::after{content:"";position:absolute;inset:min(0px,calc(50% - 22px)) 0}
.pano-vista[open]>summary{border-color:var(--bar);color:var(--bar)}.pano-lit{color:var(--bar)}
.pano-vista>div{position:absolute;right:0;top:calc(100% + var(--sp-2));z-index:6;box-sizing:border-box;width:min(24rem,calc(100vw - 2*var(--sp-4)));display:grid;gap:var(--sp-3);
padding:var(--sp-3) var(--sp-4);background:var(--card);border:1px solid var(--field);border-radius:var(--r-3)}
.pano-vista>div>.hint{margin:0}.pano-vista .pano-pause{justify-self:start}.pano-vista .pano-legend{margin:0}
.pano-vista form{display:grid;gap:var(--sp-2);border-top:1px solid var(--line);padding-top:var(--sp-3)}.pano-vista fieldset{margin:0;border:0;padding:0}
.pano-avisos>summary{display:flex;align-items:center;gap:var(--sp-2);min-height:44px;padding:0 var(--sp-3);border:1px solid var(--line);border-radius:var(--r-2);
background:var(--card);font-size:var(--t-sm);cursor:pointer;list-style:none}
.pano-avisos>summary::-webkit-details-marker{display:none}.pano-avisos>summary::after{content:"›";flex:none;color:var(--muted);font-size:var(--t-lg)}
.pano-avisos[open]>summary::after{transform:rotate(90deg)}.pano-avisos>summary:focus-visible{outline:2px solid var(--bar);outline-offset:2px}
.pano-avisos-t{flex:1 1 auto;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.pano-avisos-body{display:grid;gap:var(--sp-3);padding:var(--sp-3) 0 0}.pano-avisos-body>*{margin:0}
.pano-grid{display:grid;gap:var(--sp-4);grid-template-columns:minmax(0,1fr)}
@media(min-width:56rem){.pano-grid{grid-template-columns:minmax(0,1.1fr) minmax(0,1fr);align-items:start}}
.bands{list-style:none;margin:0;padding:0;display:grid;gap:var(--sp-1)}
main .bands>li>a.band:not(.btn){display:grid;grid-template-columns:8rem minmax(0,1fr) 1rem;align-items:center;gap:var(--sp-2);min-height:56px;padding:var(--sp-1) var(--sp-2);
background:var(--card);border:1px solid var(--line);border-radius:var(--r-2);color:var(--fg);text-decoration:none}
.band:hover{background:var(--sunken)}.band.on,.band[aria-current]{border-color:var(--bar);box-shadow:inset 3px 0 0 var(--bar)}
.band:focus-visible,.pn-row:focus-visible,.pano-legend a:focus-visible{outline:2px solid var(--bar);outline-offset:2px}
.band-name{display:grid;grid-template-columns:1fr auto;gap:0 var(--sp-2);min-width:0;font-size:var(--t-sm)}
.band-n{font-variant-numeric:tabular-nums;color:var(--muted)}
.band-tag{grid-column:1/-1;min-height:1.25em;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:var(--t-xs);color:var(--muted)}
.band-conv{grid-column:1/-1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:var(--t-xs);color:var(--muted);font-variant-numeric:tabular-nums}
main .bands>li>a.band.big:not(.btn){grid-template-columns:minmax(0,1fr) 1rem;grid-template-areas:"name chev" "draw draw";row-gap:var(--sp-1);padding:var(--sp-2)}
.band.big>.band-name{grid-area:name;grid-template-columns:auto 1fr}.band.big>.chev{grid-area:chev}.band.big>.band-draw{grid-area:draw}
.band-draw{display:grid;gap:var(--sp-1);min-width:0}.band-draw .disc,.pano-zoom .band-draw .disc{max-height:none}
.band-groups{display:grid;text-align:center;font-size:var(--t-xs);color:var(--muted)}.band-groups b{color:var(--fg);font-variant-numeric:tabular-nums}
.disc{display:block;width:100%;height:auto;max-height:11rem;overflow:visible}
.disc .orbit{fill:none;stroke:var(--field);stroke-opacity:.55;stroke-width:1}.disc .orbit.empty{stroke-dasharray:3 4;stroke-opacity:.35}
.pn-pt{fill:currentColor;color:var(--muted);opacity:var(--d,1)}.pn-pt.c-bar,.pn-mini.c-bar{color:var(--bar)}.pn-pt.c-consider,.pn-mini.c-consider{color:var(--consider)}
.pn-pt.c-muted,.pn-mini.c-muted{color:var(--muted)}.pn-mini.c-ink{color:var(--fg)}
.pn-pt .pn-tl>*{fill:currentColor}.pn-pt .pn-ring,.pn-mini .pn-ring{fill:none;stroke:currentColor;stroke-width:1.2}
.pn-pt.is-hollow>:not(.pn-tl):not(title),.pn-mini.is-hollow>:not(.pn-ring){fill:var(--card);stroke:currentColor;stroke-width:1.8}
.pn-pt .glyph,.pn-mini .glyph{fill:none;stroke:var(--card);stroke-width:1.2}.pn-pt.is-held{opacity:.75}
.pn-pt.is-dim{opacity:.22}.pn-pt.is-hit,.pn-pt.is-focus{opacity:1}
.pn-pt.is-focus>:not(.pn-tl):not(title):not(.pn-ring){stroke:var(--fg);stroke-width:1.6;paint-order:stroke}
.pn-pt.is-focus .pn-ring{stroke:var(--fg)}.pn-pt.is-hit>:not(.pn-tl):not(title){stroke:var(--fg);stroke-width:1}
.pn-mini{flex:none;width:22px;height:22px;fill:currentColor}
.pano-legend{list-style:none;margin:var(--sp-2) 0 0;padding:0;display:flex;flex-wrap:wrap;gap:var(--sp-1) var(--sp-3)}
.pano-legend a,.pano-shapes li{display:inline-flex;align-items:center;gap:var(--sp-2);min-height:44px;padding:0 var(--sp-2);border-radius:var(--r-1);color:var(--fg);font-size:var(--t-sm);text-decoration:none}
.pano-shapes li{min-height:32px}
.pano-legend a:hover,.pano-legend a[aria-current]{background:var(--chip)}
.pano-side{display:grid;gap:var(--sp-3);min-width:0}.pano-head{display:flex;flex-wrap:wrap;align-items:center;gap:var(--sp-2) var(--sp-3)}
.pano-head h2{margin:0}.pano-head .hint{margin:0;flex:1 1 auto}
.pano-zoom{display:block}.pano-zoom .disc{max-height:14rem}
@media(min-width:56rem){.pano-zoom{display:none}}
.pano-search{display:flex;flex-wrap:wrap;align-items:end;gap:var(--sp-2)}.pano-search label{flex:1 1 12rem}
.pano-search input{width:100%;min-height:44px}.pano-search button{min-height:44px}
.plist{list-style:none;margin:0;padding:0}.plist .fold{padding:0}
main .plist>li>a.pn-row:not(.btn){display:flex;width:100%;box-sizing:border-box;align-items:center;gap:var(--sp-3);min-height:56px;padding:var(--sp-2) var(--sp-3);border-top:1px solid var(--line);color:var(--fg);text-decoration:none}
.pn-row:hover,.pn-row.on{background:var(--sunken)}.pn-row.on{box-shadow:inset 3px 0 0 var(--bar)}
.pn-row-t{flex:1 1 auto;min-width:0}.pn-row-s{display:block;font-size:var(--t-sm);color:var(--muted)}
.plist>li.pn-prep{display:grid;grid-template-columns:auto 1fr;align-items:center;border-top:1px solid var(--line)}.plist>li.pn-prep>a.pn-row:not(.btn){border-top:0}
.pn-pick{display:flex;align-items:center;justify-content:center;min-width:44px;min-height:44px;padding-left:var(--sp-2)}.pn-pick input{width:auto}.pn-pick-t{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
.pn-acts{grid-column:2;display:flex;flex-wrap:wrap;align-items:center;gap:var(--sp-2);padding:0 var(--sp-3) var(--sp-2)}.pn-line{font-size:var(--t-sm);color:var(--muted)}.pn-ask{display:inline-flex;flex-wrap:wrap;align-items:center;gap:var(--sp-2)}
.pn-group{margin:var(--sp-4) 0}.pn-ghead{display:flex;flex-wrap:wrap;align-items:center;gap:var(--sp-2) var(--sp-3);min-height:44px}.pn-ghead h3{margin:0;flex:1 1 auto}.pn-count{font-weight:400;color:var(--muted)}.pn-all{display:flex;align-items:center;gap:var(--sp-2);min-height:44px}.pn-all input{width:auto}.pn-ghead button,.pn-ghead .btn{min-height:44px}
.pn-run{margin:0 0 var(--sp-2);font-size:var(--t-sm)}.pn-group progress{width:100%;height:var(--sp-2);margin-bottom:var(--sp-2)}.pn-say{min-height:1.5em}
.plist summary{display:flex;align-items:center;min-height:44px;padding:0 var(--sp-3);cursor:pointer}
.pano-week{margin:var(--sp-4) 0}.pano-week summary{display:flex;align-items:center;min-height:44px;cursor:pointer}
.pano-side .deck[data-embedded].live .deck-bar,.pano-side .deck[data-embedded].live .deck-notice,.pano-side .deck[data-embedded] .deck-gate:not([hidden]){position:static;left:auto;right:auto;bottom:auto;margin:var(--sp-3) 0}.pano-side .case{position:static;max-height:none;width:auto;margin:0;overflow:visible;animation:none;border-radius:var(--r-3);padding-bottom:var(--sp-4)}.pano-side .case [data-close-case]{display:inline-flex;flex:none;white-space:nowrap}.pano-back{display:flex;align-items:center;gap:var(--sp-2);margin:0 0 var(--sp-3);min-height:44px}.pano-back a{flex:none;white-space:nowrap;display:inline-flex;align-items:center;min-height:44px;padding-right:var(--sp-2)}
"""
