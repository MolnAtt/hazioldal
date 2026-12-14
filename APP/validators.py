import re
from pathlib import Path

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError
from xml.etree.ElementTree import ParseError


SVG_NAMESPACE = '{http://www.w3.org/2000/svg}'
XLINK_HREF = '{http://www.w3.org/1999/xlink}href'
SVG_ELEMENTS = {
    'svg', 'g', 'defs', 'path', 'rect', 'circle', 'ellipse', 'line',
    'polyline', 'polygon', 'linearGradient', 'radialGradient', 'stop',
    'clipPath', 'mask', 'use', 'title', 'desc',
}
SVG_ATTRIBUTES = {
    'id', 'viewBox', 'width', 'height', 'x', 'y', 'x1', 'y1', 'x2', 'y2',
    'cx', 'cy', 'r', 'rx', 'ry', 'd', 'points', 'transform', 'fill',
    'fill-opacity', 'fill-rule', 'stroke', 'stroke-width', 'stroke-opacity',
    'stroke-linecap', 'stroke-linejoin', 'stroke-miterlimit', 'stroke-dasharray',
    'stroke-dashoffset', 'opacity', 'clip-path', 'clip-rule', 'mask',
    'offset', 'stop-color', 'stop-opacity', 'gradientUnits', 'gradientTransform',
    'spreadMethod', 'preserveAspectRatio', 'version', 'href', XLINK_HREF,
}
SVG_REFERENCE = re.compile(r'#[A-Za-z_][A-Za-z0-9_.-]*\Z')
SVG_URL = re.compile(r'url\(#[A-Za-z_][A-Za-z0-9_.-]*\)\Z')


def valid_ikon(fajl):
    if fajl.size > 2 * 1024 * 1024:
        raise ValidationError('Az ikon legfeljebb 2 MB lehet.')

    kiterjesztes = Path(fajl.name).suffix.lower()
    try:
        fajl.seek(0)
        if kiterjesztes == '.svg':
            gyoker = ElementTree.fromstring(fajl.read(), forbid_dtd=True, forbid_entities=True, forbid_external=True)
            if gyoker.tag != SVG_NAMESPACE + 'svg':
                raise ValidationError('Érvénytelen SVG-fájl.')
            for elem in gyoker.iter():
                if not elem.tag.startswith(SVG_NAMESPACE) or elem.tag[len(SVG_NAMESPACE):] not in SVG_ELEMENTS:
                    raise ValidationError('Az SVG nem támogatott elemet tartalmaz.')
                for nev, ertek in elem.attrib.items():
                    if nev not in SVG_ATTRIBUTES or '\\' in ertek or '@' in ertek:
                        raise ValidationError('Az SVG nem támogatott attribútumot tartalmaz.')
                    if nev in ('href', XLINK_HREF):
                        if not SVG_REFERENCE.fullmatch(ertek):
                            raise ValidationError('Az SVG csak belső hivatkozást tartalmazhat.')
                    elif 'url' in ertek.lower() and not SVG_URL.fullmatch(ertek):
                        raise ValidationError('Az SVG csak belső hivatkozást tartalmazhat.')
        else:
            with Image.open(fajl) as kep:
                if Image.registered_extensions().get(kiterjesztes) != kep.format:
                    raise ValidationError('A képfájl kiterjesztése nem felel meg a tartalmának.')
                kep.verify()
    except (ParseError, DefusedXmlException, UnidentifiedImageError, OSError, Image.DecompressionBombError) as hiba:
        raise ValidationError('Érvénytelen vagy nem támogatott képfájl.') from hiba
    finally:
        fajl.seek(0)
