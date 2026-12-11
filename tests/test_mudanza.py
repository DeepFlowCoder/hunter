"""tooling/mudanza.py: the move of private data out of an old bundle never overwrites."""
import errno
import os
import shutil

import pytest

from tooling import mudanza


def test_moves_new_files_and_keeps_both_when_the_destination_already_has_one(tmp_path):
    bundle, mine = tmp_path / "paquete" / "data", tmp_path / "mia" / "data"
    (bundle / "cv").mkdir(parents=True)
    (bundle / "banco" / "historias").mkdir(parents=True)
    (mine / "cv").mkdir(parents=True)
    (bundle / "cv" / "maestro.md").write_text("# CV del paquete\n")
    (mine / "cv" / "maestro.md").write_text("# CV mío, escrito después\n")
    (bundle / "banco" / "historias" / "liderazgo.yaml").write_text("titulo: Liderazgo\n")
    (bundle / "encuesta.json").write_text('{"respuestas": [1]}')

    kept, errors = mudanza.move(str(bundle), str(mine))
    assert errors == []

    assert (mine / "cv" / "maestro.md").read_text() == "# CV mío, escrito después\n"
    assert (mine / "cv" / "maestro.md.del-paquete").read_text() == "# CV del paquete\n"
    assert kept == [str(mine / "cv" / "maestro.md.del-paquete")]
    assert (mine / "banco" / "historias" / "liderazgo.yaml").read_text() == "titulo: Liderazgo\n"
    assert (mine / "encuesta.json").read_text() == '{"respuestas": [1]}'
    assert not any(p.is_file() for p in bundle.rglob("*"))


def test_a_second_clash_gets_its_own_name_and_an_identical_copy_is_kept_too(tmp_path):
    bundle, mine = tmp_path / "paquete", tmp_path / "mia"
    bundle.mkdir()
    mine.mkdir()
    (mine / "contactos.yaml").write_text("a\n")
    (mine / "contactos.yaml.del-paquete").write_text("de una mudanza anterior\n")
    (bundle / "contactos.yaml").write_text("b\n")
    (mine / "igual.json").write_text("{}")
    (bundle / "igual.json").write_text("{}")

    mudanza.move(str(bundle), str(mine))

    assert (mine / "contactos.yaml.del-paquete").read_text() == "de una mudanza anterior\n"
    assert (mine / "contactos.yaml.del-paquete.2").read_text() == "b\n"
    assert sorted(p.name for p in mine.iterdir()) == ["contactos.yaml", "contactos.yaml.del-paquete",
                                                      "contactos.yaml.del-paquete.2", "igual.json", "igual.json.del-paquete"]


def test_a_missing_bundle_folder_is_nothing_to_move(tmp_path):
    assert mudanza.move(str(tmp_path / "no existe"), str(tmp_path / "mia")) == ([], [])
    assert not (tmp_path / "mia").exists()


def test_a_file_that_appears_between_the_check_and_the_move_is_not_replaced(tmp_path, monkeypatch):
    # The destination is created by someone else at the moment of installing: a check-then-move would replace it.
    bundle, mine = tmp_path / "paquete", tmp_path / "mia"
    bundle.mkdir()
    mine.mkdir()
    (bundle / "maestro.md").write_text("del paquete\n")
    real_link = mudanza.os.link

    def racing_link(src, dst, **kw):
        if dst == str(mine / "maestro.md") and not (mine / "maestro.md").exists():
            (mine / "maestro.md").write_text("llegó justo antes\n")
        return real_link(src, dst, **kw)

    monkeypatch.setattr(mudanza.os, "link", racing_link)
    kept, errors = mudanza.move(str(bundle), str(mine))
    assert (mine / "maestro.md").read_text() == "llegó justo antes\n"
    assert (mine / "maestro.md.del-paquete").read_text() == "del paquete\n"
    assert errors == [] and kept == [str(mine / "maestro.md.del-paquete")]


def test_an_unreadable_folder_is_reported_and_the_rest_still_moves(tmp_path):
    bundle, mine = tmp_path / "paquete", tmp_path / "mia"
    (bundle / "cerrada").mkdir(parents=True)
    (bundle / "cerrada" / "x.txt").write_text("x")
    (bundle / "banco.yaml").write_text("b")
    (bundle / "cerrada").chmod(0)
    try:
        kept, errors = mudanza.move(str(bundle), str(mine))
    finally:
        (bundle / "cerrada").chmod(0o700)
    assert (mine / "banco.yaml").read_text() == "b"
    assert len(errors) == 1 and "cerrada" in errors[0]
    assert (bundle / "cerrada" / "x.txt").read_text() == "x"


def _cross_volume(monkeypatch):
    real_link = mudanza.os.link

    def link(src, dst, **kw):
        if os.path.basename(src).startswith(".mudanza-"):
            return real_link(src, dst, **kw)
        raise OSError(errno.EXDEV, "cross-device link")

    monkeypatch.setattr(mudanza.os, "link", link)


def test_a_move_across_volumes_never_touches_a_file_that_already_has_the_old_temporary_name(tmp_path, monkeypatch):
    bundle, mine = tmp_path / "paquete", tmp_path / "mia"
    bundle.mkdir()
    mine.mkdir()
    (bundle / "maestro.md").write_text("del paquete\n")
    (mine / f"maestro.md.{os.getpid()}.tmp").write_text("archivo de la persona\n")
    _cross_volume(monkeypatch)
    kept, errors = mudanza.move(str(bundle), str(mine))
    assert errors == [] and kept == []
    assert (mine / "maestro.md").read_text() == "del paquete\n"
    assert (mine / f"maestro.md.{os.getpid()}.tmp").read_text() == "archivo de la persona\n"
    assert not (bundle / "maestro.md").exists()
    assert sorted(p.name for p in mine.iterdir() if p.name.startswith(".mudanza-")) == []


@pytest.mark.parametrize("volumes", ["same", "cross"])
def test_a_cv_saved_while_it_moves_stays_in_the_bundle_for_the_next_open(tmp_path, monkeypatch, volumes):
    bundle, mine = tmp_path / "paquete", tmp_path / "mia"
    bundle.mkdir()
    mine.mkdir()
    (bundle / "maestro.md").write_text("versión vieja\n")

    def editor_saves():
        (bundle / "editado.tmp").write_text("versión nueva, guardada ahora\n")
        os.replace(bundle / "editado.tmp", bundle / "maestro.md")

    if volumes == "same":
        real_link = mudanza.os.link
        monkeypatch.setattr(mudanza.os, "link", lambda s, d, **kw: (real_link(s, d, **kw), editor_saves())[0])
    else:
        _cross_volume(monkeypatch)
        real_copy = mudanza.shutil.copy2
        monkeypatch.setattr(mudanza.shutil, "copy2", lambda s, d, **kw: (real_copy(s, d, **kw), editor_saves())[0])
    mudanza.move(str(bundle), str(mine))
    assert (mine / "maestro.md").read_text() == "versión vieja\n"
    assert (bundle / "maestro.md").read_text() == "versión nueva, guardada ahora\n"
