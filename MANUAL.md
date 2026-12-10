# Pohja-aineiston valmistelu yksittäisillä komennoilla

Tässä ohjeessa käsittelyvaiheet ajetaan erikseen Windowsin Miniforge Promptissa.
Ohjelmien asennus, aineistojen lataaminen ja automaattinen työnkulku on kuvattu
[pääohjeessa](README.md). Aktivoi `mapping`-ympäristö ja siirry projektikansioon
ennen komentojen suorittamista.

Esimerkit käyttävät seuraavia `data\source`-kansion alikansioita: `rajaus`,
`lidar`, `orto`, `vaaravari`, `maastotietokanta`, `kiinteistot`, `mapant` ja
`osm`. Luo ne tarvittaessa, pura aineistot niihin ja korvaa esimerkkien
tiedostonimet omillasi. Säilytä formaattien tarvitsemat oheistiedostot yhdessä.
Nämä alikansiot ovat vain käsin ajettavien esimerkkien järjestely, eivät
automaattisen työnkulun vaatimus. Luo myös `data\tmp` ja `data\output`.

Käsin tehdyt tuotokset eivät ole työnkulun omistamia. Älä kohdista komentoja
olemassa oleviin tuotoksiin: käytä tarvittaessa eri datakansiota.

## Alueen rajauksen muuntaminen

Pura rajaus-ZIP esimerkiksi niin, että tiedosto on polussa
`data\source\rajaus\layers\POLYGON.shp` ja sen Shapefile-oheistiedostot ovat
samassa kansiossa. Muunna rajaus lähdeaineiston koordinaatistosta
ETRS-TM35FIN-koordinaatistoon:

```bat
ogr2ogr -t_srs EPSG:3067 data\output\boundary.gpkg data\source\rajaus\layers\POLYGON.shp -nln boundary
```

## Käsittelyvaiheet

### Automaattiset karttakäyrät

Automaattinen `contours` käyttää omaa `dem_contours`-korkeusmalliaan. Sen
oletukset ovat 1 m:n solukoko, 3 m:n IDW-säde ja yhden solun täyttöikkuna.
Kasvillisuuden `dem` ja tarkan käyrärasterin `dem_dense` pysyvät erillisinä.
Esimerkiksi:

```bat
python utils\workflow.py dem_contours --resolution 2 --radius 5 --window 1 ^
  contours --interval 0.5 --contour-interval 5 --index-elevation 100 ^
  --simplify 1 --bezier-simplify 0.08 --map-scale 10000
```

`--interval` on lähtökäyrien väli metreinä (oletus 0,5), `--contour-interval`
kartan käyräväli (oletus 5 m) ja `--index-elevation` yhden johtokäyrän
absoluuttinen korkeus (oletus 0 m). Johtokäyrien väli on viisinkertainen
käyräväli. Käytä samaa indeksikorkeutta ja käyräväliä vierekkäisillä kartoilla.
Lähtöväliä tihennetään tarvittaessa, jotta myös puolivälitasot ovat mukana.

Samaan korkeuteen kuuluvat täsmälleen yhtyvät päät liitetään yhteen; aukkoja
ei kuro umpeen eikä haarautumiskohtia yhdistetä sokkona. Murtoviivat
yksinkertaistetaan parametrilla `--simplify` metreinä (oletus 1 m, 0 poistaa
yksinkertaistuksen). OOM-tiedostoon muodostetaan näistä kuutiolliset
Bézier-käyrät, joita yksinkertaistetaan vielä erikseen.
`--bezier-simplify` annetaan millimetreinä kartalla (oletus 0,08 mm):
mittakaavassa 1:10000 se vastaa 0,8 metriä ja 1:15000 1,2 metriä maastossa.
Arvo 0 poistaa vain Bézier-vaiheen yksinkertaistuksen.

Bézier-vaihe sovittaa peräkkäisiä osia yhdeksi kuutiolliseksi käyräksi
säilyttäen päiden sijainnit ja tangenttisuunnat. Sovituksen poikkeamaa
verrataan aina alkuperäiseen, ennen tätä vaihetta muodostettuun
Bézier-käyrään, joten virhe ei kerry peräkkäisistä sovituksista.
Ohjauspisteisiin perustuva varovainen raja tarkistaa koko käyräosan, ei vain
yksittäisiä näytepisteitä. Tallennuksen koordinaattipyöristys tulee tämän
lisäksi. Raja ei kuvaa kokonaispoikkeamaa lähtö-DEM:stä.
Suljettuihin käyriin säilytetään vähintään kolme ankkuria.
Menetelmä tekee vain kevyen esiyksinkertaistuksen eikä ole OOM:n oman
yksinkertaistuksen kopio. Lopullinen yksinkertaistus tehdään tarvittaessa
OOM:ssä. Käyrien keskinäistä leikkaamattomuutta ei taata.

* `output\contours.gpkg` sisältää yksinkertaistetut murtoviivat,
  koordinaatiston sekä kentät `ELEVATION` ja `CLASS`. Luokat ovat `INDEX`,
  `CONTOUR`, `FORMLINE` ja `UTIL`.
  `FORMLINE`-puolivälit luokitellaan, kun käyräväli on vähintään 5 m.
* `output\contours.omap` sisältää kaikki neljä luokkaa OOM:n Bézier-objekteina.
  Jokaisella objektilla on myös `CLASS`- ja `ELEVATION`-attribuutit, jotka
  näkyvät OOM:n Tag Editorissa. Myös `UTIL`-käyrät ovat mukana; valitse ne
  tarvittaessa luokan tai symbolin perusteella ja piilota tai poista ne
  varsinaisen kartan kopiosta.
  `--map-scale` on tiedoston mittakaavan nimittäjä
  (kokonaisluku, oletus 10000); se skaalaa Bézier-toleranssin maastometreiksi,
  mutta ei muuta metreinä annettua murtoviivan yksinkertaistusta.
  OOM-tiedoston symbolit ovat kokeellisia apusymboleita, eivät valmiita
  karttanormin symboleita.

OOM-karttaan viedään vain lähteen tasokoordinaatisto (esimerkiksi EPSG:3067),
ei korkeusjärjestelmää tai sen muunnosruudukkoa. Käyrien korkeudet säilyvät
GeoPackagen `ELEVATION`-kentässä muuttumattomina. Näin OOM ei tarvitse
LiDAR-aineiston korkeusjärjestelmän muunnosruudukkoa kartan sijoittamiseen.

Avaa OOM-tiedosto ensin erikseen ja tarkista sijainti, luokat sekä käyrien
muokattavuus. Kokeile sen jälkeen OOM:n **Tiedosto → Tuo** -toimintoa
varsinaisen kartan kopioon ja sovita symbolit. Tasokoordinaatistoon korjatun
karttatiedoston näkyminen taustakarttana sekä Bézier-käyrien toiminta on
varmennettu OOM:ssä. Myös attribuuttivienti ja kevyt Bézier-vaiheen
yksinkertaistus on kokeiltu.
Tarkka `contours_dense`-rasteri säilyy erillisenä maastotyön ja
yksityiskohtien tarkastelun apuna.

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

Automaattinen työnkulku tunnistaa myös uudemman MML-aineiston
`KiinteistorajanSijaintitiedot`-tason. Se rajataan alkuperäisine kenttineen;
alla kuvatut vanhemman aineiston yhdistämisen kenttävaatimukset eivät koske
tätä tasoa.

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

Seuraava käsin tehtävä esimerkki tuottaa luokittelemattomat, tarkkaan DEM:iin
perustuvat murtoviivat; se ei tee yllä kuvattua automaattista karttakäyrien
käsittelyä. Käytä erillistä datakansiota, jotta tulos ei törmää työnkulun
tuotokseen. DEM muutetaan käyräviivaksi puolen metrin käyrävälein:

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
> > pdal translate -i data\tmp\ground.laz -o data\tmp\dem_contours.tif ^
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
