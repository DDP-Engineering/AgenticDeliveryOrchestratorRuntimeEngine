# Tickets für die automatische Aufnahme

ADORE nimmt Tickets aus Ihrem Forge-Repository (GitHub, GitLab, Gitea oder Azure DevOps Services) auf, wenn sie die richtigen Labels tragen, und Sie können ein Ticket auch von Hand starten. Dieser Artikel behandelt Labels, Eignung und die Ticketansicht.


Tickets mit dem konfigurierten Epic-Label werden nicht übernommen oder gestartet. Starten bleibt für geeignete Tickets bei pausierter Überwachung verfügbar.

Der Start wird nach dauerhafter Aufnahme und Übernahme des Auftrags bestätigt. Der Auftrag hat danach seinen eigenen Fortschritt und Ausgang. Ein wartender oder laufender Befehl bestätigt die Aufnahme allein nicht. Der Abbruch wird erst nach dem Auftragsstopp mit gespeichertem Abbruchergebnis bestätigt. Warteschlange oder Stoppsignal bestätigen keinen Abbruch. Prüfen Sie bei unklarem Ergebnis den Auftrag vor dem Wiederholen.

Projekte erscheinen, sobald ihre Tickets vorliegen. Jede Aktion hat eine eigene Meldung.

## So funktioniert die Aufnahme {#how-pickup-works}

Jedes Projekt hat einen Status der **Überwachung**, der in der Projekttabelle und auf dem Reiter Zusammenfassung des Projekts als **Aktiv** oder **Pausiert** angezeigt wird. Solange die Überwachung Aktiv ist, prüft ADORE das Repository in regelmäßigen Abständen auf bereite Tickets (standardmäßig alle 60 Sekunden; siehe **Abfrageintervall (Sekunden)** unter [Projekteinstellungen](/help/settings)). Es nimmt zuerst das geeignete Ticket mit der höchsten Priorität (P1, dann P2, dann P3), danach mit der niedrigsten Nummer, und bearbeitet Aufträge bis zur Parallelgrenze des Projekts.

Ein Administrator kann auf dem Reiter Zusammenfassung des Projekts **Überwachung pausieren** und **Überwachung aktivieren** verwenden. Pausierte Überwachung stoppt automatische Aufnahmen; laufende Aufträge laufen weiter.

Sobald ein Ticket geeignet ist, ruft ADORE den Zielbranch ab und startet vom abgerufenen Commit. Im Modus auto prüft es dort die AEGIS-Kompatibilität oder wählt Direct, wenn AEGIS fehlt. Beim Neustart wird das Ziel vor der Bereinigung geprüft. `workflow.mode = "direct"` überspringt AEGIS. Der manuelle Start wählt den Workflow ausdrücklich. Der Agent führt Repository-Prüfungen in beiden Workflows aus; ADORE behält Freigabe und Veröffentlichung bei. Siehe [Repository-Workflows](/help/projects#workflows).

## Azure Work Items und PR-Labels {#azure-tags}

Bei Azure DevOps Services sind nur das genaue Projekt und der eigene Repository-Bereichspfad geeignet. Erlaubte Typen und Endzustände folgen den Prozesseinstellungen; Unterbereiche sind ausgeschlossen. HTML-Beschreibung und Akzeptanzkriterien werden lesbarer Text. Native Priorität ist informativ: konfigurierte Tags steuern Rangfolge und Eignung. Bereit, Halten/Ausschluss, Status, Antwort und Kandidatenfreigabe sind Work-Item-Tags. Überarbeitung ist ein separates PR-Label am Pull Request, nicht am Work Item. Der Labelhelfer prüft Zugriff und beim Anhängen verfügbare Namen, keinen Repository-Katalog. Er erstellt kein Dummy-Work-Item oder PR und erhält fremde menschliche Tags.

## Zuerst die Labels anlegen {#labels}

GitHub und Gitea lehnen einen unbekannten Labelnamen ab, sodass ein fehlendes Label Statusaktualisierungen fehlschlagen lässt. Alle folgenden Labels müssen vor dem ersten Start im Forge-Repository existieren. ADORE legt fehlende Labels beim Hinzufügen eines Projekts an (**ADORE-Labels im Repository anlegen**, in Prüfen und erstellen standardmäßig aktiviert) oder wenn Sie in Einstellungen → Repository **Fehlende Labels anlegen** drücken; vorhandene Labels werden nie geändert oder gelöscht, und ADORE zeigt, was angelegt wurde, was schon existierte und was fehlschlug (etwa wenn das Forge-Konto des Servers keine Labels anlegen darf). Die Namen sind Standardwerte; benennen Sie eines nur gemeinsam mit seiner Projekteinstellung um.

| Label | Zweck |
|---|---|
| `agent-ready` | Sie setzen es, um ein Ticket zur Aufnahme anzubieten. ADORE ersetzt es beim Start des Auftrags durch das Arbeitslabel. |
| `agent-working` | ADORE setzt es, solange es arbeitet, veröffentlicht und auf Ihre Freigabe wartet. |
| `agent-clarify` | ADORE setzt es, wenn es eine Frage gestellt hat und auf eine Antwort wartet. |
| `agent-answered` | Sie setzen es, nachdem Sie auf eine Frage geantwortet haben. |
| `agent-mr` | ADORE setzt es nach der Veröffentlichung des MR/PR, solange es auf die menschliche Prüfung wartet. |
| `agent-failed` | ADORE setzt es, wenn ein Auftrag fehlschlägt. |
| `agent-done` | ADORE setzt es, nachdem ein Mensch den MR/PR zusammengeführt hat. |
| `agent-approved` | Sie setzen es am Ticket, um die Veröffentlichung des vorgestellten Kandidaten freizugeben. |
| `agent-revise` | Ein Reviewer setzt es am MR/PR, um eine Überarbeitungsrunde anzufordern. |

ADORE entfernt bei jeder Statusaktualisierung die Lebenszyklus-Labels, die es nicht setzt, daher müssen alle existieren. Ein von Hand gesetztes Statuslabel ändert den Auftrag nicht.

## Wann ein Ticket geeignet ist {#eligible-tickets}

Ein Ticket wird nur aufgenommen, wenn jede Regel erfüllt ist. Sie werden in dieser Reihenfolge geprüft:

1. Das Ticket ist offen.
2. Es hat das Bereitschaftslabel (`agent-ready`).
3. Es hat nicht das Sperrlabel (`agent-hold`). Das Entfernen des Sperrlabels macht das Ticket wieder geeignet.
4. Es hat nicht das Ausschlusslabel (`no-agent`, Einstellung **Label zum Ausschluss von der Aufnahme**). Es hat Vorrang vor dem Bereitschaftslabel. Das Entfernen stellt die Eignung wieder her; das Setzen stoppt keinen bereits gestarteten Auftrag.
5. ADORE hat noch keinen Auftrag für das Ticket.
6. Es hat ein Prioritätslabel: `P1`, `P2` oder `P3`. **Prioritätslabel am Ticket verlangen** ist standardmäßig aktiv.
7. Ist **Akzeptanzkriterien im Ticket verlangen** aktiv, enthält die Beschreibung die Wörter acceptance criteria (beliebige Schreibweise) oder einen nicht abgehakten Aufgabenpunkt, `- [ ]`. Diese Prüfung ist standardmäßig aus.

Optionale Labels formen den Auftrag: `bug` oder `fix` ergibt eine Fehlerbehebung, `change` eine Änderung und jedes andere Ticket eine Funktion.

## Tickets prüfen und starten {#tickets-view}

**Tickets** in der Seitenleiste zeigt alle berechtigten Projekte oder eines; im Projekt gibt es einen separaten **Tickets**-Reiter. Beide lesen beim Öffnen automatisch, die globale Seite auch bei geändertem Umfang. **Tickets lesen** bleibt zur manuellen Aktualisierung. Jobs behält Suche, Filter und Seitennavigation.

Auf Nummer, Projekt, Titel, Labels oder Status klicken, um aufsteigend zu sortieren; erneutes Klicken kehrt die Richtung um. Projekt erscheint nur bei mehreren Projekten. Alle geladenen Tickets werden vor der Seiteneinteilung sortiert; die erste Seite wird geöffnet und die Sortierung bleibt nach Tickets lesen erhalten. Dieselben Bedienelemente gibt es im Tickets-Reiter des Projekts.

Die Seite liest bis zu 500 offene Tickets. Mehr als 10 Tickets werden seitenweise angezeigt: Wählen Sie 10, 25, 50 oder Alle unter **Zeilen pro Seite** und blättern Sie mit **Zurück** und **Weiter**; Seitennummer und Seitenzahl werden angezeigt. Jede Zeile zeigt die Nummer in einer schmalen Spalte neben Titel, Labels, Status und Aktionen. Der Status nennt, was ein Ticket blockiert:

| Status | Bedeutung |
|---|---|
| Startbereit | Jede Regel ist erfüllt. |
| Label ... fehlt | Das Bereitschaftslabel fehlt. |
| Angehalten oder Von ADORE ausgeschlossen | Das Sperr- oder Ausschlusslabel ist vorhanden. |
| Prioritätslabel fehlt | Kein Prioritätslabel. |
| Akzeptanzkriterien fehlen | Erforderlicher Text nicht gefunden. |
| Hat einen Auftrag oder Auftrag: ... | ADORE hat bereits einen Auftrag; der Auftragsstatus wird angezeigt. |
| Nicht offen | Das Ticket ist geschlossen. |

**Starten** reiht einen Auftrag ein; der Worker wendet weiterhin die üblichen Prüfungen an. Fehlt dem Ticket das Bereitschafts- oder ein Prioritätslabel, bittet ADORE um Bestätigung, lässt Sie eine Priorität wählen, und **Labels hinzufügen und starten** ergänzt sie zuerst im Repository. Starten ist nicht verfügbar für geschlossene, angehaltene oder ausgeschlossene Tickets, für Tickets ohne erforderliche Akzeptanzkriterien und für Tickets mit einem Auftrag. **Wiederholen** ersetzt Starten, wenn der Auftrag fehlgeschlagen ist. **Stoppen** fragt nach Bestätigung, bricht einen unvollständigen Auftrag ab und entfernt das Bereitschaftslabel, damit die Überwachung das Ticket nicht erneut aufnimmt. **Details** zeigt Beschreibung und Kommentare.

**Starten** startet manuell nur das ausgewählte Ticket, auch bei **Pausierter** **Überwachung**, und lässt die Überwachung pausiert. Kapazität, Repository-Workflow, Eignung, Conductor-Sperren und Freigaben gelten weiterhin. Fehlgeschlagene Vorgänge zeigen den konkreten Grund; prüfen Sie bei ungültigem oder unsicherem Ergebnis vor einem erneuten Versuch die Host-Protokolle.

Auf dem Desktop bleiben Starten oder Wiederholen, Stoppen und Details oder Details ausblenden in einer Zeile, rechtsbündig wie die Überschrift Aktionen. Auf schmalen Bildschirmen können die Schaltflächen umbrechen, damit sie in die Seite passen.

## Beschreibungen und Kommentare lesen {#reading-bodies}

**Details** öffnet Beschreibungen und Kommentare standardmäßig als **Gerendert** dargestelltes Markdown. Überschriften, Hervorhebungen, Code, verschachtelte Listen, schreibgeschützte Aufgabenlisten, Zitate, Tabellen und Links werden formatiert; eine leere Beschreibung behält **Keine Beschreibung.**

Mit **Inhaltsanzeige** rechts neben der Überschrift **Beschreibung**, mit Beschriftung und Auswahl in einer Zeile wählen Sie **Gerendert** oder **Markdown-Quelltext** für alle geöffneten Beschreibungen und Kommentare. Der Quelltext zeigt den exakten Text aus dem Repository, einschließlich Leerzeichen und Zeilenumbrüchen. Ihr Konto behält eine erfolgreich gespeicherte Auswahl über Projekte, Neuladen und Browser hinweg; ein anderer angemeldeter Browser liest sie beim nächsten Anmelden oder Neuladen. Schlägt das Speichern fehl, erscheint ein Fehler und der zuletzt gespeicherte Modus kehrt zurück; wählen Sie erneut, um es nochmals zu versuchen.

HTML bleibt sichtbarer Text und wird nicht ausgeführt. Nur absolute http-, https- und mailto-Links sind anklickbar und öffnen sich separat. Bilder werden nie automatisch geladen: **Bild nicht geladen** und vorhandener Alternativtext erscheinen stattdessen. Breiter Code, Quelltext und Tabellen scrollen in eigenen, per Tastatur fokussierbaren Bereichen. Aufgaben-Kontrollkästchen ändern das Ticket nicht.

## Checkliste für ein erstes Ticket {#checklist}

1. Legen Sie alle neun Labels im Forge-Repository an.
2. Für automatische Aufnahme muss die Überwachung Aktiv sein; für manuelles Starten darf sie Pausiert bleiben.
3. Schreiben Sie einen klaren Titel und eine Beschreibung mit Akzeptanzkriterien.
4. Setzen Sie ein Prioritätslabel und optional `bug`, `fix` oder `change`.
5. Setzen Sie `agent-ready` zuletzt.
6. Warten Sie auf die nächste Prüfung oder drücken Sie **Tickets lesen** und **Starten**.
7. Verfolgen Sie den Auftrag unter [Lebenszyklus eines Auftrags](/help/jobs). Begriffe stehen im [Glossar](/help/glossary).

## Workflow auswählen {#workflow-choice}

Wählen Sie in **Jobaktionen** für einen neuen Job **Verwerfen und mit AEGIS neu starten** oder **Verwerfen und ohne AEGIS neu starten** und bestätigen Sie den kurzen Browserdialog zum Verwerfen bestehender Arbeit. Fehlendes AEGIS deaktiviert diese Aktion. Tickets behält die Auswahl **Workflow** vor **Starten**. Wiederholen, Fortsetzung und Review-Korrekturen behalten den gespeicherten Workflow und dieselbe Pi-Unterhaltung.

In Tickets stehen Workflow, bei Bedarf Priorität, Labels hinzufügen und starten und Abbrechen auf breiten Bildschirmen in einer kompakten Zeile; auf kleinen Bildschirmen werden sie umgebrochen.

## Abgebrochene Jobs neu starten {#restart-cancelled}

Ein abgebrochenes Ticket bietet **Job neu starten**. Wählen Sie den Workflow in der kompakten Bestätigungszeile und bestätigen Sie eine neue Ausführung. Der alte Verlauf bleibt verfügbar; Kapazität, Zulässigkeit und Berechtigung werden weiterhin geprüft.

Unter [Abgebrochene Jobs neu starten](/help/jobs#restart-cancelled) finden Sie Verlaufnavigation und ausdrückliches Aufräumen.
