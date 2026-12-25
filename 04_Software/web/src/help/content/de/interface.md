# Rundgang durch die Oberfläche

Die Oberfläche hat eine dunkle Seitenleiste zum Wechseln zwischen den Seiten und eine obere Leiste, die die aktuelle Seite nennt und häufige Aktionen anbietet. Diese Seite beschreibt die Seiten, die Schaltflächen in der Kopfzeile, die Projektzentrale und die Statuslabels.

## Navigation {#navigation}

| Seite | Was Sie dort tun |
|---|---|
| Übersicht | **Handlungsbedarf** und **Aktive Aufträge** für die Projekte sehen, auf die Sie Zugriff haben. **Details** öffnet einen Auftrag unter Aufträge. |
| [Projekte](/projects) | Eingerichtete Projekte mit Repository, Forge, Überwachungsstatus, Anzahl der Aufträge und letzter Aktivität durchsuchen. Ein Projekt öffnen, um seine Zentrale zu erreichen. Administratoren sehen außerdem **Neues Projekt registrieren** oder **Originalkonfiguration importieren**. |
| [Aufträge](/jobs) | Aufträge aller berechtigten Projekte oder eines Projekts suchen, filtern, sortieren und seitenweise lesen. |
| [Tickets](/tickets) | Offene Forge-Tickets des Bereichs automatisch lesen; manuelle Aktualisierung und Aktionen bleiben. |
| [Statistiken](/metrics) | Nutzung, Qualität und Trends für einen Berichtszeitraum lesen. Siehe [Statistiken und Kosten](/help/statistics). |
| Verwaltung | Nur für Administratoren. Sie öffnet drei Seiten: [Systemstatus](/admin/status), [Benutzer](/admin/users) und [Änderungsverlauf](/admin/audit). Siehe [Verwaltung](/help/administration). |
| [Mein Konto](/account) | Sprache und Design wählen und das Passwort ändern. |

Die Seitenleiste zeigt außerdem Ihren Namen und Ihre Rolle sowie **Abmelden**. Auf einem schmalen Bildschirm öffnet **Menü** die Navigation, und die Auswahl einer Seite schließt sie wieder.

Ein Dev sieht nur die Projekte, die ein Administrator zugewiesen hat, und hat keinen Eintrag Verwaltung. Jede Seite hat eine eigene Adresse, daher behalten Lesezeichen, Zurück, Vorwärts und Neuladen Ihre Position bei.

## Kopfzeile {#header}

Die obere Leiste zeigt den Seitentitel und diese Bedienelemente.

- **Projekt**: eine Auswahl, nur auf der Übersicht. Sie beschränkt **Handlungsbedarf** und **Aktive Aufträge** auf ein Projekt; Standard sind alle Projekte, auf die Sie Zugriff haben. Aufträge hat eine eigene Auswahl **Jobbereich**, und Statistiken hat in der Zeile des Berichtszeitraums eine Auswahl **Projekt**.
- **Aktualisieren** und **Letzte erfolgreiche Aktualisierung** stehen im Kopfbereich der Seite Benutzer.
- **Über ADORE**: die ADORE-Version und der Commit des installierten Pakets, der zwei Builds derselben Version unterscheidet. **dirty** bedeutet, dass das Paket nicht committete Änderungen enthält. Ohne Paket steht dort **Quellcode-Checkout** oder warum der Commit unbekannt ist. Außerdem: **Neuigkeiten** (Versionshinweise je Version, die neueste zuerst, gruppiert nach Neu, Verbessert und Behoben), **Lizenz** und **Hinweise zu Drittanbietern**.
- **So funktioniert ADORE**: öffnet dieses Hilfezentrum.

Aufträge und Tickets haben jeweils eine Auswahl **Jobbereich** für alle berechtigten Projekte oder ein Projekt.
## Projektzentrale {#project-hub}

Wenn Sie ein Projekt unter Projekte öffnen, sehen Sie seinen Namen und den Repository-Pfad über diesen Reitern.

| Reiter | Was er enthält |
|---|---|
| Zusammenfassung | Containertyp, Überwachung, Umgebungsprüfung, Auftragszahlen sowie kompakte Tabellen für Handlungsbedarf und aktive Aufträge. Administratoren erhalten außerdem **Überwachung pausieren** oder **Überwachung aktivieren**, **Projekt archivieren** oder **Projekt wiederherstellen**, **Host-Voraussetzungen prüfen** und **Repository-Zugang**. |
| Einstellungen | Effektive Einstellungen, gemeinsames Speichern für Administratoren und Export mit gespeicherten Executor-Image-Definitionen. Entwickler lesen ohne Geheimnisse. Siehe [Projekteinstellungen](/help/settings). |
| Aufträge | Jobs dieses Projekts mit Suche, Filtern und Seitennavigation. |
| Tickets | Offene Tickets dieses Projekts, automatisch gelesen und manuell aktualisierbar. |
| Statistiken | Derselbe Berichtszeitraum, dieselben Reiter und Exporte wie auf der Seite Statistiken, nur für dieses Projekt. |
| Verlauf | Aufgezeichnete Änderungen am Projekt und seine abgeschlossenen Aufträge. |
| Zugriff | Nur für Administratoren: den Zugriff eines Entwicklers gewähren oder entziehen. |

Pausierte Überwachung verhindert, dass neue Tickets aufgenommen werden; bereits gestartete Aufträge laufen weiter.

## Statuslabels und Badges {#statuses}

Badges tragen neben der Farbe auch ein Symbol, und Auftragslisten zeigen die aktuelle Phase neben dem Status.

| Auftragsstatus | Bedeutung |
|---|---|
| In Arbeit | ADORE steuert eine Phase. |
| Veröffentlichung | ADORE veröffentlicht den validierten Kandidaten nach der Projektregel. |
| Wartet auf Klärung | Der Agent braucht eine Antwort im Repository-Ticket. |
| Wartet auf Freigabe | Ein Mensch muss den Kandidaten in der Forge freigeben. |
| Menschliche Prüfung | Ein MR/PR-Entwurf ist offen; Menschen entscheiden über das Zusammenführen. |
| Übergabe läuft | Eine Übergabe an einen Menschen wartet auf einen sicheren Zeitpunkt. |
| Übergeben | Ein Mensch hat übernommen; die automatische Arbeit ist beendet. |
| Abgeschlossen | Der Auftrag ist beendet. Das allein zeigt nicht, dass jemand zusammengeführt hat. Kompakte Listen nennen ihn Fertig. |
| Fehlgeschlagen | Der Auftrag wurde mit erhaltenen Nachweisen gestoppt; ein berechtigter Benutzer kann ihn mit **Wiederholen** erneut anstoßen. |
| Abgebrochen | Der Auftrag wurde abgebrochen. |
| Veraltet | Der Auftrag ist als veraltet markiert; prüfen Sie sein gespeichertes Ergebnis. |

Unter Aufträge beschränkt **Status** die Liste auf **Aktive Aufträge**, **Wartend**, **Menschliche Prüfung** oder **Beendete Jobs**. Das Überwachungs-Badge eines Projekts lautet **Aktiv** oder **Pausiert**, ein archiviertes Projekt zeigt **Archiviert**. Die Umgebungsprüfung lautet **Geprüft**, **Teilweise geprüft**, **Prüfung fehlgeschlagen**, **Prüfung veraltet** oder **Ungeprüft**; Ungeprüft bedeutet, dass kein aktueller Nachweis vorliegt, nicht dass eine Prüfung fehlgeschlagen ist.

Nach **Starten**, **Wiederholen** oder **Abbrechen** meldet ein Hinweis den Befehl als eingereiht, laufend, abgeschlossen, fehlgeschlagen oder ungewiss. Prüfen Sie einen ungewissen Befehl, bevor Sie ihn erneut senden. Ein fehlgeschlagener oder ungewisser Befehl nennt außerdem den Grund, wenn die Engine einen angibt, und zeigt die letzten Zeilen der Engine.

## Automatische Aktualisierung, Sprache und Design {#preferences}

Übersicht, Projekte, Aufträge, Einstellungen, Zugriff und Verlauf eines Projekts sowie der Änderungsverlauf laden ihre Daten alle 15 Sekunden neu, solange der Browser-Tab sichtbar ist. Die Einstellungen pausieren bei ungespeicherten Änderungen sowie beim Speichern oder Verwerfen. Statistiken und Systemstatus aktualisieren sich ebenfalls automatisch. Beim Wechsel zurück zum Tab werden die Aktualisierungen fortgesetzt. Aktualisierungen desselben Bereichs behalten Inhalt und Bedienelemente. Statistiken, Aufträge und Änderungsverlauf bieten **Aktualisieren**, **Letzte erfolgreiche Aktualisierung** und **Wiederholen**. Bei einer vorübergehenden Verbindungsstörung können Informationen mit einem Veraltet-Hinweis sichtbar bleiben; sie berechtigen nicht zu aktuellen Aktionen. Erstfehler, Bereichswechsel, Zugriffsverlust und ungültige Nachweise blenden betroffene Daten aus.

Unter [Mein Konto](/account) enthält **Darstellung** die Auswahl **Sprache** (English, Français, Deutsch, Română) und **Design** (**System**, **Hell**, **Dunkel**). Jede Auswahl wird in Ihrem Konto gespeichert und folgt Ihnen in andere Browser; vor der Anmeldung merkt sich die Anmeldeseite die Auswahl im Browser. **Passwort ändern** erfordert Ihr aktuelles Passwort und ein neues mit mindestens 8 Zeichen.

Das ursprüngliche Administratorkonto sieht eine Erinnerung, bis das Anfangskennwort geändert wurde. **Passwort ändern** in der Erinnerung öffnet Mein Konto.

Geben Sie beim Ändern das neue Passwort zweimal ein. Die Schaltflächen zeigen oder verbergen jede Eingabe. Mindestens 8 Zeichen sind erforderlich.
