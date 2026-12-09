# Pohja-aineiston valmisteluohjeen testiaineistot

Tähän kansioon sijoitetaan saman kartoitusalueen lähtöaineistot
[valmisteluohjeen](../../../README.md) komentojen testausta varten. Aineistojen lataaminen,
OpenOrienteering Mapperin käyttö ja valinnainen `OSM-ISOM2017.crt`-translaatiotaulukko
eivät kuulu tähän testaukseen.

Ehdotettu kansiorakenne ja sisältö:

| Kansio | Odotettu aineisto |
|---|---|
| `rajaus/` | WGS84-koordinaatiston polygonirajaus Shapefile-muodossa: vähintään `.shp`, `.shx`, `.dbf` ja `.prj` tai ne sisältävä alkuperäinen ZIP. |
| `lidar/` | Alkuperäiset luokitellut LAS/LAZ-pistepilvet, jotka sisältävät kaikki pisteluokat ja kattavat rajauksen. Käyrien tuottamiseen tarvitaan maanpintapisteitä. |
| `orto/` | Rajauksen kattavat MML:n ortokuvat JP2-muodossa. |
| `vaaravari/` | Rajauksen kattavat MML:n väärävärikuvat JP2-muodossa. |
| `maastotietokanta/` | Alueen MML:n maastotietokanta GeoPackage-muodossa. |
| `kiinteistot/` | Alueen MML:n kiinteistörajat vektorimuotoisena GeoPackagena yhdellä tai usealla tasolla. |
| `mapant/` | Alueen georeferoitu MapAntin PNG-vienti sijaintitietoineen, mieluiten koko ZIP. |
| `osm/` | Alueen OpenStreetMap-vienti `.osm`-muodossa. |

Usean aineistotiedoston yhdistämisen testaamiseksi tarvitaan vähintään kaksi vierekkäistä
pistepilveä sekä kaksi vierekkäistä ortokuvaa ja väärävärikuvaa. Rajauksen on hyvä ulottua
niiden saumojen yli. Tiedostonimet voivat poiketa valmisteluohjeen esimerkeistä.
Automaattinen työnkulku hyväksyy myös alkuperäiset ZIP-paketit ja luokittelee
aineistot vuorovaikutteisesti. Taulukon kansiot ovat tarpeen [käsittelyohjeen](../../../MANUAL.md)
käsin ajettavissa komentoesimerkeissä, eivät automaattisessa työnkulussa.

DEM, korkeuskäyrät ja muut testauksen tuotokset luodaan lähtöaineistoista, eikä niitä tarvitse
tuoda. Väliaikaistiedostot, joita ei tuoda sellaisinaan OOM:ään, sijoitetaan kansioon
`tests/data/tmp`; OOM:ään tuotavat tulokset sijoitetaan kansioon `tests/data/output`. Poikkeuksena
rajaus tallennetaan myös `tests/data/output`-kansioon tulevia rajauksia varten. Molemmat kansiot
jätetään Gitin ulkopuolelle ja luodaan tarvittaessa itse tai testissä.

Tämän README:n lisäksi kansion aineistot sivuutetaan Gitissä. Gitin jo
seuraamia tiedostoja ohitussääntö ei kuitenkaan poista seurannasta. Aineistojen käyttöön ja
mahdolliseen julkaisuun on varmistettava tarvittavat oikeudet.
