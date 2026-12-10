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
		|	+ tmp\		-- väliaikaistiedostot
		|	+ output\	-- OOM:ään tuotavat tulokset ja rajaus
		+ utils\	-- skriptit ja translaatiotaulukko puretusta paketista
```

Siirry aktivoidussa Miniforge Promptissa projektikansioon ja luo aineistokansiot:

```bat
cd /d "%USERPROFILE%\Documents\Kaitajarvi"
mkdir data\source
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

Tallenna ladattu ZIP sellaisenaan `data\source`-kansioon. Automaattinen
työnkulku muuntaa rajauksen EPSG:3067-koordinaatistoon; käsin ajettava
muunnos on [erillisessä ohjeessa](MANUAL.md#alueen-rajauksen-muuntaminen).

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

Tee lataustilaus ja odota sähköpostin latauslinkkiä. Lataa aineistot
`data\source`-kansioon; ZIP-paketteja ei tarvitse purkaa eikä aineistoja
erotella alikansioihin.

### MapAnt

Hae MapAnt -kartta palvelusta https://www.mapant.fi/. Tuonti käynnistetään *Export* -toiminnolla, jonka jälkeen 
hiirellä rajataan kartalta noudettava suorakaiteenmuotoinen alue. Käytä tuonnissa tarkinta mahdollista lähennystasoa
(vaihtelee tuotavan alueen koon mukaan) ja muotona georeferoitua PNG:tä (Format="Georeferenced PNG"):

![MapAnt](images/mapant.png)

Tallenna ZIP `data\source`-kansioon.

### OpenStreetMap (OSM)

OSM -palvelu löytyy osoitteesta https://openstreetmap.org/. Aineiston voi rajata ja tuoda karttanäkymästä *Export* -toiminnolla.
Kopioi ladattu `map.osm` kansioon `data\source`.

![OSM](images/OSM.png)

## Aineiston valmistelu

### Automaattinen työnkulku

`utils\workflow.py` tuottaa
valitut tulokset ja niiden tarvitsemat välitulokset. Se etsii lähtöaineistot
`data\source`-kansiosta ja sen alikansioista sekä ZIP-paketeista. Kansionimet
eivät määrää aineiston lajia. Aja komennot
projektikansiossa aktivoidussa Miniforge Promptissa, esimerkiksi:

```bat
python utils\workflow.py contours vegetation
python utils\workflow.py mapant orthophoto false_color osm terrain_database property_boundaries
```

Kaikki tuotokset, myös kokeelliset kuvat, voi tehdä testiaineistoista repositorion
juuressa yhdellä komennolla:

```bat
python utils\workflow.py --data tests\data ^
  contours contours_dense hillshade tri vegetation ^
  tpi ground_density vegetation_height ground_intensity flow_accumulation ^
  mapant orthophoto false_color osm terrain_database property_boundaries
```

Komento edellyttää, että kaikki tarvittavat lähdeaineistot ovat käytettävissä.
Riippuvuudet suoritetaan automaattisesti ja tallennettuja target-asetuksia käytetään.

Käytettävissä olevat targetit ovat:

| Target | Tulos |
|---|---|
| `classify` | Tunnistaa ja luokittelee lähdeaineistot |
| `boundary` | Rajaus (`output\boundary.gpkg`) |
| `merged`, `ground`, `dem`, `dem_contours`, `dem_dense` | Pistepilven ja DEM:n välitulokset (`tmp`) |
| `contours` | Luokitellut käyrät GeoPackagena ja Bézier-käyrinä OOM-karttana |
| `contours_dense`, `hillshade`, `tri` | Tarkkojen käyrien kuva, rinnevarjostus ja TRI |
| `vegetation` | Vihreän kasvillisuuden ja avoimien alueiden kuvat sekä välitulokset |
| `tpi`, `ground_density`, `vegetation_height`, `ground_intensity`, `flow_accumulation` | Kokeelliset maasto- ja LiDAR-kuvat; menetelmät ja rajoitukset [kokeiluohjeessa](EXPERIMENTING.md) |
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
`_kiinteistoraja`-päätteiset tasot [käsittelyohjeen kenttävaatimuksin](MANUAL.md#kiinteistörajojen-valmistelu-ja-tuonti).
Uudemmasta aineistosta valitaan `KiinteistorajanSijaintitiedot`-taso ja
säilytetään sen alkuperäiset kentät. Jos molemmat rakenteet löytyvät samasta
aineistosta, käsittely pysähtyy epäselvän valinnan vuoksi. Rajauksen
on sisällettävä yksi polygoni tai multipolygoni. Työkalu
pysähtyy, jos tarvittava aineisto tai valinta puuttuu.

Asetuksia voi muuttaa komentorivillä. Esimerkiksi:

```bat
python utils\workflow.py vegetation --green-thresholds 0.15 0.35 0.55 --open-canopy-max 0.15
python utils\workflow.py dem_contours --resolution 1 --radius 3 --window 1 contours --contour-interval 5 --index-elevation 100
```

Yhteiset asetukset, kuten `--data`, annetaan ennen ensimmäistä targettia ja ne
välitetään kaikille vaiheille. Targetin asetukset annetaan heti kyseisen targetin
jälkeen, ennen seuraavaa targettia. Sama target voidaan antaa vain kerran.
Jos haluat muuttaa riippuvuuden asetuksia, anna riippuvuuskin targettina kuten
yllä `dem_contours` ennen `contours`-targettia.

Muutettu asetus säilyy kyseiselle targetille seuraavissa ajoissa, myös silloin
kun se suoritetaan vain riippuvuutena. `dem`-, `dem_contours`- ja `dem_dense`-targettien
asetukset ovat `--resolution`, `--radius` ja `--window`. Targeteilla
`contours` ja `contours_dense` on kummallakin oma `--interval`.
Muut käyräasetukset ja OOM-kokeilun rajoitukset ovat
[käyräohjeessa](MANUAL.md#automaattiset-karttakäyrät).
Kasvillisuudelle ovat käytettävissä
`--cell-size`, `--lower`, `--upper`, `--min-returns`, `--green-thresholds`,
`--open-green-max`, `--open-canopy-max` sekä `--assume-epsg3067` (sen voi
perua asetuksella `--no-assume-epsg3067`). Yhteiset asetukset ja targetit sekä yksittäisen targetin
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
tiedostoilla. Python-kooditiedostojen muutokset eivät käynnistä tuotosten
uudelleengenerointia. Tämä koskee myös aiemmalla ohjainversiolla tallennettuja
tilatietoja; lähtöaineistojen, asetusten ja riippuvuustuotosten muutoksia
seurataan edelleen. Uudet tuotokset valmistellaan ensin väliaikaisesti, ja epäonnistunut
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

Vaiheet voi suorittaa myös erikseen [käsittelyohjeen](MANUAL.md) komennoilla.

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
