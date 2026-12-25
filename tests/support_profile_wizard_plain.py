"""Helpers and fixtures of test_profile_wizard_plain.py that other test files share; imported from here, never from the test file."""
import os
import re
import yaml


def step_3_form(b, page, **extra):
    """What the browser sends from step 3 as `page` draws it: its hidden fields, the ticked pills, the picked weights
    and the texts under «Afinar»; `extra` wins over all of them."""
    form = {"csrf": b.csrf("/bienvenida"), "disqualifiers": "", "band_min": "0", "band_max": "0", "hard_floor": "0"}
    for name, value in re.findall(r"<input type=hidden name=([a-z_0-9]+) value=\"?([^\">]*)\"?>", page):
        form.setdefault(name, value.replace("&#x27;", "'").replace("&amp;", "&"))
    for name, value in re.findall(r'<input type=checkbox name=(hab_\d+_\d+) value="([^"]*)" checked>', page):
        form[name] = value.replace("&#x27;", "'").replace("&amp;", "&")
    for name, value in re.findall(r"<input type=radio name=(peso_\d+) value=(\w+) checked>", page):
        form[name] = value
    form["titles"] = re.search(r'name=titles>(.*?)</textarea>', page, re.S).group(1).replace("&#x27;", "'")
    form["skills"] = re.search(r'name=skills>(.*?)</textarea>', page, re.S).group(1).replace("&#x27;", "'")
    return {**form, **extra}


def _profile(running, name):
    return yaml.safe_load(open(os.path.join(running.profiles, name + ".yaml"), encoding="utf-8"))
