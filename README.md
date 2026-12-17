# hazioldal
**Új, git alapú házioldal.**

## Leírás

Célja, hogy helyettesítse az előző, PHP alapú házioldalt, mely fenntarthatósági és dependencia problémák mellett, sok nagy fájlt kezelt, így a Házioldal ezen verziója már minden helyzetben igyekszik amilyen munkát csak lehet kiszervezni, de persze úgy, hogy nagy mértékben ne függjön tőle (kivéve Git).

## Motorháztető alatt
Django, mely egy appban kompatibilis sqlite adatbázisokkal, de a napló már PostgreSQL adatbázist igényel.

Frontenden plain HTML(Jinja - Django HTML), CSS és JS.

A beküldött szövegek Markdownként jelennek meg. A rendszer a létrehozott HTML-t
engedélyezési listával tisztítja; az eseménykezelők, egyéni stílusok, nem
biztonságos URL-ek és a nem engedélyezett HTML-elemek nem maradnak meg.

Az adminisztrációban feltöltött nyelvikonok a `media/` könyvtárba kerülnek.
Éles környezetben a webszerveren külön be kell állítani a `/media/` útvonal
kiszolgálását ebből a könyvtárból; a fájlokat a telepítések során meg kell őrizni.
A nyelvikon legfeljebb 2 MB-os kép vagy SVG lehet. Az SVG csak biztonságos
alakzatokat és belső hivatkozásokat tartalmazhat; szkriptek és stíluslapok nem
engedélyezettek.

## Szervezeti kitűzés

A `local_settings.py` állományban a `GITHUB_ORGANISATION` a szervezet GitHub-neve,
a `GITHUB_TOKEN` pedig egy, a szervezet által engedélyezett fine-grained token.
A tokennek a létrehozandó és a meglévő repókhoz is hozzá kell férnie, repository
`Administration: read and write` jogosultsággal. A szervezet beállításainak is
engedniük kell a repók létrehozását és a közreműködők hozzáadását.

A kitűzés privát repókat használ, a diákoknak írási, a mentoroknak olvasási jogot
ad. A GitHub-meghívókat a címzetteknek el kell fogadniuk. Az eredmény jelzi a
függő meghívásokat, a hibákat és a mentorok esetleges magasabb tényleges jogait.
Ismétléskor a már létező privát repót használja; a hiányos művelet újrapróbálható.
Az új repók neve `évfolyam` + `szekció` + `-feladat-slug-diák-slug`, például
`11f-3000J-nagy-agnes`. Az évfolyam az aktuális tanév szerint változik; a már
kitűzött házifeladatok korábban rögzített repója újrapróbáláskor megmarad.
Feldolgozás közben az oldalt nyitva kell tartani.
A részletes, másolható eredmény a kitűzés oldalán és a böngésző konzoljában jelenik meg.
A kitűzések adminisztrációjában a „Szervezeti törlés” külön megerősítés után
a kapcsolódó adatokat és szervezeti repókat is törli. A máshol használt vagy
más szervezethez tartozó repókat nem törli. GitHub-hiba esetén a kitűzés
megmarad, de a már törölt repók nem állnak helyre. Újrapróbáláskor a GitHub
404-es válasza töröltnek számít, bár hozzáférési problémát is jelenthet.

## Kampányok

A kampányok listája és részletei az adminisztrátoroknak érhetők el.
A kampányokat az adminisztrációban lehet szerkeszteni; a slug egyedi, és a
részletező oldal címében szerepel. A slug mező bevezetése után a meglévő
kampányok slugját az adminisztrációban be kell állítani.

## Contributing - Hogyan tudok közreműködni?
[Kattints ide](CONTRIBUTING.md) a közreműködéssel kapcsolatos útmutatáshoz

## Bugok jelentése, feature requestek
Az egyszerűség kedvéért rendszerezetten lehet bugokat jelenteni, feature requesteket beköldeni GitHubon az **Issues** panelen.