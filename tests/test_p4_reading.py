"""P4: tooth-number labels of ruled report tables and per-tooth values without a tooth number.

Synthetic images and synthetic reports only.
"""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

from PIL import Image, ImageDraw

from gearinspect.domain.enums import ObservationScope
from gearinspect.ocr import cells as oc
from gearinspect.parsers import template_reader as tr


def _raster(image: Image.Image) -> oc.Raster:
    one = Decimal(1)
    return oc.Raster(image, 0, "test", Decimal(72), Decimal(0), Decimal(0), one, one)


def test_label_needs_a_second_reading_and_no_other_number():
    assert tr.label_confirmed("14", ["14"], [])
    assert tr.label_confirmed("14", [], ["14"])
    assert tr.label_confirmed("14", ["14"], ["14"])
    assert not tr.label_confirmed("14", [], [])  # the cell consensus alone is not enough
    assert not tr.label_confirmed("2", ["1"], ["2"])  # another reading gives another number
    assert not tr.label_confirmed("2", [], ["1"])
    assert tr.label_confirmed("26", ["26"], ["2b"])  # a word with other characters gives no number
    assert not tr.label_confirmed("26", ["2b"], ["Tooth"])


def test_label_row_is_cut_at_rulings_and_blank_rows():
    image = Image.new("L", (200, 60), 255)
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 50, 199, 53), fill=0)  # ruling under the labels
    draw.rectangle((40, 20, 50, 47), fill=0)  # a label stroke
    x0, y0, x1, y1 = tr.without_rulings(_raster(image), (0, 0, 200, 58))
    assert (x0, x1) == (0, 200)
    assert y0 == 20 and y1 == 48  # blank rows above, the ruling and blank rows below are cut


def test_grid_dots_are_removed_from_the_label_copy_only():
    image = Image.new("L", (120, 30), 255)
    draw = ImageDraw.Draw(image)
    for x in range(0, 120, 6):
        image.putpixel((x, 15), 0)  # dotted grid line
    draw.rectangle((50, 5, 53, 25), fill=0)  # a character stroke crossing it
    raster = _raster(image)
    clean = tr.without_dots(raster, (0, 0, 120, 30), 1)
    assert clean.image.getpixel((6, 15)) == 255 and clean.image.getpixel((51, 15)) == 0
    assert image.getpixel((6, 15)) == 0  # the original image is not changed


def test_values_without_tooth_number_are_not_one_reference_slot(s2_context, write_report):
    ctx, service = s2_context
    outcome = service.analyze_pdf(write_report("nok", "en"))
    ref = service.reference
    item_id, _ = ref.register(str(outcome.document_id), author="Ayşe")
    run = service.repository.get_run(outcome.run.id)
    tooth_obs = [o for o in run.observations if o.scope is ObservationScope.TOOTH]
    assert tooth_obs
    no_teeth = replace(run, observations=tuple(replace(o, tooth=None) if o.scope is ObservationScope.TOOTH else o
                                               for o in run.observations))
    ref._repo.get_run = lambda _id: no_teeth  # type: ignore[method-assign]
    _version, _run, values = ref.reader_values(ref.item(item_id))
    keys = [v[0].as_tuple() for v in values]
    assert len(keys) == len(set(keys))  # no two values share one slot
    assert all(k[4] != "" for k in keys if k[0] in {o.parameter_id for o in tooth_obs})
