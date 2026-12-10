# Ohje kehittäjälle

## Kehitysympäristö WSL:ssä

Windowsiin asennettu Miniforge ei ole WSL:n Linux-ympäristö: asenna
[Miniforgen Linux-versio](https://github.com/conda-forge/miniforge#install) erikseen WSL:ään
ja ota `conda` käyttöön asennusohjeen mukaisesti. Jos Bash ei löydä `conda`-komentoa
asennuksen jälkeen, ja asensit Miniforgen oletuspaikkaan, aja:

```bash
source ~/miniforge3/etc/profile.d/conda.sh
conda init bash
```

Avaa seuraavaa istuntoa varten uusi WSL-konsoli. Kloonaa repositorio tai siirry olemassa
olevaan klooniin, ja suorita sen juurihakemistossa:

```bash
conda env create -f environment.yml
conda activate mapping
gdalinfo --version
gdalinfo --formats | grep JP2OpenJPEG
pdal --version
python -c "import osgeo, laspy, lazrs, numpy, rasterio, pyproj"
python -m unittest discover -s tests
```

Aktivoi ympäristö jokaisessa uudessa WSL-istunnossa. Jos `environment.yml` muuttuu,
päivitä ympäristö repositorion juurihakemistossa komennolla
`conda env update -f environment.yml`. Windows- ja WSL-ympäristöt luodaan samasta
määrittelystä, mutta ne asennetaan ja päivitetään erikseen. Avaa tarvittaessa Windowsissa
käsiteltävät tulokset OOM:ssä Windowsin kautta.

## Pohja-aineiston valmistelun komennot WSL:ssä

[Pääohjeen](README.md) ja [yksittäisten käsittelyvaiheiden](MANUAL.md) komennot
ovat Windowsin `cmd`-syntaksia, eivät suoraan
WSL-komentoja: vaihda poluissa `\` merkiksi `/` ja rivin lopun `^` merkiksi `\`. Esimerkiksi
rajauksen lukeminen ja PDAL-rajaus tehdään Bashissa näin projektikansiossa:

```bash
ogrinfo data/output/boundary.gpkg boundary -q -nomd | grep POLYGON > data/tmp/boundary.wkt
IFS= read -r boundary < data/tmp/boundary.wkt
pdal translate -i data/tmp/merged_ground.laz -o data/tmp/ground.laz \
    -f crop --filters.crop.polygon="$boundary"
```

Repositorion juuresta testiaineistoilla ajettaessa korvaa `data/` polulla `tests/data/`.
Esimerkin tiedostonimet on korvattava omilla aineistoilla. Linuxissa myös isot ja pienet
kirjaimet tiedostonimissä ovat eri merkkejä.

## Testiaineistot

Testien lähdeaineistoja voi sijoittaa kansioon [`tests/data/source`](tests/data/source).
Odotetut aineistot on lueteltu [aineistoluettelossa](tests/data/source/README.md).
Luetteloa lukuun ottamatta `tests/data`-kansion sisältö jätetään Gitin ulkopuolelle.
Testauksessa väliaikaiset tiedostot, joita ei tuoda sellaisinaan OOM:ään, sijoitetaan
kansioon `tests/data/tmp`. OOM:ään tuotavat tulokset sijoitetaan kansioon `tests/data/output`.
Poikkeuksena rajaus tallennetaan myös `tests/data/output`-kansioon tulevaa käyttöä varten.
Molemmat kansiot jätetään Gitin ulkopuolelle ja luodaan tarvittaessa itse tai testissä.
Älä pakota aineistoja Gitiin tarkistamatta niiden julkaisu- ja käyttöoikeuksia.
Ohitussäännöt eivät poista Gitin jo seuraamia tiedostoja versiohallinnasta.
Nykyiset automaattiset kasvillisuustestit käyttävät väliaikaisia tiedostoja eivätkä edellytä
näitä kansioita.

## Työnkulun laajentaminen

[`utils/workflow.py`](utils/workflow.py) sisältää sääntötaulukon, riippuvuuksien
suoritusjärjestyksen, asetusten tallennuksen, ajantasaisuustarkistukset ja
tuotosten suojauksen. Kartta-aineistojen käsittelyrutiinit ovat erillisessä
[`utils/mapping_tasks.py`](utils/mapping_tasks.py)-kirjastossa. Lisää uusi
rutiini kirjastoon ja viittaa siihen työnkulun `RULES`-taulukossa yhdessä
riippuvuuksien ja tulospolkujen kanssa.

Lähteiden tunnistus, ZIP-välimuisti ja käyttäjän luokitteluindeksi ovat
[`utils/source_catalog.py`](utils/source_catalog.py)-moduulissa. `classify`
on aina suoritettava vuorovaikutteinen vaihe; aineistoja käyttävät rutiinit
lukevat indeksistä vain oman lajinsa ja sisällyttävät valintansa
ajantasaisuustarkistukseen.

Rutiini määrittelee targetin komentoriviasetukset `configure`-metodissa ja
muodostaa sekä tarkistaa pysyvät asetuksensa `settings`-metodissa.
`inputs` palauttaa lähtötiedostot. Python-koodin muutoksia ei käytetä
uudelleenajon perusteena. `code_dependencies` on säilytetty vain vanhojen
tilatietojen koodimerkintöjen ohittamista varten. `run` saa kontekstin, jossa ovat yhteiset asetukset
(`common`), lähdetiedostot, riippuvuuksien tulospolut, väliaikainen työkansio,
asetukset ja odotettujen tulosten väliaikaiset polut. Se palauttaa tuotetut
tiedostopolut samassa järjestyksessä kuin säännön tulokset. Varsinaisiin
tulospolkuihin ei kirjoiteta suoraan.

Etenemisviesteihin käytetään `context.report(viesti)`-kutsua ja ulkoisiin
komentoihin `context.run_command(komento)`-kutsua. Jälkimmäinen näyttää
komennon tulosteen ja ilmoittaa pitkän ajon kuluneen ajan. Ohjain tarkistaa
lähtötiedostojen, asetusten ja riippuvuustuotosten muutokset sekä huolehtii valmiiden tuotosten
siirtämisestä ja virhetilanteista.
