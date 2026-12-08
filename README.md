# Suunnistuskartan pohja-aineiston valmistelu avoimista aineistoista OOM:lle

## Ohjelmat

Kaikki käytetyt ohjelmat ovat ilmaisia. Alla oleva ohje käyttää Windowsin
komentotulkkia. Kehitysympäristön ja WSL:n ohjeet ovat [kehittäjäohjeessa](KEHITTAJALLE.md).

* Asenna [OpenOrienteering Mapper](https://www.openorienteering.org/) ("OOM").
* Asenna [Miniforge](https://github.com/conda-forge/miniforge): valitse Windows-asennusohjelma
  koneesi arkkitehtuurille ja säilytä asennuksessa Start-valikon pikakuvakkeet.
  OSGeo4W:tä ei tarvita.
* Lataa tämän repositorion [GitHub-sivulta](https://github.com/jjojala/mapping) **Code → Download ZIP**
  ja pura ZIP esimerkiksi kansioon `Documents\mapping`. Avaa tarvittaessa puretun kansion
  alikansio: oikeassa kansiossa ovat `environment.yml` ja `utils`.

Käynnistä Start-valikosta **Miniforge Prompt**. Siirry purettuun kansioon, luo ympäristö
ja aktivoi se (korvaa polku, jos purit ZIPin muualle):

```bat
cd /d "%USERPROFILE%\Documents\mapping"
conda env create -f environment.yml
conda activate mapping
gdalinfo --version
gdalinfo --formats | findstr JP2OpenJPEG
pdal --version
python -c "import osgeo, laspy, lazrs, numpy, rasterio, pyproj"
```

Ympäristön luonti tarvitsee verkkoyhteyden ja tehdään vain kerran. Jos jokin tarkistus
epäonnistuu, korjaa virhe ennen jatkamista. Uudessa Miniforge Prompt -ikkunassa aktivoi
ympäristö uudelleen komennolla `conda activate mapping`. Jos `environment.yml` muuttuu,
päivitä ympäristö puretun paketin kansiossa komennolla `conda env update -f environment.yml`.

Paketin `utils`-kansiossa ovat myös MTK:n translaatiotaulukko
[`MTK-ISOM2017.crt`](utils/MTK-ISOM2017.crt) ja [`contours.py`](utils/contours.py).

## Valmistelut

Tehdään kansio projektille haluttuun paikkaan, esim. `Documents\Kaitajarvi` ja sen alle seuraavat kansiot.
Kopioi myös puretun paketin `utils`-kansio projektikansioon:
```
Documents\
	+ Kaitajarvi\
		+ tmp\		-- tänne tuodaan tilapäistiedostot
		+ field\	-- tänne luodaan karttatiedosto ja tuodaan kaikki kartanteon
				-- aikana tallennettavat, pysyvät tiedostot
		+ utils\	-- skriptit ja translaatiotaulukko puretusta paketista
```

Siirry aktivoidussa Miniforge Promptissa projektikansioon:

```bat
cd /d "%USERPROFILE%\Documents\Kaitajarvi"
```

Kun valmistelu on valmis, voi `tmp` -kansion halutessaan poistaa.

### Alueen rajaus

Aloitetaan alueen rajaamisella. Se onnistuu esimerkiksi 
[geojson.io](https://geojson.io/) -palvelussa. Käyttääksesi palvelua et tarvitse 
käyttäjätunnusta.

Valitse karttanäkymän oikeasta laidasta *Draw a polygon* -työkalu ja rajaa sillä kartoitettava 
alue. Tallenna alue *Shapefile* (ESRi Shapefile) -muodossa valikon *Save->Shapefile* 
-toiminnolla.

![geojson.net](images/geojsonio.png)

Pura ladattu tiedosto esimerkiksi tekemääsi hakemistoon `tmp`.

geojson.net -palvelu käyttää WGS-84, eli EPSG:4326 -koordinaattijärjestelmää. Sen sijaan maanmittauslaitos käyttää
kaikissa aineistoissaa ETRS-TM35FIN, eli EPSG:3067 -koordinaattijärjestelmää. Jäljempänä oletetaan, että rajaus
annetaan ETRS-TM35FIN -muodossa, joten rajaus on tarpeen muuttaa ETRS-TM35FIN -muotoon.

Muunna aluerajaus MML:n käyttämään koordinaatistoon. Alla ja jatkossa komennot suoritetaan
aktivoidussa Miniforge Promptissa projektikansiossa `Documents\Kaitajarvi`:

```
> ogr2ogr -t_srs EPSG:3067 field\rajaus.gpkg tmp\layers\POLYGON.shp -nln rajaus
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

Tee lataustilaus ja odota, että saat sähköpostiisi latauslinkin. Lataa aineistot ja kopioi ne esimerkiksi tekemääsi
hakemistoon `tmp`. Pura zip -paketit. *Huom!* Orto- ja väärävärikuvat ovat saman nimisiä, joten tallenna ne omiin 
alahakemistoihinsa `tmp\orto\` ja `tmp\vaaravari`.

### MapAnt

Hae MapAnt -kartta palvelusta https://www.mapant.fi/. Tuonti käynnistetään *Export* -toiminnolla, jonka jälkeen 
hiirellä rajataan kartalta noudettava suorakaiteenmuotoinen alue. Käytä tuonnissa tarkinta mahdollista lähennystasoa
(vaihtelee tuotavan alueen koon mukaan) ja muotona georeferoitua PNG:tä (Format="Georeferenced PNG"):

![MapAnt](images/mapant.png)

Pura ladattu zip-tiedosto `tmp` -kansioon.

### OpenStreetMap (OSM)

OSM -palvelu löytyy osoitteesta https://openstreetmap.org/. Aineiston voi rajata ja tuoda karttanäkymästä *Export* -toiminnolla.
Kopioi ladattu `map.osm` hakemistoon `tmp`.

![OSM](images/OSM.png)

## Aineiston valmistelu

### MapAnt -kartan valmistelu

Rajataan kartoitettava alue:

```
> gdalwarp -cutline field\rajaus.gpkg -crop_to_cutline -dstalpha -s_srs EPSG:3067 ^
            -co COMPRESS=JPEG tmp\MapAnt.png field\MapAnt.tif
```

Tässä vaiheessa on luontevaa luoda OOM -kartta ja tuoda sinne edellä synnytetty `field\MapAnt.tif` taustakartaksi
georeferointeineen ja erannon asetuksineen (kts. pikakartan valmistusohjetta). Maanmittauslaitos tuottaa Ilmatieteenlaitoksen erantomittausten pohjalta [erantokarttaa](https://www.maanmittauslaitos.fi/kartat-ja-paikkatieto/kartat/erantokartta), jonka mukaan eranto kannattaa OOM:ssä asettaa.

### Ortoilmakuvien valmistelu

Yhdistetään ja rajataan kuvat:

```
> gdalbuildvrt tmp\orto-merged.vrt tmp\orto\M4211E.jp2 tmp\orto\M4211F.jp2
> gdalwarp -cutline field\rajaus.gpkg -crop_to_cutline -dstalpha -s_srs EPSG:3067 ^
           -co compress=JPEG tmp\orto-merged.vrt field\Orto.tif
```
> [!TIP]
> Pieniä rasteritiedostoja voi yhdistää myös komennolla `gdalwarp`:
> ```
> > gdalwarp tmp\orto\M4211E.jp2 tmp\orto\M4211F.jp2 tmp\orto-merged.tif
> ```

Tässä vaiheessa on jälleen hyvä avata syntynyt `field\Orto.tif` luotavan kartan taustakartaksi.

Väärävärikuvat käsitellään samalla tavalla, mutta omasta hakemistostaan:

```
> gdalbuildvrt tmp\vaaravari-merged.vrt tmp\vaaravari\M4211E.jp2 tmp\vaaravari\M4211F.jp2
> gdalwarp -cutline field\rajaus.gpkg -crop_to_cutline -dstalpha -s_srs EPSG:3067 ^
           -co compress=JPEG tmp\vaaravari-merged.vrt field\Vaaravari.tif
```

Väärävärikuvan avulla voi tutkia esimerkiksi kasvillisuuskuvioiden rajoja. Väri ei kuitenkaan
sellaisenaan kerro maaston kulkukelpoisuutta; vertaa sitä ortokuvaan ja laserpohjaan.

### Kiinteistörajojen valmistelu ja tuonti

Tarkista ensin ladatun GeoPackagen tasojen nimet. Korvaa esimerkin tiedostonimi omallasi:

```
> ogrinfo -so tmp\kiinteistorekisterikartta.gpkg
```

Jos tiedostossa on yksi haluttu kiinteistörajataso, rajaa se seuraavasti. Korvaa
`TASON_NIMI` listauksessa näkyvällä nimellä:

```
> ogr2ogr -f GPKG -clipsrc field\rajaus.gpkg -nln kiinteistorajat ^
    field\Kiinteistorajat.gpkg tmp\kiinteistorekisterikartta.gpkg TASON_NIMI
```

Jos rajausalueen kiinteistörajat ovat usealla tasolla, ne voi yhdistää samalla kun
rajataan. Esimerkiksi aineistossa, jossa ovat tasot `M4211C_kiinteistoraja` ja
`M4211E_kiinteistoraja` ja alla näkyvät kentät:

```
> ogr2ogr -f GPKG -clipsrc field\rajaus.gpkg -dialect SQLite ^
    -sql "SELECT geom, ID, LAJI, LAHDEAINEI, INTERPOLOI FROM M4211C_kiinteistoraja UNION SELECT geom, ID, LAJI, LAHDEAINEI, INTERPOLOI FROM M4211E_kiinteistoraja" ^
    -nln kiinteistorajat field\Kiinteistorajat.gpkg tmp\kiinteistorekisterikartta.gpkg
```

Korvaa tasonimet oman aineiston nimillä ja lisää tarvittaessa vastaavia `UNION SELECT`
-osia. Kenttien ja geometriakentän nimet voi tarkistaa komennolla
`ogrinfo -so tmp\kiinteistorekisterikartta.gpkg TASON_NIMI`; niiden on vastattava
toisiaan yhdistettävillä tasoilla. `UNION` poistaa vain kaikilta valituilta kentiltään
ja geometrialtaan identtiset rivit, ei välttämättä muita päällekkäisiä rajoja. Jos tasot
ovat eri tiedostoissa, niitä ei voi yhdistää tällä esimerkillä suoraan.

Komennot luovat uuden `field\Kiinteistorajat.gpkg`-tiedoston; käytä seuraavassa ajossa
uutta tulostiedoston nimeä tai poista edellinen tulos. Lopputulos voidaan tuoda
_taustakarttana_ OOM-karttaan.

### OpenStreetMap -kartan valmistelu ja tuonti

OSM -kartta ei käytä MML:n käyttämää koordinaattijärjestelmää, joten se pitää muuttaa samalla kun rajataan alue:

```
> ogr2ogr -t_srs EPSG:3067 -clipsrc field\rajaus.gpkg field\OSM.gpkg tmp\map.osm
```

Lopputuloksenä syntyvä `Osm.gpkg` on yleensä mielekästä avata taustakarttana. Tällöin taustakartan
avaulla piirretään taustakartan halutut kohteet myös OOM-karttaan.

Jos OSM-kartta sisältää huomattavan paljon kartalle sellaisenaan tuotavia kohteita (esimerkiksi polkuja), voi olla
mielekästä tuoda OSM-kartta OOM-karttaan sellaisenaan. Tuotuun karttaan sovelletaan sellaisenaan `OSM-ISOM2017.crt`
-translaaatiotaulua.

### Maastotietokannan valmistelu ja tuonti

Rajataan maastotietokanta:

```
> ogr2ogr -nlt PROMOTE_TO_MULTI -clipsrc field\rajaus.gpkg tmp\mtk_rajattu.gpkg tmp\maastotietokanta_kaikki.gpkg
```

Lopputuloksena syntyvä `tmp\mtk_rajattu.gpkg` tuodaan OOM -karttaan. Maastotietokannan symbolit muutetaan OMAP -symboleiksi
lataamalla `utils\MTK-ISOM2017.crt` -tiedosto. Hyödyttömiä symboleita voi tässä vaiheessa poistaa tai piilottaa.

> [!TIP]
> Käytännössä voi myös käyttää OMAP:n "Etsi ..." -toimintoa ja hakea symbolityyppi kerrallaan kaikki tässä vaiheessa purppuralla
> kuvatut lopulliseen karttaan halutut objektit ja muuttaa ne OOM:n "Vaihda symbolia" -toiminnolla halutuksi suunnistuskarta symboliksi.
> Vaikka erilaisia symboleja on varsin paljon, on työ silti varsin kohtuullinen (ehkä kehitän tähän jossain kohtaa jotakin...).

### Laserpistepilven valmistelu ja tuonti

Jos pistepilvitiedostoja on useita, yhdistetään ne:

```
> pdal merge tmp\M4211E4.laz tmp\M4211F3.laz tmp\merged.laz
```

Kartan korkeuskuvauksen kannalta vain maanpintaa kuvaavat "ground", eli "class 2" -pisteet
tarvitaan. Muut, esimerkiksi kasvillisuutta tai vesistöjä kuvaavat pisteet suodatetaan pois:

```
> pdal translate -i tmp\merged.laz -o tmp\merged_ground.laz ^
			-f range --filters.range.limits="Classification[2:2]"
```

Pistepilviaineiston rajaaminen kattamaan vain tarvittava alue edellyttää rajausta 
*WKT* (Well Known Text) -muodossa:

```
> ogrinfo field\rajaus.gpkg rajaus -q -nomd | findstr POLYGON > tmp\rajaus.wkt
> set /p rajaus=<tmp\rajaus.wkt
```
(Rajauksen pitää olla alle 1024 merkkiä! Rajaukseen käytetyn tason nimi on tässä `rajaus`. Nimi on johdettu *Shapefile* tiedoston nimestä.)
 
Tämän jälkeen tarvittava materiaali voidaan rajata:

```
> pdal translate -i tmp\merged_ground.laz -o tmp\ground.laz ^
			-f crop --filters.crop.polygon="%rajaus%"
```
(pdal ei salli skandimerkistön käyttöä tiedoston nimissä!)

Seuraavaksi rajausta, maanpitaa kuvaavasta pistepilvestä tehdään *DEM* (Digital Elevation Model):

```
> pdal translate -i tmp\ground.laz -o tmp\dem.tif ^
			-w gdal --writers.gdal.resolution=0.2 --writers.gdal.radius=3 ^
			--writers.gdal.window_size=1 --writers.gdal.output_type="idw"
```

Lopuksi DEM muutetaan käyräviivaksi (puolen metrin käyrävälein):

```
> gdal_contour -i 0.5 -a "elev" tmp\dem.tif tmp\contours05.gpkg
```

> [!TIP]
> MML:n uudella 5p/m<sup>2</sup> -materiaalilla voi olla mielekästä tehdä kaksi DEM-mallia: toinen kartalle
> tulevien käyrien kuvaamiseen (kts. ohjeet jatkossa) ja toinen pohja-aineistoksi maastotyössä, esim. kivien,
> jyrkänteiden ja pienten maaston muotojen kuvaamiseen.
>
> Käyrien kuvaamiseen karkeampi:
> ```
> > pdal translate -i tmp\ground.laz -o tmp\dem.tif ^
>			  -w gdal --writers.gdal.resolution=1.0 --writers.gdal.radius=3.0 ^
> 			  --writers.gdal.window_size=1 --writers.gdal.output_type="idw"
> ```
>
> Pohja-aineistoksi tarkempi:
> ```
> > pdal translate -i tmp\ground.laz -o tmp\dem_dense.tif ^
> 			  -w gdal --writers.gdal.resolution=0.2 --writers.gdal.radius=1.0 ^
>			  --writers.gdal.window_size=0 --writers.gdal.output_type="idw"
> > gdal_contour -i 0.5 -a "elev" tmp\dem_dense.tif tmp\contours05_dense.gpkg
> ```
> 
> Varsinkin MML:n tarkemmalla laseraineistolla voi kannattaa tehdä myös käyristä tarkempi
> kuvatiedosto, jota on helpompi käyttää tausta-aineistona:
> ```
> > gdal_rasterize -of GTiff -ot Byte -tr 0.5 0.5 ^
> 			  -init 0 -init 0 -init 0 -init 0 ^
>			  -burn 0 -burn 0 -burn 0 -burn 255 ^
> 			  -co PHOTOMETRIC=RGB -co ALPHA=YES -co COMPRESS=DEFLATE ^
> 			  tmp\contours05_dense.gpkg field\Contours05_dense.tif
> ```
>
> DEM-mallista voi tuottaa myös rinnevarjostuskuvan (multidirectional - varjostus useasta suunnasta):
> ```
> > gdaldem hillshade tmp\dem_dense.tif field\Hillshade.tif -multidirectional -co compress=JPEG
> ```
> 
> ja niin ikään hyödyllisen TRI (Terrain Roughiness Index) -kuvan:
> ```
> > gdaldem TRI tmp\dem_dense.tif tmp\tri-data.tif -co compress=DEFLATE -co predictor=2
> > gdal_translate -scale 0 0.4 -ot Byte tmp\tri-data.tif field\Tri.tif -co compress=JPEG
> ```

Syntynyt `tmp\contours05.gpkg` sisältää korkeuskäyrät puolen metrin käyrävälillä.

Lopputulos `tmp\contours05.gpkg` voidaan lisätä OOM -karttaan "Tuo" -toiminnolla. Tuonnin jälkeen OOM:n "Tag Editor" -ikkunassa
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
tuotetun maanpinnan mallin `tmp\dem.tif`. Älä käytä tässä syötteenä pelkkiä luokan 2 pisteitä
sisältävää `ground.laz`-tiedostoa. Pistepilven ja DEM:n vaakakoordinaatiston tulee olla
EPSG:3067; myös sen sisältävä yhdistelmäkoordinaatisto hyväksytään.
Mallin on katettava kartoitettava alue; sen NoData-alueilla tulosta ei lasketa.

Aja seuraavat komennot aktivoidussa Miniforge Promptissa.

Muunna jo valmisteltu `field\rajaus.gpkg` WGS84-koordinaatiston GeoJSON-tiedostoksi.
Käsittele alkuperäiset pistepilvitiedostot:

```
> ogr2ogr -f GeoJSON -t_srs EPSG:4326 tmp\boundary.geojson field\rajaus.gpkg rajaus
> python utils\vegetation.py --boundary tmp\boundary.geojson --dem tmp\dem.tif ^
    --output field --temp tmp tmp\M4211E4.laz tmp\M4211F3.laz
```

Korvaa tiedostonimet omilla aineistoillasi; tiedostoja voi olla yksi tai useita. Jos olet jo
yhdistänyt **kaikki** pisteluokat tiedostoon `tmp\merged.laz`, voit käyttää sitä niiden sijasta.
Älä anna samaa aineistoa kahteen kertaan. Jos LAS-tiedostosta puuttuu koordinaatistotieto,
komento pysähtyy. Varmista tällöin ensin aineiston koordinaatisto; vain jos se todella on
EPSG:3067, lisää komentoon `--assume-epsg3067`. Ohjelma ei ylikirjoita olemassa olevia
tulostiedostoja: käytä uusia tulos- ja välituloshakemistoja seuraaville kokeiluille.
Molempien hakemistojen on oltava olemassa ja eri hakemistoja. `--temp` on pakollinen.

Lopputuloksina syntyvät georeferoidut GeoTIFF-tiedostot:

* `vegetation_green.tif`: kolme alustavaa vihreän voimakkuutta läpinäkyvällä taustalla.
* `vegetation_open.tif`: keltaiset avoimen alueen ehdokkaat läpinäkyvällä taustalla. Keltainen
  ei erottele avointa ja puoliavointa eikä tunnista suoraan ISOM:n symbolia.
Välitulokset hakemistossa `tmp`:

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
> mkdir field\vegetation2
> mkdir tmp\vegetation2
> python utils\vegetation.py --boundary tmp\boundary.geojson --dem tmp\dem.tif ^
    --output field\vegetation2 --temp tmp\vegetation2 --green-thresholds 0.15 0.35 0.55 ^
    --open-green-max 0.1 --open-canopy-max 0.15 tmp\merged.laz
```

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
