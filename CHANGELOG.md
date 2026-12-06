# Changelog

Alle wichtigen Änderungen an dieser Integration. Format angelehnt an [Keep a Changelog](https://keepachangelog.com/de/1.1.0/).

## [0.17.4]
### Neu
- **Mehrere Fahrzeuge für den Kilometer-Vorschlag.** In den Optionen (*Grunddaten*) lassen sich jetzt mehrere Kilometerzähler-Sensoren wählen. Bei der Abfahrt merkt sich die Integration die Stände aller Sensoren; zur ersten Frage (nach der Wartezeit) liest sie sie erneut. Hat sich ein Zähler verändert, kommt seine Differenz als Vorschlag wie bisher. Haben sich mehrere verändert, zeigt die Kilometer-Frage die Kilometer je Fahrzeug und die Summe. Bei zwei Fahrzeugen gibt es die Knöpfe *Alle: x km* (addiert), *Nur <Fahrzeug 1>* und *Nur <Fahrzeug 2>*; bei drei oder mehr bleibt der Vorschlag die Summe, die Werte je Fahrzeug stehen im Text, und eine Auswahl tippst du selbst ein, weil Android höchstens drei Knöpfe zeigt. Als Name dient der Name des Sensors.
- Bei mehreren Abwesenheiten am selben Tag werden die Kilometer je Fahrzeug addiert, auch wenn dabei verschiedene Fahrzeuge benutzt wurden.
### Hinweise
- **Bestehende Einstellungen mit einem Sensor funktionieren unverändert.** Ein beim Update gerade gespeicherter Abfahrtsstand wird dem ersten Sensor zugeordnet.
- Wie bisher enthält der Vorschlag alle Fahrten zwischen Abfahrt und Rückkehr, auch private Wege und Fahrten anderer Personen mit demselben Auto. Welche Fahrzeuge und wie viele Kilometer zählen, entscheidest du bei der Frage.
- Bei zwei bewegten Fahrzeugen entfällt am Handy der Knopf zum freien Eintippen; eine eigene Zahl lässt sich über das Dashboard-Feld *Antwort* eingeben.

## [0.17.3]
### Behoben
- **Kilometer mehrerer Abwesenheiten am selben Tag werden addiert.** Bisher galt bei zusammengefassten Abwesenheiten (z. B. morgens zum Kunden, mittags heim, nachmittags zu einem anderen) nur die zuletzt gemessene Strecke, die erste ging verloren. Jetzt addiert die Integration die Teilstrecken des Reisetages aus dem Kilometerzähler. Das gilt auch, wenn die erste Abwesenheit allein noch keine Reise war.
### Neu
- **Wartezeit bis zur ersten Frage.** Die erste Frage einer neuen Reise kommt jetzt standardmäßig **15 Minuten nach der Rückkehr** statt sofort. Das gibt dir nach der Heimkehr Ruhe und dem Auto Zeit, den Kilometerstand zu melden: Der Zählerstand wird erst zur ersten Frage erneut gelesen. Die Wartezeit ist unter *Optionen → Grunddaten* einstellbar, **0 bedeutet sofort**. Bist du in der Wartezeit schon wieder unterwegs, bleibt der bisher gelesene Stand unverändert, damit die neue Fahrt nicht eingerechnet wird. Nach einem Neustart von Home Assistant werden offene Reisen sofort gefragt.
### Hinweise
- **Der Kilometer-Vorschlag enthält alle Fahrten zwischen Abfahrt und Rückkehr**, auch private Wege und Fahrten anderer Personen mit demselben Auto. Was davon als Reisekosten zählt, entscheidest du; die Zahl lässt sich am Handy ändern. Der Hinweis steht im README. Eine Steuerberater-Auskunft zu Fahrten zum Einkaufen und Essen auf mehrtägigen Reisen steht noch aus.
- Geplant, aber noch nicht gebaut: ein Gegencheck des Zählers mit der Strecke zu den Kalenderorten (Waze-Integration). Er würde nur eine Untergrenze liefern, weil Wege vor Ort fehlen, und wird erst gebaut, wenn Nutzer mit Zähler-Sensor falsche Werte melden.

## [0.17.2]
### Neu
- **Knopf *Aufenthalte einlesen*.** Er liest die Kalendertermine der letzten 12 Monate für die Dreimonatsfrist neu ein, genau wie der Dienst `reisekosten.import_stays`, und lässt sich direkt ins Dashboard legen (z. B. zu den Knöpfen der Karte *Abrechnung korrigieren* oder der Übersichten). Das Ergebnis, also die laufenden Ketten, kommt als Nachricht aufs Handy. Fehlt der Kalender, ist die Option *Dreimonatsfrist prüfen* aus oder lässt sich der Kalender nicht lesen, erscheint statt einer Fehlermeldung eine verständliche Nachricht.
### Hinweise
- Wie bisher stammen die Aufenthalte ausschließlich aus den Adressen der Kalendertermine; bei jedem Termin muss die vollständige Adresse stehen.
- Der neue Knopf heißt in der Entitätenliste *Aufenthalte einlesen* und wird beim Update automatisch angelegt.

## [0.17.1]
### Neu
- **Kalenderimport für die Dreimonatsfrist.** Bisher zählten Aufenthalte erst ab dem Update auf 0.17.0; eine schon laufende Frist begann für die Integration erst mit der ersten Reise danach. Jetzt liest die Integration nach dem Update einmal automatisch (etwa 90 Sekunden nach dem Start) die **Kalendertermine der letzten 12 Monate** ein und baut daraus die Ketten auf. Danach kommt eine Nachricht aufs Handy mit den laufenden Ketten (Adresse, Fristbeginn, Fristende, gegebenenfalls „abgelaufen“) oder dem Hinweis, dass keine Kette läuft. Schlägt das Lesen fehl, versucht die Integration es beim nächsten Start erneut.
- **Dienst `reisekosten.import_stays`** zum manuellen Einlesen, mit dem Feld `months` (1 bis 36, Standard 12). Er ersetzt den bisher eingelesenen Verlauf und kann gefahrlos wiederholt werden, zum Beispiel nachdem du Adressen in alten Terminen ergänzt hast.
- **Ältere Abrechnungen prüfen:** *Abrechnung neu erzeugen* mit dem Feld *Dreimonatsfrist* (Dashboard oder Dienst `reisekosten.regenerate`, `three_month_rule`) funktioniert jetzt auch für Abrechnungen aus der Zeit vor der Frist-Prüfung. Die Aufenthalte der Reise werden dafür aus dem Kalender gelesen und mit dem Import verbunden. Bereits erstellte Abrechnungen werden nie automatisch verändert.
### Hinweise
- **Die Aufenthalte stammen ausschließlich aus den Orten (Adressen) deiner Kalendertermine.** Das Handy und der Standort-Sensor, die für Länder- und Kilometervorschläge genutzt werden, spielen dafür keine Rolle. Bei jedem Termin muss deshalb die vollständige Adresse (Straße, Hausnummer, PLZ) stehen; Termine ohne Ort zählen nicht, fehlende Adressen können eine Kette zu spät beginnen oder früher enden lassen. Der Hinweis steht in der Einrichtung, in den Optionen, im README und in der Beschreibung des Dienstes.
- Eigene Firmenadresse und Termine ohne Ort werden beim Import ignoriert, wie bisher.
- Intern: Die Tests setzen die Uhrzeit pro Test zurück, damit sich Tests nicht gegenseitig beeinflussen.

## [0.17.0]
### Neu
- **Dreimonatsfrist für die Verpflegungspauschale.** Bei einer Tätigkeit an derselben Adresse gibt es die Pauschale nur für die ersten drei Monate (§ 9 Abs. 4a Satz 6 und 7 EStG). Die Integration wertet dafür die **Orte deiner Kalendertermine** aus (neuer Schalter *Dreimonatsfrist prüfen* in Einrichtung und *Optionen → Grunddaten*, standardmäßig **an**). Verglichen wird die Adresse aus Straße mit Hausnummer und Postleitzahl; verschiedene Kunden zählen auch bei geringer Entfernung als verschiedene Orte, die eigene Firmenadresse zählt nie.
- **So entsteht eine Kette:** Sobald innerhalb von sieben aufeinanderfolgenden Tagen mindestens drei Tage an derselben Adresse liegen (auch Samstag bis Montag), beginnt die Frist. Die Kette bleibt bestehen, solange zwischen zwei Aufenthalten höchstens 28 Tage liegen; auch ein einzelner Tag hält sie aufrecht, schwächere Wochen unterbrechen sie nicht. Erst 28 Tage am Stück ohne Aufenthalt beenden sie, eine neue Kette braucht wieder drei Tage innerhalb von sieben Tagen.
- **Hinweis aufs Handy:** Läuft eine Kette auf die drei Monate zu (ab zwei Monaten), kommt einmal eine Nachricht mit Adresse und Fristende. Auf der Abrechnung steht dazu nichts.
- **Frage bei der ersten Abrechnung nach Fristende:** Enthält eine Abrechnung Tage nach dem Fristende, fragt die Integration auf dem Handy, ob es durchgehend dieselbe Tätigkeitsstätte war. Bei *Ja* entfällt die Pauschale für diese Tage, bei *Nein* wird wie bisher abgerechnet. Ein *Ja* gilt für die ganze Kette, spätere Reisen werden ohne neue Frage gekürzt; bei *Nein* fragt die Integration bei jeder weiteren Abrechnung der Kette wieder.
- **Begründung und Nachweis:** Gekürzte Tage erscheinen auf der Abrechnung mit 0,00 EUR und der Begründung (Dreimonatsfrist, Adresse, Fristbeginn). Dazu entsteht ein zusätzliches PDF *Nachweis Dreimonatsfrist* mit allen Aufenthaltstagen und der Wochenübersicht, neben der Abrechnung abgelegt (und in OneDrive, wenn aktiviert). In der Benachrichtigung öffnest du es über die Schaltfläche *Nachweis Dreimonatsfrist*.
- **Nachträglich ändern:** Die Entscheidung lässt sich über das neue Feld *Dreimonatsfrist* (`select.reisekosten_dreimonatsfrist`) in der Karte *Abrechnung korrigieren* ändern (*Wie bisher / Keine Pauschale ab Fristende / Ohne Kürzung abrechnen*) und mit *Abrechnung neu erzeugen* übernehmen. Der Dienst `reisekosten.regenerate` kennt dafür das Feld `three_month_rule` (`apply` oder `skip`), `reisekosten.answer` den Schritt `frist`.
### Hinweise
 Ältere Reisen fließen nicht in eine Kette ein; eine bereits laufende Frist beginnt für die Integration mit der ersten Reise nach dem Update. Das steht auch als Hinweis bei der Einrichtung.
- Ohne Kalender oder ohne Ort im Kalendertermin gibt es keine Aufenthalte und damit keine Kette.
- Das Drei-Tage-Kriterium stammt aus dem BMF-Schreiben für Arbeitnehmer (25.11.2020); eine eigene Regel für Selbstständige habe ich nicht gefunden. Die Frist selbst gilt nach der Rechtsprechung auch für Selbstständige (BFH III R 94/10). Die Integration zählt streng und überlässt dir die Entscheidung bei der Frage. Im Zweifel bitte mit dem Steuerberater abstimmen.
- Die Abbildung der Karte *Abrechnung korrigieren* in der README zeigt das neue Feld noch nicht; die YAML-Vorlage enthält es.

## [0.16.2]
### Geändert
- Die Auswahl des Standort-Sensors in den Optionen zeigt nur noch Sensoren, die einen Ländercode liefern (z. B. *Geocoded Location* der Companion-App), statt aller Sensoren. Findet die Integration keinen, werden alle Sensoren der Companion-App angeboten. Eine bereits gewählte Entität bleibt immer wählbar.

## [0.16.1]
### Behoben
- **Ländervorschlag vom Standort funktionierte praktisch nie.** Der Standort-Sensor wurde erst bei der Rückkehr in die Home-Zone gelesen und meldete dann Deutschland. Jetzt beobachtet die Integration den Sensor, solange du unterwegs bist, und merkt sich je Kalendertag das letzte Land. Bei der Länderfrage kommt ein fertiger Vorschlag mit Datum, z. B. `02.03. Deutschland, 03.03. Österreich`, den du mit einem Tipp übernimmst.
- Der Heimreisetag zählt nach dem letzten Aufenthaltsort im Ausland (Abreisetag-Regel des BMF), nicht nach Deutschland.
### Hinweise
- Die Integration rechnet ausschließlich nach deutschem Steuerrecht (Hauptwohnsitz in Deutschland); das steht jetzt ausdrücklich im README.
- Reisen ganz im Inland bekommen weiterhin keinen Ländervorschlag. „Inland“ wird am Ländercode `DE` erkannt.
- Der Vorschlag ist nur so genau wie die Standortmeldungen des Handys unterwegs; bei fehlendem Empfang kann ein Tag fehlen und wird dann vom Vortag übernommen. Bitte vor dem Übernehmen kurz prüfen.

## [0.16.0]
### Neu
- **Auslandsreisen (optional).** Neuer Schalter *Auslandsreisen: nach dem Land der Reise fragen* (Einrichtung und *Optionen → Grunddaten*, standardmäßig **aus**). Ist er an, fragt die Integration auf dem Handy nach dem Land der Reise. Mehrere Länder sind mit Datum möglich, z. B. `04.05 Deutschland, 05.05 USA New York, 08.05 Österreich`. Mit *Inland* wird die Frage beendet.
- **Verpflegungspauschalen nach BMF-Tabelle 2026** (166 Länder, Städte mit eigenem Satz wie New York, Paris, London, Genf). Der Satz gilt je Kalendertag; die Kürzung für gestellte Mahlzeiten richtet sich nach dem 24-Stunden-Satz des jeweiligen Tages. Länder ohne eigenen Eintrag rechnen mit dem Satz von Luxemburg (*Sonstiges Land*), die Gleichstellungen des BMF (z. B. Mikronesien mit Philippinen) sind berücksichtigt. Übernachtungspauschalen gibt es nicht; Hotelkosten laufen weiter über die Option aus 0.15.0.
- **Vorschläge:** Das Land wird aus Ort und Titel des Kalendertermins vorgeschlagen und, wenn ein Standort-Sensor der Companion-App (*Geocoded Location*) gewählt ist, aus dem Standort bei der Rückkehr.
- In der Abrechnung steht bei Auslandstagen das Land hinter der Verpflegungszeile; Inland und Ausland werden getrennt gebucht. Die Übersicht nennt die Auslandsorte.
- Die Dienste `reisekosten.add_trip` und `reisekosten.regenerate` kennen das Feld `countries`, `reisekosten.answer` den Schritt `country`.
### Hinweise
- Die CSV-Übersicht hat eine zusätzliche letzte Spalte *Länder*. Wer die CSV automatisch einliest, sollte die Spaltenzuordnung prüfen.
- Die Sätze gelten für 2026. Für spätere Jahre muss mit dem BMF-Schreiben des Jahres ein neuer Block ergänzt werden; bis dahin wird der letzte vorhandene verwendet.

## [0.15.0]
### Neu
- **Hotelkosten laut Beleg (optional).** Wer Übernachtungen beim Arbeitgeber abrechnet, kann die Hotelkosten in der Abrechnung mit erfassen. Bei der Einrichtung (und später unter *Optionen → Grunddaten*) gibt es den Schalter *Hotelkosten bei Übernachtungen erfragen*; er ist standardmäßig **aus**, wer die Hotelrechnungen ohnehin in seiner Buchhaltung führt, bemerkt also keine Änderung.
- Ist er an und gab es eine Übernachtung, fragt die Integration auf dem Handy nach dem Betrag laut Rechnung, gern mit Hotel oder Rechnungsnummer als Verweis auf den Beleg (z. B. `189,90 Hotel Mercure, RE 4711`). *Keine* überspringt die Frage. Der Betrag erscheint als eigene Zeile in der Abrechnung, geht in die Summe und die Buchungsliste ein (eigenes Konto; SKR03/04 vorbelegt, bei eigenem Kontenrahmen einstellbar) und hat in der Monats-/Jahresübersicht eine eigene Spalte *Übernachtung*.
- Die Dienste `reisekosten.add_trip`, `reisekosten.answer` (Schritt `lodging`) und `reisekosten.regenerate` kennen das neue Feld `lodging`.
### Hinweise
- Der Betrag wird brutto gebucht, Vorsteuer wird nicht ausgewiesen. Ein im Zimmerpreis enthaltenes Frühstück gehört nicht in den Betrag, sondern wird über die gestellten Mahlzeiten gekürzt.
- Die CSV-Übersicht hat eine zusätzliche Spalte *Übernachtung EUR* vor der Summe. Wer die CSV automatisch einliest, sollte die Spaltenzuordnung prüfen.
- Der Beleg selbst (Foto/PDF) wird in dieser Version noch nicht abgelegt; das ist als Nächstes geplant.
- Nach dem Update Home Assistant neu starten.

## [0.14.0]
### Neu
- **Monats- und Jahresübersicht als Export.** Alle Abrechnungen eines Monats oder Jahres lassen sich als PDF (Querformat, mit Summenzeile) und als CSV für Steuerberater oder Buchhaltung ausgeben. Die CSV nutzt Semikolon, Dezimalkomma und UTF-8 mit BOM und öffnet in Excel direkt richtig. Eine Reise zählt in den Monat, in dem sie endet.
- **Automatisch zum Jahreswechsel:** Am 1. Januar wird die Jahresübersicht des Vorjahres von selbst erstellt und aufs Handy geschickt (einmal pro Jahr, nur wenn es Reisen gab). Abschaltbar in *Optionen → Grunddaten*.
- Auslösen per **Knopf** (*Übersicht Vormonat erstellen*, *Übersicht laufendes Jahr erstellen*, *Übersicht Vorjahr erstellen*) oder per Dienst `reisekosten.export_summary` (`year`, `month`, `format`). Der Link kommt als Benachrichtigung aufs Handy, die Dateien liegen neben den Abrechnungen und werden bei aktivem Upload auch nach OneDrive kopiert.
- Maßgeblich ist die Summe der bereits ausgestellten Abrechnungen. Lässt sich eine ältere Reise mit den heutigen Sätzen nicht identisch nachrechnen, erscheint nur ihre Summe ohne Aufschlüsselung, mit Hinweis im PDF.
### Hinweise
- Nach dem Update Home Assistant neu starten.

## [0.13.0]
### Neu
- **Erinnerung an offene Fragen.** Bisher kam jede Rückfrage nur einmal aufs Handy; wurde sie übersehen, blieb die Reise unbegrenzt offen. Jetzt erinnert die Integration standardmäßig 3-mal im Abstand von 3 Stunden und danach alle 24 Stunden, bis die Reise beantwortet oder verworfen ist. Die Erinnerung ersetzt die bestehende Benachrichtigung und nennt, seit wann die Reise offen ist. Nach jeder Antwort beginnt der Zeitraum für die nächste Frage neu.
- In *Optionen → Grunddaten* gibt es dafür drei Felder: Abstand in Stunden, Anzahl der Erinnerungen im kurzen Abstand und der spätere Abstand. **0 Stunden** schaltet die Erinnerung aus.
### Hinweise
- Nach einem Neustart von Home Assistant beginnt der Ablauf für offene Reisen wieder von vorn. Nach dem Update Home Assistant neu starten.

## [0.12.1]
### Behoben
- **Warnung im Home-Assistant-Log:** Die stündliche Aktualisierung der Sensoren (für Monats- und Jahreswechsel) lief in einem fremden Thread und löste die Meldung „calls async_write_ha_state from a thread other than the event loop“ aus. Sie läuft jetzt korrekt im Event-Loop. Abrechnungen und Beträge waren davon nicht betroffen.
### Hinweise
- Nach dem Update Home Assistant neu starten.

## [0.12.0]
### Verbessert
- **Rechtliche Vorgaben übersichtlicher:** In den Einstellungen gelten standardmäßig die hinterlegten gesetzlichen Sätze des Reisejahres. Die Eingabefelder für Pauschalen, Kürzungen, km-Sätze und Mitternachtsregel erscheinen erst im nächsten Schritt, wenn du den Schalter **„Eigene Werte statt der gesetzlichen Sätze verwenden“** aktivierst. Konten, Zahlweise und „Kilometer abrechnen“ bleiben direkt im ersten Schritt.
### Hinweise
- Bestehende Einstellungen bleiben erhalten: Wer eigene Werte eingetragen hat, sieht den Schalter aktiv; wer nur die Standardwerte hatte, nutzt jetzt automatisch die Jahrestabelle. Eigene Werte gelten weiter für alle Jahre. Nach dem Update Home Assistant neu starten.

## [0.11.0]
### Neu
- **Sätze pro Jahr.** Die Inlandspauschalen und alle übrigen Regeln sind jetzt je Jahr hinterlegt. Eine Reise wird mit den Sätzen ihres Reisejahres berechnet, auch wenn sie erst im Folgejahr abgerechnet wird. Ändert der Gesetzgeber die Sätze, kommt mit einem Update ein Eintrag für das neue Jahr dazu; frühere Abrechnungen bleiben unverändert. Ein Jahr ohne eigenen Eintrag nutzt die Sätze des Vorjahres.
### Verbessert
- In den Einstellungen werden nur noch deine **eigenen Abweichungen** gespeichert. Bisher wurde bei jedem Speichern eine Kopie aller Werte abgelegt, die künftige Sätze überschrieben hätte. Alte Kopien werden automatisch wie Standardwerte behandelt.
### Hinweise
- Für 2024 bis 2026 gelten unverändert 14 € / 28 € / 14 €. Die Auslandspauschalen sind weiterhin nicht enthalten.
- Wer in den Einstellungen bewusst andere Werte eingetragen hat, behält sie für alle Jahre. Nach dem Update Home Assistant neu starten.

## [0.10.1]
### Behoben
- **Tippen auf die Benachrichtigung „Abrechnung erstellt“ öffnete in der Android-App nur „401: Unauthorized“.** Die App hängt an relative Links eigene Parameter an, wodurch der signierte Link ungültig wurde. Der Link in der Benachrichtigung ist jetzt eine vollständige Adresse (externe URL bevorzugt, sonst interne) und öffnet das PDF im Browser.
### Hinweise
- In Home Assistant sollte unter Einstellungen → System → Netzwerk eine externe oder interne URL eingetragen sein. Das Sensor-Attribut `link` bleibt ein relativer Pfad.
- Nach dem Update Home Assistant neu starten.

## [0.10.0]
### Behoben (Datenschutz)
- **PDFs sind nicht mehr öffentlich abrufbar.** Bisher lagen sie standardmäßig in `www/reisekosten` und waren damit ohne Anmeldung unter `/local/…` erreichbar. Der neue Standardordner ist `<config>/reisekosten`. Die PDFs werden nur noch über Home Assistant ausgeliefert, mit Anmeldung oder über einen signierten, befristeten Link (Handy-Benachrichtigung 7 Tage, Sensor-Attribut `link` 24 Stunden, stündlich erneuert).
### Hinweise
- Neue Abrechnungen landen im neuen Ordner, bestehende PDFs bleiben, wo sie sind, und sind weiter abrufbar. **Lösche alte PDFs unter `www/reisekosten`**, falls vorhanden, und wähle keinen Speicherort unterhalb von `www`.
- Nach dem Update Home Assistant neu starten. Wer eigene Links auf `/local/reisekosten/…` gebaut hat, nutzt jetzt das Sensor-Attribut `link`.

## [0.9.0]
### Neu
- **Tätigkeit:** In den Grunddaten wählst du Selbstständig, Angestellt oder Beides. Bei „Beides“ fragt die Integration bei jeder Reise auf dem Handy zuerst, welche Tätigkeit es war (Knöpfe „Selbstständig“, „Angestellt“, „Keine Dienstreise“).
- **Kontenrahmen SKR03/SKR04:** Die Konten der Buchungsliste (Verpflegungsmehraufwand, Fahrtkosten) werden nach Kontenrahmen und Tätigkeit automatisch gesetzt. Wer eigene Konten nutzt, wählt „Eigene Konten“ – bestehende Einstellungen bleiben dabei erhalten.
- **Arbeitsstätte (Zone):** Wege zwischen Wohnung und Arbeitsstätte gelten nicht als Dienstreise und fließen nicht in die Tagessumme ein. Dienstreisen beginnen und enden an Wohnung oder Arbeitsstätte.
- **Kilometer-Vorschlag:** Mit einem Kilometerzähler-Sensor schlägt die Integration die gefahrenen Kilometer (Differenz zwischen Abfahrt und Ankunft) bei der Kilometer-Frage vor; ein Tipp übernimmt sie.
### Hinweise
- Selbstständige ohne Arbeitszone merken keinen Unterschied: Es gelten die bisherigen Abläufe.
- Neue Felder in den Grunddaten: Tätigkeit, Arbeitsstätte, Kontenrahmen, Kilometerzähler. Nach dem Update Home Assistant neu starten.
- Bestehende Installationen behalten ihre eigenen Konten (Kontenrahmen „Eigene Konten“); neu eingerichtet startet die Integration mit SKR04.

## [0.8.3]
### Neu
- **Knopf „Keine“** bei der Frage nach gestellten Mahlzeiten (und nach Kilometern, falls aktiviert) – kein „-“ mehr eintippen.
### Behoben
- Beim Anreisetag steht jetzt die volle Zeit bis Mitternacht („18:00 Std.“ statt „17:59 Std.“). Die Beträge ändern sich nicht.

## [0.8.2]
### Verbessert
- **Mehrere Kalendertermine pro Reise:** Überschneiden sich mehrere Termine mit der Abwesenheit (z. B. vier Termine an zwei Orten in zwei Wochen), werden sie nach Beginn sortiert zusammengefasst. Bei Adressen mit Postleitzahl wird nur der Ort übernommen, doppelte Einträge erscheinen nur einmal. Beispiel: Ziel „Sinsheim, Fellbach“, Zweck „Inhouse Reha-Med Sinsheim; VPT KGG Fellbach; TRENA Fellbach“.
- Kurze Termine (unter 2 Stunden Überschneidung, z. B. ein Telefonat) werden ignoriert, sobald es einen längeren Termin gibt.

## [0.8.1]
### Behoben
- Die neuen Dashboard-Entitäten aus 0.8.0 hatten keine Namen (alle hießen wie das Gerät, z. B. „Reisekosten Martin“, mit Entity-IDs wie `text.…_2`). Die Übersetzungen waren falsch aufgebaut und sind korrigiert.
### Hinweise
- Bereits angelegte Entitäten behalten ihre alte Entity-ID und müssen einmalig umbenannt werden (Einstellungen → Entitäten); die Anzeigenamen werden nach Neustart von selbst richtig.

## [0.8.0]
### Neu
- **Korrekturkarte fürs Dashboard:** Neue Eingabe-Entitäten, mit denen Abrechnungen direkt am Dashboard korrigiert werden können: Auswahl der Abrechnung, Felder für Reise, Zweck, Mahlzeiten, Kilometer und Übernachtung, dazu Knöpfe „Abrechnung neu erzeugen“ und „Abrechnung löschen“.
- **Offene Fragen am Dashboard:** Feld „Antwort auf offene Frage“, Knöpfe „Offene Reise verwerfen“ und „Offene Frage erneut senden“.
- Fertige Beispielkarte im README.
### Hinweise
- Nach dem Update Home Assistant neu starten, damit die neuen Entitäten angelegt werden. Abrechnungen vor 0.6.0 lassen sich weiterhin nicht neu erzeugen.

## [0.7.0]
### Neu
- **Entitäten fürs Dashboard:** Neues Gerät „Reisekosten“ mit „Unterwegs“ (an/aus), „Letzte Abrechnung“ (mit Betrag, Zeitraum und Link zur PDF), „Summe Monat“, „Summe Jahr“, „Reisen dieses Jahr“ und „Offene Reisen“. Beispielkarten stehen im README.

## [0.6.1]
### Neu
- **Haftungsausschluss** im README (keine Gewähr, keine Steuerberatung, eigene Prüfung, Datenschutzhinweis) und als Hinweis im Einrichtungsdialog.

## [0.6.0]
### Neu
- **„Keine Dienstreise“:** Bei der ersten Handy-Frage gibt es einen Knopf, mit dem sich private Ausflüge verwerfen lassen (auch als Dienst `reisekosten.discard`).
- **Nur bei passendem Kalendertermin nachfragen:** Neue Option in den Grunddaten; ohne Termin im gewählten Kalender bleibt die Integration still.
- **Mehrere Abwesenheiten am selben Tag werden zusammengerechnet:** Kurze Fahrten desselben Kalendertages zählen zusammen (steuerlich maßgeblich). Hinweis dazu steht auf der Abrechnung. Ist der Tag schon abgerechnet, bringt eine weitere Abwesenheit keine zweite Pauschale.
- **Korrigieren und löschen:** Dienste `reisekosten.regenerate` (PDF mit gleicher Nummer neu erzeugen, optional mit korrigierten Angaben), `reisekosten.delete_trip` (Abrechnung, PDF und OneDrive-Kopie löschen, Zähler wird angepasst) und `reisekosten.list_trips` (Übersicht der Nummern).
### Hinweise
- Abrechnungen, die vor 0.6.0 erstellt wurden, lassen sich löschen, aber nicht neu erzeugen.

## [0.5.1]
### Neu
- Icon und Logo für die Integration (erscheint in Home Assistant) und im README.

## [0.5.0]
### Neu
- **Kalender-Vorschläge:** In den Grunddaten lassen sich ein oder mehrere Kalender wählen. Nach einer Reise wird der Termin mit der größten Überschneidung gesucht; Ziel (Ort, sonst Titel) und Zweck (Titel) werden auf dem Handy vorgeschlagen, ein Tipp auf „Übernehmen“ genügt.
- **Optionen als Menü:** *Grunddaten* (zu überwachende Person, Zone, Handy für die Rückfragen, Name, Firma, Adresse, Kalender, Speicherort, OneDrive) und *Rechtliche Vorgaben und Konten*.
### Verbessert
- Gerätewechsel (anderes Handy) und Personenwechsel sind jetzt nachträglich ohne Neueinrichtung möglich.

## [0.4.0]
### Neu
- **Speicherort als Dropdown:** Standardordner, `/media`, `/share` und deren Unterordner sowie erlaubte Ordner; eigene Pfade bleiben möglich.
- **Optionaler OneDrive-Upload** in den App-Ordner der Home-Assistant-OneDrive-Integration (Unterordner „Reisekosten“), über die vorhandene Anmeldung.
### Behoben
- Fehlende deutsche und englische Bezeichnungen in den Optionen ergänzt.

## [0.3.0]
### Neu
- **Wählbarer Speicherort** für die PDFs; Ordner außerhalb von `www` zeigen den Pfad statt eines Links in der Benachrichtigung.
- Schalter **„Kilometer abrechnen“** (aus bei Betriebsfahrzeug: keine km-Frage, keine km-Zeile).
- `reisekosten.add_trip` fragt nicht angegebene Felder per Handy-Rückfrage nach.
### Hinweise
- Die Übernachtungspauschale wird nicht berechnet; tatsächliche Hotelkosten laufen über den Beleg in der Buchhaltung.

## [0.2.0]
### Neu
- Einrichtung über die Oberfläche, automatische Erkennung über eine `person`-Entität, Rückfragen auf dem Handy, PDF-Abrechnung (Aufstellung und Buchungsliste), fortlaufende Nummern, Dienste `add_trip` und `answer`.
- Rechtliche Vorgaben einstellbar: Pauschalen, Mindestzeit, Kürzungen, Kilometersätze, Mitternachtsregel, Konten.

[0.7.0]: https://github.com/TSNr1/ha-reisekostenabrechnung/releases/tag/v0.7.0
[0.6.1]: https://github.com/TSNr1/ha-reisekostenabrechnung/releases/tag/v0.6.1
[0.6.0]: https://github.com/TSNr1/ha-reisekostenabrechnung/releases/tag/v0.6.0
[0.5.1]: https://github.com/TSNr1/ha-reisekostenabrechnung/releases/tag/v0.5.1
[0.5.0]: https://github.com/TSNr1/ha-reisekostenabrechnung/releases/tag/v0.5.0
[0.4.0]: https://github.com/TSNr1/ha-reisekostenabrechnung/releases/tag/v0.4.0
