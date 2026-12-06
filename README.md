<p align="center"><img src="https://raw.githubusercontent.com/TSNr1/ha-reisekostenabrechnung/main/docs/icon.png" width="128" alt="Reisekosten"></p>

# Reisekosten für Home Assistant

> **Beta:** Die Integration läuft seit Oktober im Alltag, mit Android-Handy, Kalender-Vorschlägen und auch mehrtägigen Reisen als Selbstständiger. **Noch nicht erprobt** sind das **iPhone** (Benachrichtigungen und Eingabe sind bisher nur mit der Android-Companion-App getestet; Rückmeldungen sind willkommen), die Tätigkeiten **Angestellt** und **Beides** mit Arbeitsstätte sowie der Kilometerzähler-Vorschlag. Bitte Abrechnungen prüfen und Fehler gern melden. [English summary below](#english-summary)

Erstellt automatisch eine Reisekostenabrechnung (PDF) für jede Reise: Die Integration beobachtet eine `person`-Entität.
Verlässt sie die Heimzone, ist länger als die Mindestzeit (Standard: mehr als 8 Stunden) unterwegs und kommt zurück,
fragt sie auf dem Handy nach Reiseziel, Zweck, Kilometern (und ggf. Übernachtung/Mahlzeiten) und erzeugt die PDF.

<p align="center"><img src="https://raw.githubusercontent.com/TSNr1/ha-reisekostenabrechnung/main/docs/beispiel-abrechnung.png" width="420" alt="Beispiel einer erzeugten Abrechnung (Beispieldaten)"></p>

## Was die Integration kann – und was nicht
**Kann:** Reisen automatisch erkennen, per Handy nachfragen (Ziel, Zweck, Kilometer, Übernachtung, Mahlzeiten), Termine aus Kalendern vorschlagen, an unbeantwortete Fragen erinnern, Verpflegungspauschalen nach deutschem Reisekostenrecht berechnen (inkl. Dreimonatsfrist), PDF mit Buchungsliste erzeugen, optional nach OneDrive kopieren, Abrechnungen am Dashboard korrigieren.

**Grenzen (Stand jetzt):**
- **Nur nach dem deutschen Steuerrecht, bei Hauptwohnsitz in Deutschland.** Andere Steuersysteme (z. B. Österreich, Schweiz, Frankreich) sind nicht abgebildet; auch die Länderangabe bei Auslandsreisen rechnet immer aus Sicht eines Wohnsitzes in Deutschland.
- Inland (14 € / 28 € / 14 €, Stand 2026) und **Ausland** (Verpflegungspauschalen laut BMF-Tabelle 2026, optional zuschaltbar, ohne Übernachtungspauschalen). Die Sätze sind **pro Jahr** hinterlegt: Reisen werden mit den Sätzen ihres Jahres berechnet, ändert der Gesetzgeber sie, kommt mit einem Update ein Eintrag für das neue Jahr dazu.
- **Dreimonatsfrist** nur über die Orte der Kalendertermine und erst ab Einrichtung bzw. ab Version 0.17.0 (siehe [Dreimonatsfrist](#dreimonatsfrist)); keine steuerliche Prüfung der „ersten Tätigkeitsstätte“.
- **Hotelkosten** lassen sich als Betrag laut Rechnung erfassen (optional, siehe [Hotelkosten](#hotelkosten-optional)); der **Beleg selbst** (Foto/PDF) wird noch nicht in der Abrechnung abgelegt. Eine Übernachtungspauschale ohne Beleg gibt es nicht.
- Eine Person und eine Heimzone (optional eine Arbeitszone) je Einrichtung.
- Rückfragen funktionieren über die Home-Assistant-Companion-App. Getestet ist **Android**; ob die Texteingabe auf dem iPhone gleich funktioniert, ist nicht geprüft.
- Das Ergebnis ist eine Hilfe, **keine Steuerberatung** (siehe Haftungsausschluss).

## Installation

### Option A: über HACS (empfohlen)
Mit HACS bekommst du Updates direkt in Home Assistant angezeigt.
1. In Home Assistant **HACS** öffnen, oben rechts das Menü (⋮) → **Benutzerdefinierte Repositories**.
2. Als Repository `https://github.com/TSNr1/ha-reisekostenabrechnung` eintragen, als Kategorie **Integration** wählen und **Hinzufügen**.
3. In HACS nach **Reisekosten** suchen, öffnen und **Herunterladen** (die neueste Version wählen).
4. Home Assistant **neu starten**.
5. Einstellungen → Geräte & Dienste → Integration hinzufügen → **Reisekosten**.

Updates erscheinen später wie bei anderen HACS-Integrationen unter *Updates*; nach jedem Update Home Assistant neu starten.

### Option B: manuell
1. Den Ordner `custom_components/reisekosten` aus diesem Repository nach `<config>/custom_components/` kopieren (bei einer Version aus den Releases: die ZIP-Datei entpacken).
2. Home Assistant **neu starten**.
3. Einstellungen → Geräte & Dienste → Integration hinzufügen → **Reisekosten**.

Bei manueller Installation müssen Updates selbst eingespielt werden (Ordner ersetzen, neu starten).

### Hinweis zur PDF-Bibliothek
Beim ersten Start installiert Home Assistant die Bibliothek `reportlab`. Das braucht Internet und klappt auf den gängigen Systemen (Home Assistant OS, Container) problemlos. Falls die Integration nicht startet, steht der Grund unter Einstellungen → System → Protokolle.

### Nach der Installation
Pauschalen, Kürzungen, km-Sätze und Konten unter *Konfigurieren* anpassen (Standard: Deutschland, gesetzliche Sätze des Reisejahres aus der hinterlegten Tabelle). Nur wenn du unter *Rechtliche Vorgaben* den Schalter **„Eigene Werte“** aktivierst, erscheinen die Eingabefelder für Pauschalen, Kürzungen und km-Sätze; eigene Werte gelten dann für alle Jahre.

PDFs liegen standardmäßig unter `<config>/reisekosten/`. Dieser Ordner ist **nicht öffentlich**: Die PDFs werden nur über Home Assistant ausgeliefert, und zwar mit Anmeldung oder über einen befristeten, signierten Link (Handy-Benachrichtigung 7 Tage, Sensor-Attribut `link` 24 Stunden, wird stündlich erneuert).
In den Optionen kann ein anderer **Speicherort** gewählt werden (z. B. `/media/reisekosten` oder `/share/Reisekosten`). Der Speicherort ist in den Optionen ein Dropdown (Standard, `/media`, `/share`, deren Unterordner, erlaubte Ordner) – eigene Pfade lassen sich eintippen.
Optional wird die PDF zusätzlich in den App-Ordner der Home-Assistant-OneDrive-Integration (Unterordner `Reisekosten`) hochgeladen; das nutzt die vorhandene OneDrive-Anmeldung.
Wichtig: Wähle als Speicherort **keinen Ordner unterhalb von `www`** – Dateien dort sind in Home Assistant ohne Anmeldung abrufbar, und die PDFs enthalten Name, Adresse und Reisedaten. Falls das Signieren des Links einmal nicht klappt, zeigt die Benachrichtigung stattdessen den Speicherpfad.

## Kalender
In den Grunddaten können ein oder mehrere Kalender gewählt werden. Nach einer Reise sucht die Integration die passenden Termine und schlägt Ziel (Ort, bei Adressen mit PLZ nur die Stadt) und Zweck (Titel) vor; mehrere Termine werden nach Beginn zusammengefasst. Auf dem Handy genügt ein Tipp auf „Übernehmen“.

## Selbstständig, angestellt oder beides
Unter *Grunddaten → Tätigkeit* wählst du **Selbstständig**, **Angestellt** oder **Beides**. Bei „Beides“ fragt die Integration bei jeder Reise zuerst auf dem Handy, ob sie selbstständig oder angestellt war.

**Kontenrahmen** (Buchungsliste auf Seite 2): SKR03, SKR04 oder eigene Konten. Die Konten richten sich nach der Tätigkeit:

| | Selbstständig | Angestellt |
|---|---|---|
| SKR03 Verpflegungsmehraufwand / Fahrtkosten | 4674 / 4673 | 4664 / 4663 |
| SKR04 Verpflegungsmehraufwand / Fahrtkosten | 6674 / 6673 | 6664 / 6663 |

Bei „Eigene Konten“ gelten die Konten aus *Rechtliche Vorgaben und Konten* für alle Reisen. Angestellte brauchen die Buchungsliste meist nicht; „Firma“ ist dann der Arbeitgeber.

**Arbeitsstätte (Zone):** Ist eine Arbeitszone gewählt, werden Wege zwischen Wohnung und Arbeitsstätte nicht als Dienstreise gewertet, auch nicht in der Tagessumme mehrerer Abwesenheiten. Eine Dienstreise beginnt, wenn du die Wohnung oder die Arbeitsstätte verlässt, und endet bei der Rückkehr in eine der beiden Zonen. Reisen, die länger als die Mindestzeit dauern, zählen immer.

**Kilometer-Vorschlag:** Mit einem Kilometerzähler-Sensor (Gesamtkilometerstand, in km oder Meilen) merkt sich die Integration den Stand bei der Abfahrt und bei der Ankunft und schlägt die Differenz bei der Kilometer-Frage vor. **Mehrere Fahrzeuge:** In den Optionen lassen sich mehrere Sensoren wählen. Bei der Abfahrt werden alle Zählerstände gemerkt. Hat sich nur ein Zähler verändert, kommt dessen Differenz als Vorschlag. Haben sich mehrere verändert, zeigt die Frage die Kilometer je Fahrzeug und die Summe: Bei **zwei** Fahrzeugen gibt es die Knöpfe *Alle* (addiert), *Nur Fahrzeug 1* und *Nur Fahrzeug 2*. Bei **drei oder mehr** steht die Summe als Vorschlag, die Werte je Fahrzeug stehen im Text, und eine Auswahl tippst du selbst als Zahl ein (Android zeigt höchstens drei Knöpfe). Als Name dient der Name des Sensors, vergib also sprechende Namen wie „Auto Martin“ (nur wenn die Kilometer-Abrechnung aktiv ist). Bei mehreren Abwesenheiten am selben Tag, die zu einer Reise zusammengefasst werden, werden die Strecken **addiert**. Der Zählerstand wird erst gelesen, wenn die erste Frage kommt (siehe *Wartezeit*), weil manche Autos den Stand verzögert melden. **Wichtig:** Der Vorschlag enthält **alle** Fahrten zwischen Abfahrt und Rückkehr, also auch private Wege und Fahrten anderer Personen mit demselben Auto. Ob und wie viel davon als Reisekosten gilt, entscheidest du; der Vorschlag lässt sich am Handy ändern.

## Wartezeit bis zur ersten Frage
Die erste Frage einer neuen Reise kommt nicht sofort nach der Heimkehr, sondern nach einer **Wartezeit von 15 Minuten**. So hast du nach der Ankunft Ruhe, und das Auto kann seinen Kilometerstand melden. Die Zeit lässt sich unter *Optionen → Grunddaten* ändern (**0 = sofort**). Wirst du in der Wartezeit wieder unterwegs, bleibt der bisher gelesene Zählerstand unverändert. Nach einem Neustart von Home Assistant werden offene Reisen sofort gefragt.

## Erinnerung an offene Fragen
Wird eine Rückfrage nicht beantwortet, erinnert die Integration daran: standardmäßig **3-mal im Abstand von 3 Stunden**, danach **alle 24 Stunden**, bis die Reise beantwortet oder verworfen ist. Die Erinnerung ersetzt die bestehende Benachrichtigung (gleicher Tag) und nennt, seit wann die Reise offen ist. Sobald du eine Frage beantwortest und die nächste kommt, beginnt der Zeitraum neu. Abstand, Anzahl und der spätere Abstand lassen sich unter *Optionen → Grunddaten* ändern; **0 Stunden schaltet die Erinnerung aus**, und 0 beim späteren Abstand beendet sie nach den kurzen Erinnerungen. Nach einem Neustart von Home Assistant zählt der Ablauf wieder von vorn.

## Hotelkosten (optional)
Wer Übernachtungen beim Arbeitgeber abrechnet, kann die Hotelkosten mit erfassen. Das wird **bei der Einrichtung** (oder später unter *Optionen → Grunddaten*) mit dem Schalter *Hotelkosten bei Übernachtungen erfragen* ein- oder ausgeschaltet; **standardmäßig ist es aus**. Wer seine Hotelrechnungen ohnehin in der Buchhaltung führt, lässt es aus und merkt nichts davon.

Ist der Schalter an und gab es eine Übernachtung, fragt die Integration nach der Übernachtungs-Frage: *Übernachtungskosten laut Rechnung, gesamt und brutto, ohne Frühstück und Verpflegung?* Antwort: der **Betrag**, gern mit Hotel oder Rechnungsnummer als Verweis auf den Beleg, z. B. `189,90 Hotel Mercure, RE 4711`. Mit *Keine* (oder `-`) gibt es keine Hotelkosten.

- Der Betrag erscheint als eigene Zeile **Übernachtungskosten laut Beleg** in der Abrechnung, geht in die Summe ein und steht in der Buchungsliste auf einem eigenen Konto (SKR03/04 für Selbstständige 4676/6680, für Angestellte 4666/6660; bei eigenem Kontenrahmen unter *Rechtliche Vorgaben und Konten* einstellbar).
- Die Monats-/Jahresübersicht bekommt eine Spalte *Übernachtung*.
- Nachträglich ändern: Dienst `reisekosten.regenerate` mit `lodging`, z. B. `100 Pension Müller`. Bei `reisekosten.add_trip` geht das ebenfalls.
- **Hinweise:** Der Betrag wird brutto als Gesamtbetrag gebucht, **Vorsteuer wird nicht ausgewiesen**. Ein im Zimmerpreis enthaltenes Frühstück gehört nicht in den Betrag; es wird über die Frage nach gestellten Mahlzeiten gekürzt. Wie das im Einzelfall zu behandeln ist, klärst du mit Steuerberater oder Arbeitgeber.

## Auslandsreisen (optional)
Bei der Einrichtung (und später unter *Optionen → Grunddaten*) gibt es den Schalter *Auslandsreisen: nach dem Land der Reise fragen*; er ist standardmäßig **aus**. Ist er an, fragt die Integration auf dem Handy nach dem Land. Ein Vorschlag kommt aus Ort und Titel des Kalendertermins und, wenn du den Standort-Sensor der Companion-App (*Geocoded Location*) wählst, vom Standort, den das Handy unterwegs je Tag meldet (Vorschlag mit Datum, z. B. `02.03. Deutschland, 03.03. Österreich`). *Inland* beendet die Frage.

- **Ein Land:** einfach `Schweiz` oder `New York` antworten. Städte mit eigenem Satz (z. B. New York, Paris, London, Genf) werden erkannt, andere Städte rechnen mit dem Landessatz.
- **Mehrere Länder mit Datum:** `04.05 Deutschland, 05.05 USA New York, 08.05 Österreich`. Ein Land gilt ab dem Datum bis zum nächsten Eintrag.
- Die Verpflegungspauschale wird je Kalendertag aus der **BMF-Tabelle** (Schreiben vom 5.12.2025, gültig ab 1.1.2026) berechnet; die Kürzung für gestellte Mahlzeiten richtet sich nach dem 24-Stunden-Satz des jeweiligen Tages. Länder ohne eigenen Eintrag rechnen mit dem Satz von Luxemburg (*Sonstiges Land*).
- Maßgebend ist der Ort, den du vor 24 Uhr Ortszeit erreichst (Anreise- und Zwischentage) bzw. der letzte Tätigkeitsort (Abreisetag). Gib das Land entsprechend an.
- Übernachtungspauschalen gibt es nicht; Hotelkosten laufen weiter über die Hotelkosten-Option. In der Übersicht (CSV) steht eine neue letzte Spalte *Länder*.

## Dreimonatsfrist
Die Verpflegungspauschale gibt es bei einer längerfristigen Tätigkeit an **derselben Tätigkeitsstätte** nur für die ersten drei Monate (§ 9 Abs. 4a Satz 6 und 7 EStG). Die Integration erkennt das **ausschließlich über die Adresse im Ort-Feld deiner Kalendertermine**. Sie braucht einen eingerichteten Kalender und bei **jedem Termin die vollständige Adresse** (Straße, Hausnummer, PLZ); Termine ohne Ort zählen nicht. Das Handy und der Standort-Sensor, die für die Länder- und Kilometervorschläge genutzt werden, spielen dafür keine Rolle. Fahrt- und Hotelkosten sind nicht betroffen, nur die Pauschale. Der Schalter *Dreimonatsfrist prüfen* (Einrichtung und *Optionen → Grunddaten*) ist standardmäßig **an**.

**So wird gezählt:**
- Verglichen wird die **Adresse** (Straße mit Hausnummer und Postleitzahl; ohne PLZ der ganze Text). Verschiedene Kunden gelten auch bei kurzer Entfernung als verschiedene Orte. Die eigene Firmenadresse zählt nie.
- Eine **Kette** beginnt, sobald innerhalb von **sieben aufeinanderfolgenden Tagen mindestens drei Tage** an derselben Adresse liegen (auch über den Wochenwechsel, z. B. Samstag bis Montag). Der erste dieser Tage ist der Fristbeginn.
- Die Kette **bleibt bestehen**, solange zwischen zwei Aufenthalten höchstens 28 Tage liegen. Auch ein einzelner Tag hält sie aufrecht; schwächere Wochen unterbrechen sie nicht. Erst **28 Tage am Stück ohne Aufenthalt** beenden sie. Eine neue Kette braucht wieder drei Tage innerhalb von sieben Tagen.
- Die Pauschale gibt es bis zum Tag vor dem Ablauf von drei Monaten ab Fristbeginn.

**Ablauf:**
1. Läuft eine Kette auf die drei Monate zu (ab zwei Monaten), kommt **einmal ein Hinweis aufs Handy**. Auf der Abrechnung steht dazu nichts.
2. Bei der **ersten Abrechnung, die Tage nach dem Fristende enthält**, fragt die Integration auf dem Handy, ob es durchgehend dieselbe Tätigkeitsstätte war. Bei **Ja** gibt es für diese Tage keine Pauschale, bei **Nein** wird wie bisher abgerechnet.
3. Bei Ja gilt die Entscheidung für die ganze Kette: Spätere Reisen werden **ohne neue Frage** gekürzt. Bei Nein fragt die Integration bei **jeder weiteren Abrechnung der Kette** wieder.
4. Bei einer Kürzung steht die **Begründung auf der Abrechnung** (Adresse und Fristbeginn), und es entsteht ein zusätzliches PDF **Nachweis Dreimonatsfrist** mit allen Aufenthaltstagen und der Wochenübersicht. Es liegt neben der Abrechnung (und in OneDrive, wenn aktiviert); auf dem Handy öffnest du es über die Schaltfläche an der Benachrichtigung.
5. **Korrigieren:** Die Entscheidung lässt sich nachträglich ändern, im Dashboard über das Feld *Dreimonatsfrist* der Karte *Abrechnung korrigieren* (Wie bisher / Keine Pauschale ab Fristende / Ohne Kürzung abrechnen) und dann *Abrechnung neu erzeugen*, oder über den Dienst `reisekosten.regenerate` mit `three_month_rule: apply` bzw. `skip`.

**Wichtig:**
- Nach dem Update auf 0.17.1 liest die Integration einmal die **Kalendertermine der letzten 12 Monate** ein, damit laufende Ketten richtig beginnen. Das geht auch jederzeit manuell über den Dienst `reisekosten.import_stays` (Feld `months`, 1 bis 36); dabei kommt eine Nachricht mit den laufenden Ketten. Bereits erstellte Abrechnungen bleiben unverändert. Eine ältere Abrechnung nach Fristende prüfst du über *Abrechnung neu erzeugen* mit dem Feld *Dreimonatsfrist*; die Aufenthalte der Reise werden dafür aus dem Kalender gelesen.
- Ohne Ort im Kalendertermin, auch bei einzelnen Terminen, entstehen Lücken in der Kette. Fehlt die Adresse bei mehreren Terminen, kann eine Kette zu spät beginnen oder früher enden als in Wirklichkeit.
- Das Drei-Tage-Kriterium stammt aus dem BMF-Schreiben zum Reisekostenrecht für Arbeitnehmer (25.11.2020); eine eigene Regel für Selbstständige habe ich nicht gefunden. Die Frist selbst gilt nach der Rechtsprechung auch für Selbstständige (BFH III R 94/10). Die Integration wendet die strengere Zählweise an und lässt dir die Entscheidung. Bitte im Zweifel mit dem Steuerberater abstimmen.

## Monats- und Jahresübersicht
Für Steuerberater oder Buchhaltung erzeugt die Integration eine Übersicht aller Abrechnungen eines Monats oder Jahres als **PDF** (Querformat, mit Summenzeile) und **CSV** (Semikolon, Dezimalkomma, UTF-8 mit BOM – öffnet in Excel direkt richtig). Eine Reise zählt in den Monat, in dem sie **endet**. Pro Reise stehen Zeitraum, Zweck, Tage, Verpflegung, Kilometer, Fahrtkosten und Summe in der Übersicht.

- **Automatisch:** Am **1. Januar** erstellt die Integration von selbst die Jahresübersicht des Vorjahres (für die Steuererklärung) und schickt den Link aufs Handy. Das passiert einmal pro Jahr und nur, wenn es im Vorjahr Reisen gab. Abschaltbar unter *Optionen → Grunddaten*.
- **Knöpfe:** *Übersicht Vormonat erstellen*, *Übersicht laufendes Jahr erstellen* und *Übersicht Vorjahr erstellen*.
- **Knopf *Aufenthalte einlesen*:** liest die Kalendertermine der letzten 12 Monate für die Dreimonatsfrist neu ein (wie der Dienst `reisekosten.import_stays`), zum Beispiel nachdem du Adressen in alten Terminen ergänzt hast. Das Ergebnis kommt als Nachricht aufs Handy.
- **Dienst:** `reisekosten.export_summary` mit `year`, `month` und `format` (`both`, `pdf`, `csv`). Ohne Jahr gilt das laufende Jahr, ohne Monat das ganze Jahr. Der Dienst liefert Anzahl, Summe und Dateinamen als Antwort.

Die Dateien liegen im selben Ordner wie die Abrechnungen (`Reisekostenuebersicht_2026-11.pdf`, `Reisekostenuebersicht_2026.csv`), werden bei aktivem Upload auch in OneDrive abgelegt und als signierter Link aufs Handy geschickt. Maßgeblich ist immer die Summe der bereits erstellten Abrechnungen: Lässt sich eine ältere Reise mit den heutigen Sätzen nicht mehr identisch nachrechnen, steht nur ihre Summe ohne Aufschlüsselung in der Übersicht, mit einem Hinweis im PDF.

## Einstellungen
Optionen → *Grunddaten* (Person, Zone, Tätigkeit, Arbeitsstätte, Kontenrahmen, Kilometerzähler, Handy, Name/Firma/Adresse, Kalender, Speicherort, OneDrive, Wartezeit, Erinnerung) und *Rechtliche Vorgaben und Konten*. Ein Gerätewechsel ist dort ohne Neueinrichtung möglich.

## Entitäten fürs Dashboard
Die Integration legt ein Gerät „Reisekosten“ mit diesen Entitäten an (die IDs hängen von der Sprache ab, hier die deutschen):

| Entität | Inhalt |
|---|---|
| `binary_sensor.reisekosten_unterwegs` | An, solange die Person außerhalb der Zone ist (Attribut `seit`) |
| `sensor.reisekosten_letzte_abrechnung` | Nummer der letzten Abrechnung; Attribute `betrag`, `reise`, `zweck`, `von`, `bis`, `datei`, `link` |
| `sensor.reisekosten_summe_monat` | Summe der Abrechnungen im laufenden Monat (EUR) |
| `sensor.reisekosten_summe_jahr` | Summe im laufenden Jahr (EUR) |
| `sensor.reisekosten_reisen_dieses_jahr` | Anzahl der Abrechnungen im laufenden Jahr |
| `sensor.reisekosten_offene_reisen` | Anzahl unbeantworteter Reisen; Attribut `reisen` mit Start, Ende und der offenen Frage |

Die folgenden Karten sind so aufgebaut wie in der Ansicht „Büro“ des Autors (Dashboard mit *Bereiche*-Ansicht, Abschnitte als Raster). Die Entitäts-IDs sind die deutschen Standardnamen; bei dir können sie mit einem Präfix beginnen (z. B. `sensor.buro_reisekosten_martin_summe_jahr`). Am einfachsten fügst du die Karten im Dashboard-Editor über *Karte hinzufügen → Manuell* ein und passt die IDs an.

### Übersicht
<img src="https://raw.githubusercontent.com/TSNr1/ha-reisekostenabrechnung/main/docs/dashboard-uebersicht.png" alt="Karte Übersicht" width="320">

```yaml
type: grid
cards:
  - type: heading
    heading: Übersicht
    icon: mdi:briefcase-clock
  - type: entities
    entities:
      - entity: binary_sensor.reisekosten_unterwegs
        name: Unterwegs
      - entity: sensor.reisekosten_letzte_abrechnung
        name: Letzte Abrechnung
      - entity: sensor.reisekosten_summe_monat
        name: Summe Monat
      - entity: sensor.reisekosten_summe_jahr
        name: Summe Jahr
      - entity: sensor.reisekosten_reisen_dieses_jahr
        name: Reisen dieses Jahr
      - entity: sensor.reisekosten_offene_reisen
        name: Offene Reisen
```

### Übersichten erstellen
<img src="https://raw.githubusercontent.com/TSNr1/ha-reisekostenabrechnung/main/docs/dashboard-uebersichten-erstellen.png" alt="Karte Übersichten erstellen" width="320">

Diese Karte gehört in denselben Abschnitt direkt unter die Übersicht. Die Knöpfe erzeugen die Monats- und Jahresübersicht (siehe [Monats- und Jahresübersicht](#monats--und-jahresübersicht)).

```yaml
type: grid
cards:
  - type: heading
    heading: Übersichten erstellen
    heading_style: subtitle
  - type: entities
    entities:
      - entity: button.reisekosten_ubersicht_vormonat_erstellen
        name: Vormonat
      - entity: button.reisekosten_ubersicht_laufendes_jahr_erstellen
        name: Laufendes Jahr
      - entity: button.reisekosten_ubersicht_vorjahr_erstellen
        name: Vorjahr
```

### Abrechnung korrigieren
<img src="https://raw.githubusercontent.com/TSNr1/ha-reisekostenabrechnung/main/docs/dashboard-abrechnung-korrigieren.png" alt="Karte Abrechnung korrigieren" width="320">

Zum Korrigieren gibt es zusätzlich Eingabe-Entitäten: `select.reisekosten_abrechnung` (Auswahl, neueste zuerst), `text.reisekosten_reise`, `text.reisekosten_zweck`, `text.reisekosten_gestellte_mahlzeiten`, `number.reisekosten_kilometer`, `switch.reisekosten_ubernachtung`, `select.reisekosten_dreimonatsfrist` sowie die Knöpfe „Abrechnung neu erzeugen“, „Abrechnung löschen“, „Offene Reise verwerfen“ und „Offene Frage erneut senden“. Beim Auswählen werden die Felder mit den Werten der Abrechnung gefüllt; geändert wird erst nach „Abrechnung neu erzeugen“. (Abrechnungen vor 0.6.0 lassen sich nicht neu erzeugen.) Die Kilometer-Zeile ist nur sinnvoll, wenn die Kilometer-Abrechnung eingeschaltet ist. Das Feld *Dreimonatsfrist* wirkt nur bei Abrechnungen, die in einer Kette liegen (siehe [Dreimonatsfrist](#dreimonatsfrist)). Der Knopf *Aufenthalte einlesen* liest die Kalendertermine der letzten 12 Monate neu ein, zum Beispiel nachdem du Adressen in alten Terminen ergänzt hast. Hotelkosten und Länder lassen sich über den Dienst `reisekosten.regenerate` (Felder `lodging`, `countries`) korrigieren.

```yaml
type: grid
cards:
  - type: heading
    heading: Abrechnung korrigieren
    icon: mdi:file-document-edit
  - type: entities
    entities:
      - entity: select.reisekosten_abrechnung
        name: Abrechnung
      - entity: text.reisekosten_reise
        name: Reise
      - entity: text.reisekosten_zweck
        name: Zweck
      - entity: text.reisekosten_gestellte_mahlzeiten
        name: Mahlzeiten
      - entity: number.reisekosten_kilometer
        name: Kilometer
      - entity: switch.reisekosten_ubernachtung
        name: Übernachtung
      - entity: select.reisekosten_dreimonatsfrist
        name: Dreimonatsfrist
      - entity: button.reisekosten_aufenthalte_einlesen
        name: Aufenthalte einlesen
        tap_action:
          action: toggle
      - entity: button.reisekosten_abrechnung_neu_erzeugen
        name: Neu erzeugen
        tap_action:
          action: toggle
      - entity: button.reisekosten_abrechnung_loschen
        name: Löschen
        tap_action:
          action: toggle
          confirmation:
            text: Abrechnung wirklich löschen?
```

### Offene Reise
<img src="https://raw.githubusercontent.com/TSNr1/ha-reisekostenabrechnung/main/docs/dashboard-offene-reise.png" alt="Karte Offene Reise" width="320">

Mit `text.reisekosten_antwort_auf_offene_frage` lässt sich die Handy-Frage auch am Dashboard beantworten.

```yaml
type: grid
cards:
  - type: heading
    heading: Offene Reise
    heading_style: subtitle
  - type: entities
    entities:
      - entity: text.reisekosten_antwort_auf_offene_frage
        name: Antwort
      - entity: button.reisekosten_offene_reise_verwerfen
        name: Reise verwerfen
      - entity: button.reisekosten_offene_frage_erneut_senden
        name: Frage erneut senden
```

### Link zur letzten PDF
Signiert, 24 Stunden gültig:

```yaml
type: markdown
content: >
  [Letzte Abrechnung öffnen]({{ state_attr('sensor.reisekosten_letzte_abrechnung', 'link') }})
```

## Dienste
- `reisekosten.add_trip` – Reise manuell anlegen (`start`, `end`; nicht angegebene Felder werden per Handy-Rückfrage erfragt)
- `reisekosten.answer` – Rückfrage ohne Handy beantworten
- `reisekosten.discard` – offene Reise verwerfen (keine Dienstreise)
- `reisekosten.regenerate` – Abrechnung mit gleicher Nummer neu erzeugen, optional mit korrigierten Angaben
- `reisekosten.delete_trip` – Abrechnung samt PDF (und OneDrive-Kopie) löschen
- `reisekosten.list_trips` – erstellte Abrechnungen auflisten
- `reisekosten.export_summary` – Monats- oder Jahresübersicht als PDF/CSV erzeugen
- `reisekosten.import_stays` – Kalendertermine der letzten Monate einlesen (Dreimonatsfrist, siehe [Dreimonatsfrist](#dreimonatsfrist))

## Geplant (Coming soon)
Ideen und Vorhaben, geordnet nach Nähe zur Umsetzung. Das ist eine Wunschliste ohne Terminzusage; Reihenfolge und Umfang können sich ändern. Wünsche gern als [Issue](../../issues) melden.

**Als Nächstes**
- **Belege zu den Hotelkosten:** Foto oder PDF der Hotelrechnung über einen OneDrive-Ordner der Reise zuordnen und an die Abrechnungs-PDF anhängen (die Beträge selbst gibt es seit 0.15.0).

**Danach**
- **Eigene Dashboard-Karte** statt der Entitäten-Karten, mit Bearbeiten und PDF-Vorschau.
- **Zweite Zone** (z. B. Betriebsstätte oder Kunde) und mehrere Personen pro Einrichtung.
- **Test und Anpassungen für iPhone** (Benachrichtigungen und Eingabe sind bisher nur mit Android getestet).

**Bewusst offen / noch unklar**
- **Liste der Fahrten Wohnung–Arbeitsstätte** für die Entfernungspauschale (Pendlerliste).
- Weitere Sprachen und Länder für die Berechnungsregeln.

## Änderungen
Siehe [CHANGELOG.md](CHANGELOG.md).

## Hinweise
- Keine Steuerberatung. Pauschalen und Konten bitte mit dem Steuerberater abstimmen.
- Nicht umgesetzt: Übernachtungspauschalen im Ausland, Beleg-Anhang zu den Hotelkosten, zweite Zone (Betriebsstätte). Siehe [Geplant](#geplant-coming-soon).

## Haftungsausschluss
Diese Software wird unentgeltlich und **„wie besehen“ ohne jede Gewähr** bereitgestellt.

- **Keine Steuer- oder Rechtsberatung:** Die Berechnung von Pauschalen, Kürzungen, Mitternachtsregel, Kilometersätzen und Konten ist eine Hilfestellung. Für Richtigkeit, Vollständigkeit und Aktualität der Beträge und Vorgaben wird keine Gewähr übernommen. Steuerliche Regeln ändern sich und hängen vom Einzelfall ab.
- **Eigene Prüfung:** Jede erzeugte Abrechnung ist vor der Verwendung (Buchhaltung, Steuererklärung, Erstattung) selbst zu prüfen und bei Bedarf mit Steuerberater oder Finanzamt abzustimmen.
- **Haftung:** Die Nutzung erfolgt auf eigenes Risiko. Der Autor haftet – soweit gesetzlich zulässig – nicht für Schäden, die aus der Nutzung oder Nichtverfügbarkeit der Software entstehen, etwa fehlerhafte Abrechnungen, nicht erstellte oder verlorene PDFs, Steuernachzahlungen oder Datenverlust. Unberührt bleibt die Haftung für Vorsatz und grobe Fahrlässigkeit, für die Verletzung von Leben, Körper und Gesundheit sowie eine nach zwingendem Recht bestehende Haftung.
- **Datenschutz:** Die Integration verarbeitet Standort-Status der gewählten Person, Kalendertermine und Reisedaten ausschließlich in deiner Home-Assistant-Installation. Nur wenn du den OneDrive-Upload aktivierst, wird die fertige PDF an OneDrive übertragen.
- Kein Zusammenhang mit Anbietern von Reisekostenabrechnungen; Namen sind Marken ihrer jeweiligen Inhaber.

## Entwicklung
`python3 -m unittest discover -s tests` · `python3 demo.py` erzeugt eine Beispiel-PDF.

**Releases:** Ändert sich beim Merge auf `main` die `version` in `custom_components/reisekosten/manifest.json`, legt der Workflow `release.yml` automatisch das Release `v<Version>` an. Er führt vorher die Tests aus und nimmt als Beschreibung den Abschnitt `## [<Version>]` aus `CHANGELOG.md` (fehlt er, bricht der Workflow ab). Gibt es den Tag schon, passiert nichts. Über *Actions → Release → Run workflow* lässt sich ein fehlendes Release für die aktuelle Version nachträglich erzeugen.

## English summary
Home Assistant custom integration for **German** business-trip expense statements (Reisekostenabrechnung). It watches a `person`, detects trips that exceed the minimum duration, asks for destination, purpose, mileage, overnight stays and provided meals on the phone, suggests data from your calendars, calculates meal allowances for Germany (2026 rates, optional foreign-country rates, three-month rule based on calendar locations) and creates a PDF statement with a booking list (SKR03/SKR04), optionally copied to OneDrive. Supports self-employed, employees or both, an optional workplace zone, corrections from a dashboard, optional hotel costs per receipt (off by default, chosen during setup), and monthly or yearly summaries as PDF and CSV (buttons or service; the previous year's summary is created automatically on 1 January). Install via HACS (custom repository, category *Integration*) or manually. **Planned:** attaching receipts to hotel costs, own dashboard card. **Beta. The user interface is available in German and English; the README and the generated statement are in German. This is not tax advice.**
