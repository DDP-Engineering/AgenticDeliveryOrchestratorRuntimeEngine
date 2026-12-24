# Projekteinstellungen

Der Reiter Einstellungen eines Projekts listet die Arbeitsregeln auf, die ADORE dafür anwendet: welche Tickets aufgenommen werden, welche Limits gelten, wie veröffentlicht wird und welcher Agent verwendet wird. Administratoren bearbeiten mehrere Einstellungen und speichern sie gemeinsam; Entwickler lesen sie.

Diese Einstellungen gehören zum gewählten Projekt. Erstellung, Einstellungen, Import und CLI verwenden dieselben Grenzen und Standardwerte: 40 Starts, 8 aktive Stunden, 500 Dateien und 50 Minuten je Versuch. Zulässig sind 60–14400 Sekunden, bei ChatGPT höchstens 3000. Das Limit für gemeldete Kosten ist standardmäßig 0 (deaktiviert); andere Jobbudgets lassen sich nicht mit 0 deaktivieren. Phasenlimits haben Vorrang. Laufende Versuche behalten ihr Zeitlimit; aktuelle Projektbudgets gelten vor dem nächsten Versuch ohne Verbrauchsrücksetzung. Rückfragen erlauben standardmäßig 10 Runden und 7 Tage. Lokale Ausführung nutzt das tatsächliche Serverkonto; Kontowahl und automatische Ablaufzeit geparkter Container sind keine Einstellungen.

## Azure-Repository und Ticketbereich {#azure-settings}

Azure DevOps Services ergänzt **Organisations-URL**, **Azure-Projekt**, **Bereichspfad der Work Items**, **Erlaubte Work-Item-Typen** und **Endzustände der Work Items** unter Repository. Exakte native Prozessnamen verwenden, einen pro Zeile. Einen eigenen exakten Unterbereich reservieren. Native Priorität ersetzt keine Prioritäts-Tags. Reviewer sind Azure-Identitäts-GUIDs. Überarbeitung nutzt PR-Labels; Aufnahme und Freigabe nutzen Work-Item-Tags. Administratoren prüfen und übernehmen Änderungen mit denselben Pause- und Leerlaufregeln; Entwickler dürfen nicht bearbeiten. Die Executor-Konfiguration bleibt separat. Nicht lesbare CI bleibt unbekannt, niemals erfolgreich.

## Wo Sie die Einstellungen finden {#where}

Öffnen Sie [Projekte](/projects), wählen Sie ein Projekt und dann den Reiter **Einstellungen**. Die Reiter sind Zusammenfassung, Einstellungen, Aufträge, Tickets, Statistiken, Verlauf und, für Administratoren, Zugriff.

Die gespeicherten Einstellungen werden alle 15 Sekunden aktualisiert, solange der Browser-Tab sichtbar ist. Bei ungespeicherten Änderungen sowie beim Speichern oder Verwerfen pausiert die Aktualisierung. Auch bei der Eingabe eines Preises oder API-Schlüssels und bei der ChatGPT-Anmeldung pausiert die Aktualisierung.

Administratoren können bearbeiten. Entwickler mit Zugriff auf das Projekt sehen **Schreibgeschützte Einstellungen**, ohne Schaltflächen zum Bearbeiten und ohne Geheimnisse oder Finanzeinstellungen. Überwachung, Laufzeit, Modell, Limits und Regeln gehören zum jeweiligen Projekt. Konten, Audit, gemeinsame ChatGPT-Anmeldung und Dienstverwaltung bleiben serverweit.

## Einstellungsgruppen {#groups}

Jede Gruppe ist beim Öffnen der Einstellungen eingeklappt, und die Zahl neben ihrem Namen gibt die Anzahl ihrer Zeilen an.

| Gruppe | Was sie steuert |
|---|---|
| Repository | Forge und Repository, Gitea-Login, **Zielbranch** (Basis neuer Aufträge und Ziel der PR/MRs), die Vorlage für den Namen des Auftrags-Branches mit optionaler Namensregel und einem Live-Beispiel sowie Anzeigename, Ressourcenname und Commit-Autor-E-Mail des Agenten. |
| Tickets | **Label für aufnahmebereite Tickets**, **Label zum Ausschluss von der Aufnahme**, die eingeklappten **Statuslabels**, wie oft ADORE die Forge prüft, ob Tickets Akzeptanzkriterien oder ein Prioritätslabel brauchen, und den Standard-Aufgabentyp. Siehe [Tickets für die automatische Aufnahme](/help/tickets#labels). |
| Implementierung | Limits je Auftrag: **Limit aktiver Aufträge**, **Maximale Executor-Starts je Auftrag**, **Zeitlimit für aktive Arbeit (Sekunden)**, **Kostenlimit je Auftrag (USD)**, **Maximale geänderte Dateien je Auftrag** und **Zeitlimit je Phasenversuch (Sekunden)**. Außerdem **Rückfragen**, **Wiederherstellung nach Fehlern** mit **Fehlerdiagnose**, **Erweiterte Zeitlimits pro Phase** und **Fortschrittscommits veröffentlichen**. |
| PR/MR und Review | **Review anfordern von**, **PR/MR-Status bei Veröffentlichung** (Entwurf oder Bereit zur Prüfung), **Menschliche Freigabe vor PR/MR verlangen** und das Freigabelabel, **Prüfung vor dem PR** für direkte Jobs, **Branch nach menschlichem Merge entfernen**, Überarbeitungsrunden und **Aktion bei fehlgeschlagenen PR/MR-CI-Prüfungen** (Automatisch reparieren, Nur benachrichtigen oder Ignorieren). |
| Statistik | **Messwerte abgeschlossener Aufträge erfassen** und **Vom Agenten gemeldete Token erfassen**. **Statistik-Datenbankdatei** wird nur zur Information angezeigt. |
| Agent und Modell | Anbieter, Modell, Authentifizierung und **KI-Verbindung testen** [Executor und Modelle](/help/executors). |
| Technische Details | Schreibgeschützte Installationswerte wie der Auftragsstatus-Ordner, der lokale Repository-Pfad und die Arbeitsordner der Aufträge. Sie werden in der `config.toml` des Projekts auf dem Server geändert, und das Ändern eines Pfads verschiebt keine vorhandenen Daten. |

## Werte und Hilfe {#values}

Jede Zeile hat ein Label, eine stets sichtbare Beschreibung sowie die Angaben **Aktiver Wert** und **ADORE-Standard**. Die Beschreibung sagt, was die Einstellung steuert, welche Einheit oder welche Werte erlaubt sind und was eine Änderung bewirkt, oder dass sie reserviert und unbenutzt ist. Es gibt keine separate Hilfeschaltfläche.

Ein Badge **Standard** bedeutet, dass die `config.toml` des Projekts den Wert nicht setzt, sodass der ADORE-Standard gilt. Beim Bearbeiten wird ein Wert nur für dieses Projekt geschrieben. Eine Zeile mit **Hier nicht änderbar** wird in der `config.toml` auf dem Server geändert. Eine Zeile mit **Nur bei pausierter Aufnahme ohne aktive Aufträge anwendbar** braucht die unten beschriebene zusätzliche Bedingung.

Wählen Sie **Auf dem Server installiert** für das von ADORE verwaltete Pi unter dem aktuellen Systemkonto. Der optionale **PATH für Projektwerkzeuge** bestimmt die Werkzeugordner. Siehe [Pi auf dem Server installieren](/help/executors#installed-executors).

## Bearbeiten {#editing}

Die Leiste **Speichern** und **Änderungen verwerfen** erscheint nur bei ungespeicherten oder wiederhergestellten Änderungen, beim Speichern oder bei einem zu behebenden Fehler. Nach erfolgreichem Speichern oder Verwerfen verschwindet sie. Einen Editor ohne Wertänderung zu öffnen zeigt die Leiste nicht.

1. Wählen Sie **Bearbeiten** neben jedem zu ändernden Wert. Sie können mehrere Einstellungen in verschiedenen Gruppen bearbeiten.
2. Verwenden Sie die einzige Schaltfläche **Speichern** oberhalb der Gruppen. Sie ist nur bei geänderten Werten und gültigen Eingaben aktiv.
3. Bei wichtigen Änderungen zeigt **Wichtige Änderungen bestätigen** das Projekt, die geänderten Werte und Auswirkungen. Wählen Sie **Änderungen speichern** oder **Weiter bearbeiten**, um ohne Speichern zurückzukehren.

Es gelten folgende Regeln:

- **Änderungen verwerfen** entfernt alle ungespeicherten Eingaben. Das Abbrechen der Bestätigung behält sie ohne einen gespeicherten Kandidaten.
- Speichern ist an die bearbeitete Konfiguration gebunden. Eine veraltete Revision sperrt das Speichern und behält die Eingaben. Verwerfen Sie Ihre Änderungen, um die gespeicherten Einstellungen vor dem Bearbeiten neu zu laden. Gleichzeitige Änderungen führen zu einem Konflikt.
- Der Server prüft die gesamte Konfiguration und speichert alles gemeinsam. Geprüfte reine Budgetänderungen erlauben auch wartende Rückfragen, ohne aktiven Conductor oder unfertigen Vorgang. Andere Einstellungen erfordern beendete Jobs. Ein Fehler behält Eingaben und vorbereitete Kandidaten.
- Identitäts- und Laufzeitänderungen erfordern zusätzlich pausierte Überwachung. Wählen Sie **Überwachung pausieren** in Übersicht und lassen Sie aktive Arbeit enden; die Pause unterbricht keinen Auftrag.
- Budgets gelten vor dem nächsten Versuch oder Fortsetzen bei erhaltenem Verbrauch und Fortschritt. Siehe [Jobbudgets](#budgets).

Ungespeicherte bearbeitbare Werte bleiben in diesem Browsertab für dasselbe Konto und Projekt beim Navigieren und Neuladen erhalten. **Änderungen verwerfen** entfernt sie; Abmelden löscht gespeicherte Entwürfe. Zugangsdaten bleiben in getrennten Editoren. Ist Browserspeicher nicht verfügbar, lassen Sie die Seite offen oder verwerfen Sie den Entwurf. Eine geänderte Serverrevision blockiert Speichern bis zum Verwerfen und Neuladen.

Speichern und Prüfen laufen getrennt von Aufträgen und langen Vorbereitungen. Erst das bestätigte Ergebnis gilt als gespeichert. Pause/Fortsetzen der Überwachung und Abbruchsignale benötigen keinen freien Auftragsplatz. Eine unverträgliche Änderung bleibt mit einem ausdrücklichen Konflikt für dieses Projekt vorbereitet; laufende Aufträge und andere Projekte behalten ihre Einstellungen.

## Original-TOML {#toml}

Neben Projekteinstellungen stehen Administratoren **Originalkonfiguration anzeigen** und **Originalkonfiguration exportieren** zur Verfügung. Die Vorschau zeigt die exakt gespeicherte TOML in einem schließbaren Dialog. Ausstehende Änderungen, separate Umgebungsdateien, externe Zugangsdaten und laufende Auftragsdaten sind ausgeschlossen. Eine einzelne TOML kann Klartextwerte enthalten und muss vertraulich behandelt werden; der vollständige Build-Export verweigert eingebettete Zugangsdaten.

Wählen Sie **Originalkonfiguration exportieren**, wählen Sie das Ziel und speichern Sie. Container-Projekte exportieren ein ZIP mit gespeicherter Konfiguration und vollständiger Image-Definition. Native Projekte speichern `config.toml`. Es gibt keinen Export-Einstellungsdialog. Ohne Zielauswahl gelten die normalen Download-Einstellungen des Browsers. Wählen Sie dieses ZIP direkt unter Projekte → Originalkonfiguration importieren, um Konfiguration und Rezepte gemeinsam mit automatischer Prüfung zu importieren.

Administratoren verwalten Quellen separat unter **Technische Details → Image-Definition**. Wählen Sie eine Dockerfile oder ZIP unter **Definitionsdatei**; sie wird automatisch geprüft. **Rezept speichern** speichert sie, **Definition ändern** ersetzt sie. Fehlende lokale Basisdefinitionen werden ebenfalls hier ergänzt. Die Standard-Executor-Basis von ADORE ist automatisch enthalten.

Definitionen werden je Image gespeichert und von Projekten mit diesem Image geteilt. Das Speichern baut kein Image, ändert keine Einstellungen und startet keine Aufträge neu. Das ZIP enthält alle deklarierten lokalen Basisquellen und eine Compose-Datei zum Bauen auf einem anderen Server. Image-Binärdateien und später vom Agenten installierte Pakete sind ausgeschlossen. Registries und Paketquellen müssen dort erreichbar sein.

Bei beschädigten Rezeptdaten nennt der Dialog, was auf dem Server für einen Neuanfang zu löschen ist. Ein Zurücksetzen des Rezeptkatalogs entfernt gespeicherte Image-Definitionen aller Projekte; Konfigurationen, Zugangsdaten und Aufträge bleiben unverändert. ADORE löscht diese Daten niemals automatisch.

## Verwaltung der Containerumgebung {#system-packages}

Administratoren aktivieren **Umgebungsverwaltung durch den Agenten erlauben** unter **Settings → Agent and model**. Die Berechtigung ist standardmäßig aus und gilt nur für Container. Pi darf mit `sudo -n` Abhängigkeiten installieren und die Umgebung einschließlich Werkzeugrechten einrichten; Projektdateien bleiben Eigentum des normalen Benutzers. Netzwerkzugriff bleibt getrennt. Nach Änderungen einen neuen Auftrag starten. Abhängigkeiten bleiben im Container, nicht im Basisimage.

Neue freigegebene Container verwenden eine gemeinsame seccomp-Richtlinie für verschachtelte Anwendungssandboxen und ohne andere Vorgabe 512 MiB gemeinsamen Speicher. Auf AppArmor-Hosts muss ein Administrator die mitgelieferte Richtlinie adore-executor auf dem Laufzeithost installieren. Anwendungssandboxen bleiben aktiv. Native Windows-Prüfungen erfordern Windows. Administrativer Zugriff umfasst eingebundene Projektdateien, nicht die Hostverwaltung.

## Jobbudgets {#budgets}

Jobdetails zeigen **Executorstarts** (zum Beispiel 9 / 20) und **Aktive Arbeit (Sekunden)** neben den aktuellen Projektgrenzen, unabhängig von Tokenstatistiken. Ab 90 % erscheint ein Hinweis; bei Erreichen soll die Grenze vor dem Fortsetzen erhöht werden. Die Startvorgabe ist 20 bei Registrierung und `adore init`.

Administratoren können **Budgets in den Projekteinstellungen anpassen** wählen, **Implementierung** öffnen, nur Budgets ändern, **Speichern** wählen und die genauen Werte bestätigen. Solche geprüften Budgetänderungen sind bei wartenden Rückfragen erlaubt, ohne aktiven Conductor oder unfertigen Vorgang. Andere Einstellungen behalten die üblichen Ruhe- und Pausenprüfungen; Entwickler haben Lesezugriff.

Budgets werden vor jedem Versuch, Fortsetzen und Wiederholen neu gelesen. Ein laufender Versuch behält sein Zeitlimit. Aktive Arbeit wird über Wiederholungen, Rückfrageantworten und Überarbeitungen summiert; Wartezeit zählt nicht. Eine Erhöhung erhält Verbrauch, Aufgabe und Fortschritt. Ein wegen Budgetüberschreitung fehlgeschlagener Job braucht danach weiterhin **Wiederholen**. Ungültige oder fehlende Konfiguration sperrt weitere Versuche bis zur Korrektur.

Sind aktuelle Grenzen nicht lesbar, bleiben Verbrauch, Nachweise und Wiederherstellung sichtbar. Grenzen zeigen — mit einem ausdrücklichen Hinweis; Standardwerte werden nicht angenommen. Vor erneutem Ausführen die Projektkonfiguration korrigieren.


**Implementierung** (`build`) nutzt `workflow.stage_timeout_overrides` oder `budgets.per_gate_timeout_seconds`. Bei AEGIS begrenzt **Validierung** (`validate`) ebenfalls die Agentensitzung. ADORE startet keine zusätzlichen Tests; der Agent wählt lokale und CI-Prüfungen gemäß den Repository-Anweisungen.


## Projektkapazität {#project-capacity}

**Limit aktiver Aufträge** unter Implementierung ist die einzige Parallelgrenze des Projekts (`polling.max_concurrent_runs`), Standard **1**. Überwachung, lokale Ausführung oder Container, Docker/Podman/WSL, Image, Vorbereitung, Agent, Modell, Budgets und Richtlinien gehören zu diesem Projekt. Ein belegtes Projekt blockiert keine Einstellungen anderer Projekte.

Ein vorgemerktes kleineres Limit hält neue Starts und Wiederaufnahmen bereits zurück, bis die Belegung darunter liegt; bereits laufende Aufträge laufen weiter; eingereihte Reservierungen warten auf einen Ausführungsplatz. Es erhöht niemals die aktive Grenze. Die sichere Anwendung wartet weiterhin auf unfertige Arbeit; gespeicherter Wert und Kandidat bleiben bis Speichern oder Änderungen verwerfen sichtbar.

Verbindungsentwürfe werden nur gültig gespeichert. Korrigieren Sie eine ungültige Adresse oder behalten Sie sie im Speicher; Zugangsdaten gelangen nie in gespeicherte Entwürfe.

## Workflow auswählen {#workflow-choice}

**Standardworkflow** unter **Implementierung** setzt `workflow.mode`: `auto` erkennt AEGIS und verweigert eine unbrauchbare Installation; `direct` überspringt AEGIS für neue Jobs. Start und Neustart überschreiben dies je Job. `workflow.default_kind` wählt nur den AEGIS-Aufgabentyp.
