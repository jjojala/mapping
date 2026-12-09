# Suunnistuskartan pohja-aineiston valmistelu avoimista aineistoista OOM:lle

## Ohjelmat

Kaikki käytetyt ohjelmat ovat ilmaisia. Alla oleva ohje käyttää Windowsin
komentotulkkia. Kehitysympäristön ja WSL:n ohjeet ovat [kehittäjäohjeessa](KEHITTAJALLE.md).

* Asenna [OpenOrienteering Mapper](https://www.openorienteering.org/) ("OOM").
* Asenna [Miniforge](https://github.com/conda-forge/miniforge): valitse Windows-asennusohjelma
  koneesi arkkitehtuurille ja säilytä asennuksessa Start-valikon pikakuvakkeet.
* Lataa tämän repositorion [GitHub-sivulta](https://github.com/jjojala/mapping) **Code → Download ZIP**
  ja pura ZIP esimerkiksi kansioon `Documents\mapping`.

Käynnistä Start-valikosta **Miniforge Prompt**. Siirry purettuun kansioon, luo ympäristö
ja aktivoi se (korvaa polku, jos purit ZIPin muualle)

Asennus (tehdään kerran, edellyttää verkkoyhteydet):
```bat
cd /d "%USERPROFILE%\Documents\mapping"
conda env create -f environment.yml
```

Asennuksen jälkeen ympäristön aktivointi ja testaaaminen asennuksen yhteydessä:
```bat
conda activate mapping
gdalinfo --version
gdalinfo --formats | findstr JP2OpenJPEG
pdal --version
python -c "import osgeo, laspy, lazrs, numpy, rasterio, pyproj"
```

Jos jokin tarkistus epäonnistuu, korjaa virhe ennen jatkamista. Uudessa Miniforge Prompt -ikkunassa aktivoi
ympäristö uudelleen komennolla `conda activate mapping`. Jos `environment.yml` muuttuu,
päivitä ympäristö puretun paketin kansiossa komennolla `conda env update -f environment.yml`.

## Valmistelut

Tehdään kansio projektille haluttuun paikkaan, esim. `Documents\Kaitajarvi`.
Kopioi puretun paketin `utils`-kansio projektikansioon ja luo seuraavat kansiot:
```
Documents\
	+ Kaitajarvi\
		+ data\
		|	+ source\	-- alkuperäiset lähtöaineistot
		|	|	+ rajaus\
		|	|	+ lidar\
		|	|	+ orto\
		|	|	+ vaaravari\
		|	|	+ maastotietokanta\
		|	|	+ kiinteistot\
		|	|	+ mapant\
		|	|	+ osm\
		|	+ tmp\		-- väliaikaistiedostot
		|	+ output\	-- OOM:ään tuotavat tulokset ja rajaus
		+ utils\	-- skriptit ja translaatiotaulukko puretusta paketista
```

Siirry aktivoidussa Miniforge Promptissa projektikansioon ja luo aineistokansiot:

```bat
cd /d "%USERPROFILE%\Documents\Kaitajarvi"
mkdir data\source\rajaus data\source\lidar data\source\orto data\source\vaaravari
mkdir data\source\maastotietokanta data\source\kiinteistot data\source\mapant data\source\osm
mkdir data\tmp data\output
```

Ohjeen suhteelliset polut ovat tästä projektikansiosta. Testauksessa vastaavat
aineistokansiot ovat `tests\data\source`, `tests\data\tmp` ja `tests\data\output`.
Kun ajat esimerkkejä repositorion juuresta testiaineistoilla, korvaa komentojen
`data\`-alku polulla `tests\data\`; `utils` löytyy tällöin suoraan repositorion juuresta.
Karttatiedoston voi tallentaa esimerkiksi kansioon `data\output`. Kun valmistelu on
valmis, voi `data\tmp`-kansion halutessaan poistaa; lähtöaineistot jäävät kansioon
`data\source`. Huomaa kuitenkin, että sen mukana poistuvat myös alla kuvatun
työnkulkuohjaimen asetukset ja tiedot sen tuottamista tiedostoista.

### Alueen rajaus

Aloitetaan alueen rajaamisella. Se onnistuu esimerkiksi 
[geojson.io](https://geojson.io/) -palvelussa. Käyttääksesi palvelua et tarvitse 
käyttäjätunnusta.

Valitse karttanäkymän oikeasta laidasta *Draw a polygon* -työkalu ja rajaa sillä kartoitettava 
alue. Tallenna alue *Shapefile* (ESRi Shapefile) -muodossa valikon *Save->Shapefile* 
-toiminnolla.

![geojson.net](images/geojsonio.png)

Automaattista työnkulkua varten voit tallentaa ladatun ZIPin sellaisenaan
`data\source`-kansioon. Alla olevaa käsin ajettavaa komentoa varten pura ZIP
siten, että Shapefile-oheistiedostoineen sijaitsee polussa
`data\source\rajaus\layers\POLYGON.shp`. Korvaa polku komennossa, jos purku tuottaa
erilaisen rakenteen.

geojson.net -palvelu käyttää WGS-84, eli EPSG:4326 -koordinaattijärjestelmää. Sen sijaan maanmittauslaitos käyttää
kaikissa aineistoissaa ETRS-TM35FIN, eli EPSG:3067 -koordinaattijärjestelmää. Jäljempänä oletetaan, että rajaus
annetaan ETRS-TM35FIN -muodossa, joten rajaus on tarpeen muuttaa ETRS-TM35FIN -muotoon.

Muunna aluerajaus MML:n käyttämään koordinaatistoon. Alla ja jatkossa komennot suoritetaan
aktivoidussa Miniforge Promptissa projektikansiossa `Documents\Kaitajarvi`:

```
> ogr2ogr -t_srs EPSG:3067 data\output\boundary.gpkg data\source\rajaus\layers\POLYGON.shp -nln boundary
```
Myöhemmät komennot voi ajaa samassa ikkunassa. Jos avaat uuden ikkunan, aktivoi `mapping`
ja siirry uudelleen projektikansioon.

## Aineistot

Tarvittavat avoimet aineistot saadaan seuraavista palveluista:
* [Maanmittauslaitoksen (MML) avoimien aineistojen tiedostopalvelu](https://tiedostopalvelu.maanmittauslaitos.fi/tp/kartta)
* [MapAnt](https://mapant.fi/)
* [OpenStreetMap](https://www.openstreetmap.org/)

### Maanmittauslaitoksen (MML) avoimet aineistot

Lataa MML:n avoimet aineistot palvelusta:
  https://tiedostopalvelu.maanmittauslaitos.fi/tp/kartta

Valitse noudettavan materiaalin tyyppi yksi kerraallaan ja klikkaa sen jälkeen haluamaasi aluetta.
Lista noudettavasta materiaalista muodostuu oikeaan reunaan. Noudettavia materiaaleja ovat:
* orto- ja vääräväri-kuvat (JP2000 -formaatti)
* laserkeilaus-, eli pistepilviaineisto (mielellään stereomalliluokiteltu, laz-formaatti)
* Maastotietokanta, kaikki kohteet (GeoPackage, gpkg -muoto)
* kiinteistörekisterikartta, vektori, kaikki kohteet (GeoPackage)

![MML](images/MML.png)

Tee lataustilaus ja odota, että saat sähköpostiisi latauslinkin. Automaattinen
työnkulku lukee myös purkamattomat ZIPit mistä tahansa `data\source`-kansion
alikansiosta. Alla olevia käsin ajettavia esimerkkejä varten lataa ja pura aineistot
omiin lähtöaineistokansioihinsa: pistepilvet kansioon `data\source\lidar`, ortokuvat
kansioon `data\source\orto`, väärävärikuvat kansioon `data\source\vaaravari`,
maastotietokanta kansioon `data\source\maastotietokanta` ja kiinteistörekisterikartta
kansioon `data\source\kiinteistot`. Korvaa jäljempänä esimerkkitiedostonimet omillasi.

### MapAnt

Hae MapAnt -kartta palvelusta https://www.mapant.fi/. Tuonti käynnistetään *Export* -toiminnolla, jonka jälkeen 
hiirellä rajataan kartalta noudettava suorakaiteenmuotoinen alue. Käytä tuonnissa tarkinta mahdollista lähennystasoa
(vaihtelee tuotavan alueen koon mukaan) ja muotona georeferoitua PNG:tä (Format="Georeferenced PNG"):

![MapAnt](images/mapant.png)

Automaattiselle työnkululle riittää ZIP `data\source`-kansiossa. Käsin ajettavia
esimerkkejä varten pura ZIP kansioon `data\source\mapant` ja säilytä PNG:n sijaintitiedot.

### OpenStreetMap (OSM)

OSM -palvelu löytyy osoitteesta https://openstreetmap.org/. Aineiston voi rajata ja tuoda karttanäkymästä *Export* -toiminnolla.
Kopioi ladattu `map.osm` hakemistoon `data\source\osm`.

![OSM](images/OSM.png)

## Aineiston valmistelu

### Automaattinen työnkulku

Vaihtoehtona alla oleville yksittäisille komennoille `utils\workflow.py` tuottaa
valitut tulokset ja niiden tarvitsemat välitulokset. Se etsii lähtöaineistot
`data\source`-kansiosta ja sen alikansioista sekä ZIP-paketeista. Kansionimet
eivät määrää aineiston lajia. Aja komennot
projektikansiossa aktivoidussa Miniforge Promptissa, esimerkiksi:

```bat
python utils\workflow.py contours vegetation
python utils\workflow.py mapant orthophoto false_color osm terrain_database property_boundaries
```

Käytettävissä olevat targetit ovat:

| Target | Tulos |
|---|---|
| `classify` | Tunnistaa ja luokittelee lähdeaineistot |
| `boundary` | Rajaus (`output\boundary.gpkg`) |
| `merged`, `ground`, `dem`, `dem_dense` | Pistepilven ja DEM:n välitulokset (`tmp`) |
| `contours` | Tuotavat korkeuskäyrät |
| `contours_dense`, `hillshade`, `tri` | Tarkkojen käyrien kuva, rinnevarjostus ja TRI |
| `vegetation` | Vihreän kasvillisuuden ja avoimien alueiden kuvat sekä välitulokset |
| `mapant`, `orthophoto`, `false_color`, `osm`, `terrain_database`, `property_boundaries` | Vastaavat rajatut aineistot |

Luokittelussa `orthophoto` tarkoittaa ortokuvaa, `false_color` väärävärikuvaa,
`terrain_database` maastotietokantaa ja `property_boundaries` kiinteistörajoja.
Tulos- ja välitiedostot nimetään englanniksi. Esimerkiksi rajauksen taso on
`boundary` ja kiinteistörajojen tulostaso `property_boundaries`.

Esimerkiksi `vegetation` tuottaa tarvittaessa myös rajauksen, maanpisteet ja DEM:n.
Jo ajantasaiset vaiheet ohitetaan. Työkalu ilmoittaa kunkin vaiheen alkamisen,
ohituksen ja valmistumisen sekä näyttää komentojen oman tulosteen; pitkän komennon
aikana se ilmoittaa myös kuluneen ajan. Tarkkaa prosenttia ei ole kaikissa vaiheissa.

Työnkulku tunnistaa GDALin avaamia rastereita ja vektoreita sekä LAS/LAZ-pistepilviä.
Se ehdottaa jokaiselle tunnistetulle aineistolle lajia, joka vahvistetaan Enterillä
tai vaihdetaan kirjoittamalla listassa näkyvä laji; `ignore` ohittaa aineiston.
Ehdotus perustuu myös tiedostonimeen eikä esimerkiksi erota varmasti orto- ja
väärävärikuvia. Jos rajauksessa on useita polygonitasoja, valitse taso.
Tuntemattomat tiedostot ilmoitetaan ja ohitetaan.

Valinnat tallennetaan tiedostoon `data\source\source-index.json`. Luokittelu
ajetaan automaattisesti ja vain uusista tai muuttuneista aineistoista kysytään.
Kaikkia valintoja voi tarkastella ja muuttaa komennolla:

```bat
python utils\workflow.py classify --review
```

Luokittelu tarvitsee syötettä komentoriviltä; ilman sitä puuttuvat valinnat
aiheuttavat virheen. ZIPit puretaan välimuistiin `data\tmp\.source-cache`, ei
alkuperäisten aineistojen päälle. Sisäkkäisiä ZIPejä ei tueta. Jos välimuistin
sisältöä on muutettu, poista virheilmoituksessa mainittu välimuistikansio.

Pistepilviä ja saman lajin orto- tai väärävärirastereita voi olla useita.
Rajauksia, MapAnt-kuvia, OSM-aineistoja ja maastotietokanta- tai
kiinteistöaineistoja pitää kutakin olla yksi. Formaatin vaatimat oheistiedostot
on säilytettävä yhdessä. MapAnt-kuvalle ilman koordinaattijärjestelmää oletetaan
EPSG:3067; muilla rastereilla tulee olla oikea koordinaattijärjestelmä.
Kiinteistöjen yksitasoisesta vektoriaineistosta käytetään sen ainoaa tasoa;
monitasoisesta GeoPackagesta yhdistetään
`_kiinteistoraja`-päätteiset tasot alla kuvatuin kenttävaatimuksin. Rajauksen
on sisällettävä yksi polygoni tai multipolygoni. Työkalu
pysähtyy, jos tarvittava aineisto tai valinta puuttuu.

Asetuksia voi muuttaa komentorivillä. Esimerkiksi:

```bat
python utils\workflow.py vegetation --green-thresholds 0.15 0.35 0.55 --open-canopy-max 0.15
python utils\workflow.py dem --resolution 1 --radius 3 --window 1 contours --interval 0.5
```

Yhteiset asetukset, kuten `--data`, annetaan ennen ensimmäistä targettia ja ne
välitetään kaikille vaiheille. Targetin asetukset annetaan heti kyseisen targetin
jälkeen, ennen seuraavaa targettia. Sama target voidaan antaa vain kerran.
Jos haluat muuttaa riippuvuuden asetuksia, anna riippuvuuskin targettina kuten
yllä `dem` ennen `contours`-targettia.

Muutettu asetus säilyy kyseiselle targetille seuraavissa ajoissa, myös silloin
kun se suoritetaan vain riippuvuutena. `dem`- ja `dem_dense`-targettien
asetukset ovat `--resolution`, `--radius` ja `--window`. Targeteilla
`contours` ja `contours_dense` on kummallakin oma `--interval`.
Kasvillisuudelle ovat käytettävissä
`--cell-size`, `--lower`, `--upper`, `--min-returns`, `--green-thresholds`,
`--open-green-max`, `--open-canopy-max` sekä `--assume-epsg3067` (sen voi
perua asetuksella `--no-assume-epsg3067`). Oletusarvot vastaavat alla kuvattuja
käsittelyvaiheita. Yhteiset asetukset ja targetit sekä yksittäisen targetin
asetukset näkyvät komennoilla:

```bat
python utils\workflow.py --help
python utils\workflow.py dem --help
python utils\workflow.py vegetation --help
```

Asetukset ja vaiheiden ohjaustiedot ovat kansiossa `data\tmp\.workflow`.
Lähtötiedostojen muutokset tunnistetaan tiedostonimen, koon ja muutosajan perusteella;
asetusten muutokset vaikuttavat vain niistä riippuviin vaiheisiin. Tuotosten sisältö
tarkistetaan ennen uudelleenkäyttöä ja korvaamista, mikä voi viedä aikaa isoilla
tiedostoilla. Käsittelykoodin muuttuminen voi aiheuttaa tuotosten uudelleen-
generoinnin. Uudet tuotokset valmistellaan ensin väliaikaisesti, ja epäonnistunut
vaihe ajetaan seuraavalla kerralla uudelleen.

**Työkalu ei korvaa käsin tehtyä eikä käyttäjän muuttamaa tiedostoa.** Jos
samanniminen tiedosto on jo olemassa, siirrä se itse talteen tai käytä toista
datakansiota. Myös aiemmin eri nimillä tuotetut tiedostot jäävät paikalleen.
Windowsissa pelkkä kirjainkoon muutos ei tee tiedostonimestä eri nimeä: jos
esimerkiksi aiempi `Hillshade.tif` estää uuden `hillshade.tif`-tiedoston
luonnin, siirrä vanha tiedosto itse talteen. Jos poistat `data\tmp`-kansion, myös tiedot työkalun aiemmista
tuotoksista poistuvat: jäljelle jääneitä tuloksia ei enää voi tunnistaa työkalun
omiksi eikä niitä korvata automaattisesti. Älä aja kahta työnkulkua samassa
datakansiossa yhtä aikaa. Jos ajo keskeytyy niin, että lukitustiedosto
`data\tmp\.workflow\lock` jää paikalleen, varmista ettei ajo ole enää käynnissä
ja poista vain kyseinen tiedosto ennen uutta ajoa.

Testiaineistojen kanssa voi käyttää samaa työkalua repositorion juuresta:

```bat
python utils\workflow.py --data tests\data vegetation
```

Alla olevat komennot ovat vaihtoehtoinen tapa suorittaa vaiheet käsin.

### MapAnt -kartan valmistelu

Rajataan kartoitettava alue:

```
> gdalwarp -cutline data\output\boundary.gpkg -crop_to_cutline -dstalpha -s_srs EPSG:3067 ^
            -co COMPRESS=JPEG data\source\mapant\MapAnt.png data\output\mapant.tif
```

Tässä vaiheessa on luontevaa luoda OOM -kartta ja tuoda sinne edellä synnytetty `data\output\mapant.tif` taustakartaksi
georeferointeineen ja erannon asetuksineen (kts. pikakartan valmistusohjetta). Maanmittauslaitos tuottaa Ilmatieteenlaitoksen erantomittausten pohjalta [erantokarttaa](https://www.maanmittauslaitos.fi/kartat-ja-paikkatieto/kartat/erantokartta), jonka mukaan eranto kannattaa OOM:ssä asettaa.

### Ortoilmakuvien valmistelu

Yhdistetään ja rajataan kuvat:

```
> gdalbuildvrt data\tmp\orthophoto_merged.vrt data\source\orto\M4211E.jp2 data\source\orto\M4211F.jp2
> gdalwarp -cutline data\output\boundary.gpkg -crop_to_cutline -dstalpha -s_srs EPSG:3067 ^
           -co compress=JPEG data\tmp\orthophoto_merged.vrt data\output\orthophoto.tif
```
> [!TIP]
> Pieniä rasteritiedostoja voi yhdistää myös komennolla `gdalwarp`:
> ```
> > gdalwarp data\source\orto\M4211E.jp2 data\source\orto\M4211F.jp2 data\tmp\orthophoto_merged.tif
> ```

Tässä vaiheessa on jälleen hyvä avata syntynyt `data\output\orthophoto.tif` luotavan kartan taustakartaksi.

Väärävärikuvat käsitellään samalla tavalla, mutta omasta hakemistostaan:

```
> gdalbuildvrt data\tmp\false_color_merged.vrt data\source\vaaravari\M4211E.jp2 data\source\vaaravari\M4211F.jp2
> gdalwarp -cutline data\output\boundary.gpkg -crop_to_cutline -dstalpha -s_srs EPSG:3067 ^
           -co compress=JPEG data\tmp\false_color_merged.vrt data\output\false_color.tif
```

Väärävärikuvan avulla voi tutkia esimerkiksi kasvillisuuskuvioiden rajoja. Väri ei kuitenkaan
sellaisenaan kerro maaston kulkukelpoisuutta; vertaa sitä ortokuvaan ja laserpohjaan.

### Kiinteistörajojen valmistelu ja tuonti

Tarkista ensin ladatun GeoPackagen tasojen nimet. Korvaa esimerkin tiedostonimi omallasi:

```
> ogrinfo -so data\source\kiinteistot\kiinteistorekisterikartta.gpkg
```

Jos tiedostossa on yksi haluttu kiinteistörajataso, rajaa se seuraavasti. Korvaa
`TASON_NIMI` listauksessa näkyvällä nimellä:

```
> ogr2ogr -f GPKG -clipsrc data\output\boundary.gpkg -nln property_boundaries ^
    data\output\property_boundaries.gpkg data\source\kiinteistot\kiinteistorekisterikartta.gpkg TASON_NIMI
```

Jos rajausalueen kiinteistörajat ovat usealla tasolla, ne voi yhdistää samalla kun
rajataan. Esimerkiksi aineistossa, jossa ovat tasot `M4211C_kiinteistoraja` ja
`M4211E_kiinteistoraja` ja alla näkyvät kentät:

```
> ogr2ogr -f GPKG -clipsrc data\output\boundary.gpkg -dialect SQLite ^
    -sql "SELECT geom, ID, LAJI, LAHDEAINEI, INTERPOLOI FROM M4211C_kiinteistoraja UNION SELECT geom, ID, LAJI, LAHDEAINEI, INTERPOLOI FROM M4211E_kiinteistoraja" ^
    -nln property_boundaries data\output\property_boundaries.gpkg data\source\kiinteistot\kiinteistorekisterikartta.gpkg
```

Korvaa tasonimet oman aineiston nimillä ja lisää tarvittaessa vastaavia `UNION SELECT`
-osia. Kenttien ja geometriakentän nimet voi tarkistaa komennolla
`ogrinfo -so data\source\kiinteistot\kiinteistorekisterikartta.gpkg TASON_NIMI`; niiden on vastattava
toisiaan yhdistettävillä tasoilla. `UNION` poistaa vain kaikilta valituilta kentiltään
ja geometrialtaan identtiset rivit, ei välttämättä muita päällekkäisiä rajoja. Jos tasot
ovat eri tiedostoissa, niitä ei voi yhdistää tällä esimerkillä suoraan.

Komennot luovat uuden `data\output\property_boundaries.gpkg`-tiedoston; käytä seuraavassa ajossa
uutta tulostiedoston nimeä tai poista edellinen tulos. Lopputulos voidaan tuoda
_taustakarttana_ OOM-karttaan.

### OpenStreetMap -kartan valmistelu ja tuonti

OSM -kartta ei käytä MML:n käyttämää koordinaattijärjestelmää, joten se pitää muuttaa samalla kun rajataan alue:

```
> ogr2ogr -t_srs EPSG:3067 -clipsrc data\output\boundary.gpkg data\output\osm.gpkg data\source\osm\map.osm
```

Lopputuloksena syntyvä `data\output\osm.gpkg` on yleensä mielekästä avata taustakarttana. Tällöin taustakartan
avaulla piirretään taustakartan halutut kohteet myös OOM-karttaan.

Jos OSM-kartta sisältää huomattavan paljon kartalle sellaisenaan tuotavia kohteita (esimerkiksi polkuja), voi olla
mielekästä tuoda OSM-kartta OOM-karttaan sellaisenaan. Tuotuun karttaan sovelletaan sellaisenaan `OSM-ISOM2017.crt`
-translaaatiotaulua.

### Maastotietokannan valmistelu ja tuonti

Rajataan maastotietokanta:

```
> ogr2ogr -nlt PROMOTE_TO_MULTI -clipsrc data\output\boundary.gpkg ^
    data\output\terrain_database.gpkg data\source\maastotietokanta\maastotietokanta_kaikki.gpkg
```

Lopputuloksena syntyvä `data\output\terrain_database.gpkg` tuodaan OOM -karttaan. Maastotietokannan symbolit muutetaan OMAP -symboleiksi
lataamalla `utils\MTK-ISOM2017.crt` -tiedosto. Hyödyttömiä symboleita voi tässä vaiheessa poistaa tai piilottaa.

> [!TIP]
> Käytännössä voi myös käyttää OMAP:n "Etsi ..." -toimintoa ja hakea symbolityyppi kerrallaan kaikki tässä vaiheessa purppuralla
> kuvatut lopulliseen karttaan halutut objektit ja muuttaa ne OOM:n "Vaihda symbolia" -toiminnolla halutuksi suunnistuskarta symboliksi.
> Vaikka erilaisia symboleja on varsin paljon, on työ silti varsin kohtuullinen (ehkä kehitän tähän jossain kohtaa jotakin...).

### Laserpistepilven valmistelu ja tuonti

Jos pistepilvitiedostoja on useita, yhdistetään ne:

```
> pdal merge data\source\lidar\M4211E4.laz data\source\lidar\M4211F3.laz data\tmp\merged.laz
```

Jos tiedostoja on vain yksi, käytä sen polkua seuraavassa komennossa
`data\tmp\merged.laz`-tiedoston sijasta.

Kartan korkeuskuvauksen kannalta vain maanpintaa kuvaavat "ground", eli "class 2" -pisteet
tarvitaan. Muut, esimerkiksi kasvillisuutta tai vesistöjä kuvaavat pisteet suodatetaan pois:

```
> pdal translate -i data\tmp\merged.laz -o data\tmp\merged_ground.laz ^
			-f range --filters.range.limits="Classification[2:2]"
```

Pistepilviaineiston rajaaminen kattamaan vain tarvittava alue edellyttää rajausta 
*WKT* (Well Known Text) -muodossa:

```
> ogrinfo data\output\boundary.gpkg boundary -q -nomd | findstr POLYGON > data\tmp\boundary.wkt
> set /p boundary=<data\tmp\boundary.wkt
```
(Rajauksen pitää olla alle 1024 merkkiä! Rajaukseen käytetyn tason nimi on tässä `boundary`.)
 
Tämän jälkeen tarvittava materiaali voidaan rajata:

```
> pdal translate -i data\tmp\merged_ground.laz -o data\tmp\ground.laz ^
			-f crop --filters.crop.polygon="%boundary%"
```
(pdal ei salli skandimerkistön käyttöä tiedoston nimissä!)

Seuraavaksi rajausta, maanpitaa kuvaavasta pistepilvestä tehdään *DEM* (Digital Elevation Model):

```
> pdal translate -i data\tmp\ground.laz -o data\tmp\dem.tif ^
			-w gdal --writers.gdal.resolution=0.2 --writers.gdal.radius=3 ^
			--writers.gdal.window_size=1 --writers.gdal.output_type="idw"
```

Lopuksi DEM muutetaan käyräviivaksi (puolen metrin käyrävälein):

```
> gdal_contour -i 0.5 -a "elev" data\tmp\dem.tif data\output\contours.gpkg
```

> [!TIP]
> MML:n uudella 5p/m<sup>2</sup> -materiaalilla voi olla mielekästä tehdä kaksi DEM-mallia: toinen kartalle
> tulevien käyrien kuvaamiseen (kts. ohjeet jatkossa) ja toinen pohja-aineistoksi maastotyössä, esim. kivien,
> jyrkänteiden ja pienten maaston muotojen kuvaamiseen.
>
> Käyrien kuvaamiseen karkeampi:
> ```
> > pdal translate -i data\tmp\ground.laz -o data\tmp\dem.tif ^
>			  -w gdal --writers.gdal.resolution=1.0 --writers.gdal.radius=3.0 ^
> 			  --writers.gdal.window_size=1 --writers.gdal.output_type="idw"
> ```
>
> Pohja-aineistoksi tarkempi:
> ```
> > pdal translate -i data\tmp\ground.laz -o data\tmp\dem_dense.tif ^
> 			  -w gdal --writers.gdal.resolution=0.2 --writers.gdal.radius=1.0 ^
>			  --writers.gdal.window_size=0 --writers.gdal.output_type="idw"
> > gdal_contour -i 0.5 -a "elev" data\tmp\dem_dense.tif data\tmp\contours_dense.gpkg
> ```
> 
> Varsinkin MML:n tarkemmalla laseraineistolla voi kannattaa tehdä myös käyristä tarkempi
> kuvatiedosto, jota on helpompi käyttää tausta-aineistona:
> ```
> > gdal_rasterize -of GTiff -ot Byte -tr 0.5 0.5 ^
> 			  -init 0 -init 0 -init 0 -init 0 ^
>			  -burn 0 -burn 0 -burn 0 -burn 255 ^
> 			  -co PHOTOMETRIC=RGB -co ALPHA=YES -co COMPRESS=DEFLATE ^
> 			  data\tmp\contours_dense.gpkg data\output\contours_dense.tif
> ```
>
> DEM-mallista voi tuottaa myös rinnevarjostuskuvan (multidirectional - varjostus useasta suunnasta):
> ```
> > gdaldem hillshade data\tmp\dem_dense.tif data\output\hillshade.tif -multidirectional -co compress=JPEG
> ```
> 
> ja niin ikään hyödyllisen TRI (Terrain Roughiness Index) -kuvan:
> ```
> > gdaldem TRI data\tmp\dem_dense.tif data\tmp\tri-data.tif -co compress=DEFLATE -co predictor=2
> > gdal_translate -scale 0 0.4 -ot Byte data\tmp\tri-data.tif data\output\tri.tif -co compress=JPEG
> ```

Syntynyt `data\output\contours.gpkg` sisältää korkeuskäyrät puolen metrin käyrävälillä.

Lopputulos `data\output\contours.gpkg` voidaan lisätä OOM -karttaan "Tuo" -toiminnolla. Tuonnin jälkeen OOM:n "Tag Editor" -ikkunassa
näkee kulloinkin valittuna olevan, tässä vaiheessa purppuralla viivalla kuvatun käyrän korkeuden merenpinnasta "elev" -attribuutissa.

Tämän jälkeen:
* Päätetään johtokäyrien taso. Kuvausohjeen mukaan johtokäyrä -symbolilla tulee kuvata korkeuskäyrä _"merkittävien rinteiden puolestavälistä"_.
* Valitaan johtokäyriksi muutettavat symbolit "Etsi..." -ikkunassa hakemalla symboleita, joissa attribuutti "elev" on valittu korkeustaso ("Etsi kaikki"). Kun ko. symbolit on valittuna, valitaan symboli-ikkunasta haluttu symboli ja painetaan "vaihda symboli" -nappia.
* ... toistetaan kaikille johtokäyrä, korkeuskäyrä ja apukäyrä -tasoille

![OOM](images/OOM.png)

... ja koko kartta edellä kuvattujen mekaanisten vaiheiden jäljiltä:
[Kaitajarvi](https://github.com/jjojala/mapping/raw/master/images/Kaitajarvi_raw.pdf)

### Kasvillisuuden ja avointen alueiden pohjakuvat

Alkuperäisestä luokitellusta pistepilvestä voi tehdä maastotyötä varten alustavat vihreän
kasvillisuuden ja avoimien alueiden taustakuvat. Nämä ovat **tutkittavia ehdotuksia**, eivät
valmiita ISOM-symboleita: esimerkiksi hakkuu, tie, pelto, rakennus tai vesi voi vaatia
eri tulkinnan. Vertaa kuvia MapAntiin, ortokuvaan, väärävärikuvaan ja maastotietokantaan
sekä tarkista kohteet maastossa.

Tarvitset sekä **alkuperäiset, kaikkia pisteluokkia sisältävät** LAS/LAZ-tiedostot että edellä
tuotetun maanpinnan mallin `data\tmp\dem.tif`. Älä käytä tässä syötteenä pelkkiä luokan 2 pisteitä
sisältävää `ground.laz`-tiedostoa. Pistepilven ja DEM:n vaakakoordinaatiston tulee olla
EPSG:3067; myös sen sisältävä yhdistelmäkoordinaatisto hyväksytään.
Mallin on katettava kartoitettava alue; sen NoData-alueilla tulosta ei lasketa.

Aja seuraavat komennot aktivoidussa Miniforge Promptissa.

Muunna jo valmisteltu `data\output\boundary.gpkg` WGS84-koordinaatiston GeoJSON-tiedostoksi.
Käsittele alkuperäiset pistepilvitiedostot:

```
> ogr2ogr -f GeoJSON -t_srs EPSG:4326 data\tmp\boundary.geojson data\output\boundary.gpkg boundary
> python utils\vegetation.py --boundary data\tmp\boundary.geojson --dem data\tmp\dem.tif ^
    --output data\output --temp data\tmp data\source\lidar\M4211E4.laz data\source\lidar\M4211F3.laz
```

Korvaa tiedostonimet omilla aineistoillasi; tiedostoja voi olla yksi tai useita. Jos olet jo
yhdistänyt **kaikki** pisteluokat tiedostoon `data\tmp\merged.laz`, voit käyttää sitä niiden sijasta.
Älä anna samaa aineistoa kahteen kertaan. Jos LAS-tiedostosta puuttuu koordinaatistotieto,
komento pysähtyy. Varmista tällöin ensin aineiston koordinaatisto; vain jos se todella on
EPSG:3067, lisää komentoon `--assume-epsg3067`. Ohjelma ei ylikirjoita olemassa olevia
tulostiedostoja: käytä uusia tulos- ja välituloshakemistoja seuraaville kokeiluille.
Molempien hakemistojen on oltava olemassa ja eri hakemistoja. `--temp` on pakollinen.

Lopputuloksina syntyvät georeferoidut GeoTIFF-tiedostot kansioon `data\output`:

* `vegetation_green.tif`: kolme alustavaa vihreän voimakkuutta läpinäkyvällä taustalla.
* `vegetation_open.tif`: keltaiset avoimen alueen ehdokkaat läpinäkyvällä taustalla. Keltainen
  ei erottele avointa ja puoliavointa eikä tunnista suoraan ISOM:n symbolia.
Välitulokset hakemistossa `data\tmp`:

* `vegetation_ratio.tif` ja `canopy_ratio.tif`: jatkuvat suhdeluvut raja-arvojen arviointia varten.
* `vegetation_counts.tif`: pisteiden määrät (kaikki käytetyt, ylärajan alapuolella,
  juoksukorkeudella, ylärajalla tai ylempänä, maanpinta, rakennus/vesi) ruuduittain.

Lisää kaksi ensimmäistä OOM:ään **taustakuvina**. Läpinäkyvä ruutu ei tarkoita automaattisesti
avointa tai hyväkulkuista aluetta: se voi olla myös epävarma tai luokittelematon. Jatkuvissa
suhdelukutiedostoissa epävarma ruutu on NoData.

Oletuksena alue jaetaan 3 × 3 metrin ruutuihin. Pisteen korkeus saadaan vähentämällä sen
korkeudesta kohdalle osuvan DEM-pikselin korkeus; maanpintaluokan korkeus asetetaan nollaksi.
Vihreyden suhdeluku on Karttapullauttimen perusperiaatteen mukainen **A/B**: A on 0,8–2,7 m:n
juoksukorkeudelle osuvien pisteiden määrä ja B kaikkien alle 2,7 m:n pisteiden määrä.
Yläraja ei kuulu kumpaankaan joukkoon. Mukaan otetaan luokittelemattomat sekä maanpinta- ja
kasvillisuusluokat (1–5); withheld-pisteet jätetään pois. Ruutu tarvitsee vähintään viisi B-pistettä,
ja rakennus- tai vesiluokan piste tekee ruudusta epävarman.

Oletusrajat vihreille ovat 0,2, 0,4 ja 0,6. Avoimen alueen ehdokkaassa pitää lisäksi olla
maanpintapiste, vihreyden suhdeluvun enintään 0,1 ja ylärajalla tai sen yläpuolella olevien
pisteiden osuuden kaikista käytetyistä pisteistä enintään 0,1. Tämä latvusosuus on vain
laserpalautteiden **likimääräinen indikaattori**, ei suora latvuspeittoprosentti. Luokittelemattomat
rakennukset, tiet ja vedet voivat edelleen tulla mukaan.

Nämä raja-arvot ovat kokeilun lähtöarvoja, **eivät kalibroituja ISOM-rajoja**. Tarkista tulokset
muutamalla tutulla alueella ja säädä esimerkiksi seuraavasti:

```
> mkdir data\output\vegetation2
> mkdir data\tmp\vegetation2
> python utils\vegetation.py --boundary data\tmp\boundary.geojson --dem data\tmp\dem.tif ^
    --output data\output\vegetation2 --temp data\tmp\vegetation2 --green-thresholds 0.15 0.35 0.55 ^
    --open-green-max 0.1 --open-canopy-max 0.15 data\tmp\merged.laz
```

Jos yhdistettyä pistepilveä ei ole, korvaa viimeinen polku alkuperäisen pistepilven
polulla tai usean alkuperäisen tiedoston poluilla.

Muut asetukset näkee komennolla
`python utils\vegetation.py --help`. Toteutus ei vielä sisällä Karttapullauttimen latvuskorkeus-,
taimikko- tai yksittäispalautepainotuksia; se ei siten pyri tuottamaan samaa kuvaa.
Pisteet luetaan paloissa, mutta DEM ja ruudukoiden laskurit ovat muistissa. Laajoilla alueilla
voi tarvita enemmän muistia. Varmista myös, että DEM:n ja rajauksen lähellä on riittävästi
maapisteitä: huono maastomalli vääristää kasvillisuuden korkeusluokitusta.

## Entä sitten?

Ennen maastoon ryntäämistä voi, ja kannattaa pohja-aineiston kanssa vähän jumpata, esimerkiksi:

* OSM -pohjista kannattaa tarkistaa mahdollisia kartalle kuvattavia kohteita. OSM-pohjissa on erityisesti taajamien liepeillä
  MTK:ta kattavampaa tietoa esimerkiksi poluista.
* Ortoilmakuvia kannattaa verrata kiinteistörajoihin. Jos ilmakuvasta näkyy hakkuu, joka näyttäisi rajautuvan kiinteistörajaan,
  kyseessä on melkoisella varmuudella myös maastossa selvästi erottuva kuvioraja. Ilmakuvista voi näkyä myös muita
  MTK-materiaalista puuttuvia kohteita.
* Myös MapAnt -karttaa kannattaa verrata kiinteistörajoihin. Jos MapAnt -kartassa aukko tai tiheikkö rajautuu kiinteistörajaan,
  kyseessä todennäköisesti on maastossa selvästi erottuva kuvioraja - erityisesti jos sama raja erottuu vielä ortoilmakuvassakin.
* Taajama- ja esimerkiksi mökkialueilla kiinteistörajojen perusteella voi kuvata tonttivihreät. Tässä on tosin huomattava, että
  isoilla, metsäisillä tonteilla koko tontti ei ole välttämättä kiellettyä aluetta.
* Korkeuskäyriä voi trimmailla melkein loputtomiin. Useimmat laserpohjista otetut käyrän mutkat eivät erotu maastossa, joten
  yleensä on aika turvallista pelkistää ja suoristaa käyräviivoja jo ennen maastotyötä - tosin maastossa käynnin jälkeen
  voi tulla yllätyksiäkin ja joskus jonkun muodon korostaminen maastokäynnin jälkeen tuntuu ilmeiseltä.

On myös muita avoimia materiaaleja:
* Esimerkiksi [Bing Aerial](https://www.bing.com/maps/aerial), [Google Maps](https://www.google.com/maps/) -ilmakuvista
  voi toisinaan näkyä jotakin sellaista, joka ei MML:n ortoilmakuvista irtoa. Kaikista palveluista kuvia ei saa georeferoituna,
  joten kohteiden todellisen sijainnin kanssa kannattaa olla tarkkana. Toisinaan kuvat voivat olla myös huomattavan vanhoja.
  Myös esimerkiksi kunnilta saattaa saada alueesta ilmakuvia.
* [Google Street View:n](https://mapstreetview.com/) avulla voit tsekkailla tien reunat
  ([esimerkki](https://github.com/jjojala/mapping/raw/master/images/GoogleStreetView.png)
  ja sama [livenä](https://mapstreetview.com/#10ksus_e4fmr_3n.a_0g42))
* Kuntien kaavakartat.
* [Vanhat painetut kartat](http://vanhatpainetutkartat.maanmittauslaitos.fi/) -palvelusta kannattaa kaivaa vanhoja karttoja.
  Vanhat kartat eivät ole georeferoituja ja niissä on (ennen vuotta 2003) myös eri projektio. Tästä syystä ne kannattaa
  asemoida aina kulloinkin käsiteltävän alueen perusteella paikalleen ennen käyttöä. Kun asemoinnin tekee huolella,
  vanhoista kartoista irtoaa yllättävän hyvää tietoa. Esimerkiksi nykyisin maastossa kuviorajoina erottuvat jo vuosia sitten
  paketoitujen peltojen reunat saa kätevästi poimittua vanhoista kartoista.
* [Strava Global Heatmap](https://www.strava.com/heatmap) -palvelusta voi nähdä Strava -käyttäjien yleisimmin käyttämiä
  GPS-jälkiä. Jäljistä on mahdollista piirtää esimerkiksi yleisesti käytetyt ulkoilureitit.
* Metsäkeskuksen metsänkäyttöilmoitukset. Kannattaa tutustua jo ennalta: [Metsäkeskuksen karttapalvelut](https://www.metsaan.fi/karttapalvelut) ja [Hakkuuaikomukset](https://www.metsakeskus.fi/fi/avoin-metsa-ja-luontotieto/tietoa-metsien-kaytosta/hakkuuaikomukset)
* Ympäristökeskuksen [Tarkka -palvelu](https://tarkka.syke.fi/eo-tarkka/map/), jossa on saatavilla tiuhaan päivittyvät satelliittivat (melko suttuisia ja pilvisyys haittaa, mutta päivittyvät useita kertoja viikossa).
* Aiemmat suunnistuskartat, luonnollisesti.

Työpöydän ääressä valmisteltu kartta voi näyttää esimerkiksi 
[tältä](https://github.com/jjojala/mapping/raw/master/images/Kaitajarvi.pdf). 
Sitten vaan maastoon tarkistamaan pohjatyön tulosta, korjaamaan ja täydentämään...

(Vertailun vuoksi kartta vuodelta 1993 löytyy [täältä](https://github.com/jjojala/mapping/raw/master/images/Kaitajarvi_1993.png),
Copyright 1993 (C) Tampereen Yritys).
