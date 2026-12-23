from datetime import datetime

import pytest

from photos_trought.core.metadata import date_from_name


@pytest.mark.parametrize("name, expected", [
    ("IMG_20230815_142530.jpg", datetime(2023, 8, 15, 14, 25, 30)),
    ("IMG-20230815-WA0001.jpg", datetime(2023, 8, 15, 12)),
    ("2023-08-15 14.25.30.png", datetime(2023, 8, 15, 14, 25, 30)),
    ("WhatsApp Image 2023-08-15 at 14.25.30.jpeg", datetime(2023, 8, 15, 14, 25, 30)),
    ("20230815142530.jpg", datetime(2023, 8, 15, 14, 25, 30)),
    ("PXL_20230815_142530123.jpg", datetime(2023, 8, 15, 14, 25, 30)),
    ("DSC01234.jpg", None),
    ("20231399.jpg", None),
    ("20230231.jpg", None),
    ("facture_120230815999.jpg", None),
])
def test_date_from_name(name, expected):
    assert date_from_name(name) == expected


def test_epoch_name():
    assert date_from_name("FB_IMG_1502366225000.jpg").year == 2017
