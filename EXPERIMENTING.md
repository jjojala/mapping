# Kokeelliset pohja-aineistot

Tähän on koottu LiDAR-aineistosta tehtyjen kokeilujen käsittely, merkitys ja
jatkoideat. Kuvat ovat **maastossa tarkistettavia ehdotuksia**, eivät valmiita
suunnistuskartan symboleita. Raja-arvoja ei ole kalibroitu.

Kokeilukuvat tuotetaan [työnkulkuohjaimella](README.md#automaattinen-työnkulku)
esimerkiksi näin:

```bat
python utils\workflow.py tpi ground_density vegetation_height ground_intensity flow_accumulation
```

Työnkulku tuottaa tarvittavat riippuvuudet automaattisesti ja suojaa valmiit
tiedostot kuten muutkin targetit. Kunkin kuvan numeerinen välitulos tallennetaan
`data\tmp`-kansioon. TPI:n lisäksi muut tuotteet käyttävät `vegetation`-targetin
ruudukkoa ja laskentatulosta; sen asetukset ja tarvittavat lähdeaineistot
vaikuttavat siten myös näihin tuotteisiin. Esimerkiksi `vegetation --cell-size 4`
muuttaa ruutukokoa, jolloin maanpistetiheys lasketaan vastaavalla ruutupinta-alalla
ja virtauskertymän ruutujen pinta-alat muuttuvat. Virtauskertymän värirajat
pysyvät ruutumäärinä (100, 300 ja 1000).

Pistepilveltä vaaditaan EPSG:3067-koordinaatisto. Jos se puuttuu ja aineiston
koordinaatisto tunnetaan, poikkeuksen voi sallia erikseen esimerkiksi asetuksella
`vegetation_height --assume-epsg3067`. Sama asetus voi olla tarpeen myös
`vegetation`-riippuvuudelle ja `ground_intensity`-targetille.

## Lähtöaineisto ja yhteiset valinnat

Testialueen kokeilussa käytettiin jo olemassa olevia välituloksia:

| Aineisto | Käyttö |
|---|---|
| `tests/data/tmp/dem_dense.tif` | Maanpintapisteistä laskettu 0,2 m DEM: TPI:n, virtauskertymän ja kasvillisuuden korkeuden lähtötaso. |
| `tests/data/tmp/merged.laz` | Alkuperäiset pisteluokat sisältävä yhdistetty pistepilvi: kasvillisuuden korkeus ja maanpisteiden intensiteetti. |
| `tests/data/tmp/vegetation_counts.tif` | Kasvillisuuslaskennan 3 × 3 m ruudukko ja sen maanpiste- sekä rakennus/vesilaskurit. |
| `tests/data/tmp/boundary.geojson` | WGS84-rajauksen muunto EPSG:3067:ään ja kuvien maskaus. |

DEM:n lähtöaineisto on maanpintaluokan 2 pisteitä. Ohjeen tiheän DEM:n
esimerkkiparametrit ovat 0,2 m:n ruutukoko, 1 m:n hakusäde, `window_size=0`
ja IDW. Kokeilussa käytetyn DEM-tiedoston ruutukoko varmistettiin 0,2 metriksi;
sen muita alkuperäisiä generointiparametreja ei ole tässä erikseen varmistettu.
Pienet kohteet voivat kadota jo pisteiden vähyyden, luokittelun tai DEM:n
interpoloinnin vuoksi. DEM-ruudun koko ei sellaisenaan tarkoita vastaavaa
yksityiskohtien erotuskykyä.

Kokeilun valmiit kuvat ovat paikallisesti `tests/data/output/lidar_kokeilu_korjattu`
ja numeeriset välitulokset `tests/data/tmp/lidar_kokeilu_v2`. `tests/data` on
Gitin ulkopuolella, joten kyseiset aineistot eivät sisälly repositorioon.
Alla mainitut kokeilutiedostojen nimet kuvaavat näitä aiemmin tuotettuja
tiedostoja; niitä ei nimetä automaattisesti uudelleen.
Lähtö- ja tulosaineistojen käyttö- ja julkaisuoikeudet on varmistettava erikseen.

Kuvat on tarkoitettu OOM:ään georeferoituina, läpinäkyvinä EPSG:3067-GeoTIFF-
taustakuvina. Jokaisen alla olevan kuvan tuotannossa on tallennettava neljäs
kaista **alfa-kanavaksi**, ei tavalliseksi lisäkaistaksi: pelkät neljännen
kaistan läpinäkyvyysarvot eivät riitä. Käytä RGB-GeoTIFFissä esimerkiksi
GDAL-asetuksia `PHOTOMETRIC=RGB` ja `ALPHA=NON-PREMULTIPLIED` ja tarkista
valmiista kuvasta komennolla `gdalinfo`, että neljännen kaistan
`ColorInterp=Alpha`. Pikselien RGB-arvoja ei tule esikertoa alfalla.

Kokeilun ensimmäisissä tiedostoissa neljättä kanavaa ei ollut merkitty
alfa-kanavaksi. Korjatussa versiossa kanavamääritys muutettiin, pikselit ja
georeferointi säilytettiin. Kuvien
näkyvyys on tämän jälkeen todettu OOM-näkymässä ainakin TPI:n,
virtauskertymän ja maanpisteiden vähäisyyden osalta.

## Toteutetut kokeilut

### TPI: suhteellinen maaston korkeus

**Target:** `tpi`. **Tuotos:** `data\output\tpi.tif`.

0,2 m DEM keskiarvoistettiin ensin 1 m:n ruutuihin. `gdaldem TPI` vertaa
ruudun korkeutta sen välittömiin naapuriruutuihin. Numeerinen TPI laskettiin
seuraavasti aktivoidussa Miniforge Promptissa repositorion juuresta;
esimerkkien `experiment`-hakemisto on luotava ensin:

```bat
mkdir tests\data\tmp\experiment
gdalwarp -r average -tr 1 1 -t_srs EPSG:3067 -co COMPRESS=DEFLATE ^
  tests\data\tmp\dem_dense.tif tests\data\tmp\experiment\dem_1m.tif
gdaldem TPI tests\data\tmp\experiment\dem_1m.tif ^
  tests\data\tmp\experiment\tpi_1m.tif -co COMPRESS=DEFLATE
```

Kokeilussa numeerinen kuva maskattiin rajaukseen ja muunnettiin RGBA-kuvaksi.
Positiivinen TPI väritettiin punaiseksi `(230, 45, 20)` ja negatiivinen
siniseksi `(20, 80, 240)`. Läpinäkyvyys määräytyi arvosta
`220 × min(1, max(0, (abs(TPI) - 0,05) / 0,45))`; NoData ja rajauksen
ulkopuoli olivat läpinäkyviä. Tallenna nämä läpinäkyvyysarvot RGBA-GeoTIFFin
alfa-kanavaan edellä kuvatulla tavalla.

Punainen viittaa lähiympäristöään korkeampaan, sininen matalampaan kohtaan.
Rinnevarjostuksen päällä värit näyttivät korostavan erityisesti rinteiden
taitteita ja jyrkkiä kohtia. Ne saattavat osua kivisiin rinteisiin, mutta
voivat johtua myös kalliosta, jyrkänteen muodosta tai mallin epätarkkuuksista.
Yhden metrin keskiarvoistus voi hävittää pienet kivet. Kuva ei ole kivien
automaattinen tunnistin.

### Maanpisteiden vähäisyys

**Target:** `ground_density`. **Tuotos:** `data\output\ground_density.tif`.

Käytettiin kasvillisuuslaskennan 3 × 3 m ruudukon maanpistelaskuria,
`vegetation_counts.tif`-tiedoston viidettä kaistaa. Kunkin ruudun pistemäärä
jaettiin yhdeksällä; numeerinen tulos tallennettiin välitulokseen
`data\tmp\ground_density_numeric.tif`. Ruudut maskataan rajauksen ulkopuolelta.

Kuva on punavioletti `(220, 30, 180)` seuraavilla peittävyyksillä:

| Maanpisteitä/m² | Alfa, asteikolla 0–255 |
|---:|---:|
| alle 0,5 | 210 |
| 0,5–alle 1 | 150 |
| 1–alle 2 | 70 |
| vähintään 2 | 0 |

Tallenna taulukon arvot kuvan alfa-kanavaan ja rajauksen ulkopuoli
läpinäkyväksi.

Vähäinen maanpistemäärä voi kertoa epävarmasta maanpinnan mallista tai
kasvillisuuden aiheuttamasta katveesta. Se voi johtua myös esimerkiksi
rakennuksesta, vedestä, aineistokatveesta tai pisteiden luokittelusta.
Kokeilukuvassa rakennukset erottuivat hyvin, vaikka ne ovat tarkemmin
käytettävissä muista aineistoista. Kuva ei mittaa suoraan DEM:n virhettä
eikä osoita varmasti tiheää tai hidaskulkuista maastoa.

### Kasvillisuuden korkeus

**Target:** `vegetation_height`. **Tuotos:** `data\output\vegetation_height.tif`.

Alkuperäisen yhdistetyn pistepilven pisteen korkeudesta vähennettiin sitä
vastaavan 0,2 m DEM-pikselin korkeus. Ruudukossa käytettiin samoja 3 × 3 m
ruutuja kuin kasvillisuuslaskennassa. Ruudun arvoksi valittiin suurin
kelvollinen 0–50 m:n suhteellinen korkeus luokkien 1, 3, 4 ja 5 pisteistä.
Withheld-pisteet jätettiin pois; rajauksen ulkopuoli, DEM:n NoData ja
ruudut, joissa rakennus- tai vesipistelaskuri oli positiivinen, maskattiin.
Numeerinen välitulos on `data\tmp\vegetation_height_numeric.tif`.

| Suurin korkeus | Väri | Alfa |
|---:|---|---:|
| 0–alle 2 m | keltainen `(255, 215, 0)` | 160 |
| 2–alle 5 m | vaaleanvihreä `(165, 210, 45)` | 170 |
| 5–alle 15 m | vihreä `(35, 155, 75)` | 180 |
| vähintään 15 m | tummanvihreä `(0, 75, 50)` | 190 |

Tallenna taulukon alfa-arvot alfa-kanavaan ja maskatut ruudut läpinäkyviksi.

Tämä on ruudun **maksimipalautteen korkeus**, ei latvuston keskikorkeus.
Luokittelemattomat pisteet, rakennukset tai virhepisteet voivat vaikuttaa
tulokseen. Läpinäkyvä ruutu ei todista kasvillisuuden puuttumista.
Korkeuskuvaa voi verrata vääräväri- ja ortokuviin sekä jo olemassa oleviin
`vegetation_green.tif`- ja `vegetation_open.tif`-kuviin.

### Maanpisteiden intensiteetti

**Target:** `ground_intensity`. **Tuotos:** `data\output\ground_intensity.tif`.

Yhdistetystä pistepilvestä laskettiin luokan 2 ei-withheld-pisteiden
intensiteetin keskiarvo kussakin 3 × 3 m ruudussa. Käytettiin vain rajauksen
sisäpuolisia ruutuja, joissa oli vähintään kolme tällaista pistettä ja jotka
sijaitsivat DEM:n rasterialueella. Numeerinen välitulos on
`data\tmp\ground_intensity_numeric.tif`.

Näyttökuvan harmaasävy skaalattiin kelvollisten ruutukeskiarvojen 2. ja 98.
persentiilin välille, ääriarvot leikattiin ja alfa-kanavan arvoksi asetettiin
220. Muut ruudut tallennettiin läpinäkyvinä.
Harmaasävy voi auttaa pintojen tarkastelussa, mutta intensiteetti ei ole tässä
radiometrisesti kalibroitu: keilausolosuhteet, kohteen ominaisuudet ja
aineistojen saumat vaikuttavat siihen. Eri lentojen tai alueiden arvoja ei
pidä tulkita suoraan vertailukelpoisiksi.

### Virtauskertymä

**Target:** `flow_accumulation`. **Tuotos:** `data\output\flow_accumulation.tif`.

0,2 m DEM keskiarvoistettiin kasvillisuuslaskennan 3 × 3 m ruudukkoon
ja maskattiin rajauksella. Kokeellisessa Python-laskennassa:

1. Rajauksen ja NoData-alueiden reunat asetettiin ulosvirtausreunoiksi.
2. Painanteita täytettiin *priority-flood*-menetelmällä reunalta sisäänpäin.
3. Vesi ohjattiin kahdeksasta naapurista jyrkimmän laskevan suunnan mukaan.
   Tasakorkeilla alueilla käytettiin täyttövaiheen edeltäjäruutua, jotta
   virtausverkkoon ei synny syklejä.
4. Jokainen kelvollinen ruutu kerrytti itse yhden ruudun sekä sille
   ylävirrasta ohjatut ruudut. Tulos tallennettiin välitulokseen
   `data\tmp\flow_accumulation_numeric.tif`.

Kuva väritettiin siniseksi `(0, 90, 245)`:

| Kertyneet ruudut, oma ruutu mukaan lukien | Vastaava pinta-ala | Alfa |
|---:|---:|---:|
| alle 100 | alle 900 m² | 0 |
| 100–299 | 900–2691 m² | 145 |
| 300–999 | 2700–8991 m² | 190 |
| vähintään 1000 | vähintään 9000 m² | 230 |

Tallenna taulukon arvot kuvan alfa-kanavaan ja maskatut ruudut läpinäkyviksi.

Kokeilussa siniset haarautuvat juovat näyttivät tuovan esiin mahdollisia
veden kulkureittejä, joita ei samassa määrin erottunut rinnevarjostuksesta.
Ne ovat hyödyllisiä esimerkiksi ojien ja suojuottien tarkistuskohteina.
Kuva ei kuitenkaan osoita, että reitillä on vettä, oja tai suo. Laskenta
tehtiin vain rajauksen sisällä: ulkopuolinen valuma puuttuu, ja rajauksen
sekä NoData-aukkojen reunat voivat ohjata tulosta. Painanteiden täyttö voi
myös muodostaa laskennallisia yhteyksiä.

## Jatkokehityksen ideoita — ei vielä toteutettu

* **Tarkempi TPI:** vertaa 0,2 m DEM:stä laskettua TPI:tä nykyiseen 1 m
  versioon. Pelkkä `gdaldem TPI` käyttää välittömiä naapureita, jolloin
  myös tarkastelun mittakaava pienenee; kokeile lisäksi esimerkiksi 1–3 m:n
  naapurustoa erillisellä laskennalla. Tarkempi tulos voi korostaa myös
  interpolointikohinaa.
* **Kivi- ja jyrkänne-ehdokkaat:** yhdistä pienipiirteiset kohoumat,
  rinteen jyrkkyys ja maanpisteiden määrä. Näytä harvan aineiston alueet
  epävarmoina. Vertaa tunnettuihin kiviin ja kallioihin sekä alkuperäiseen
  pistepilveen; osa kohteista ei välttämättä näy DEM:ssä lainkaan.
* **Kostean maaston ehdokkaat:** vertaa virtauskertymää painanteisiin,
  maastotietokannan ojiin ja soihin sekä vääräväri- ja ortokuviin.
  Laajemman valuma-alueen DEM voisi vähentää rajauksen reunan vaikutusta.
  Väärävärikuva ei yksin osoita maan kosteutta, eikä laskennallinen
  virtaus todista ojaa tai suota.
* **Kasvillisuus- ja hakkuurajat:** vertaa väärävärikuvan sävy- ja
  tekstuurirajoja ortokuvaan sekä LiDARin kasvillisuuden korkeuteen ja
  matalan kasvillisuuden osuuteen. Varjot ja yksittäiset latvukset voivat
  tuottaa virheellisiä rajoja; mikään yksittäinen kuva ei suoraan mittaa
  kulkukelpoisuutta.
* **Ristiriitakartta:** korosta paikat, joissa esimerkiksi maastotietokannan,
  laserpohjan ja ilmakuvan tulkinnat poikkeavat toisistaan. Eri aineistojen
  kuvausajankohdat voivat selittää eron; merkintä olisi tarkistuskohde,
  ei automaattinen karttaluokitus.
* **NDVI:** selvitä ensin väärävärikuvan kaistojen todellinen spektrinen
  sisältö ja arvojen soveltuvuus indeksilaskentaan. Kokeilussa NDVI:tä ei
  laskettu pelkän kuvan ulkonäön perusteella.
* **Muutoskuva:** vertaile eri ajankohtien yhteensopivia ja tarkasti
  kohdistettuja pistepilviä tai ilmakuvia. Kokeiluun ei ollut käytettävissä
  toista kuvausajankohtaa.

Ennen mahdollisia työnkulun uusia targetteja kuvat ja raja-arvot kannattaa
vertailla tunnettuihin kohteisiin ja tarkistaa maastossa myös virheelliset
sekä puuttuvat osumat.
