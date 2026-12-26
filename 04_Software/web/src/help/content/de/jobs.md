# Lebenszyklus eines Auftrags

Ein Auftrag ist die Arbeit, die ADORE für ein Ticket leistet, von der Aufnahme bis zur zusammengeführten Änderung. Dieser Artikel zeigt seine Phasen und wo Sie mitwirken. Labels und Eignung stehen unter [Tickets für die automatische Aufnahme](/help/tickets).


Bestätigen Sie **Abbrechen**. Die Bereinigung versucht Laufzeit und Arbeitsverzeichnis einschließlich unveröffentlichter Arbeit zu entfernen; Ressourcen können bleiben. Status und Nachweise bleiben. Löschen ist eine separate Aktion.

Öffnen Sie **Jobaktionen** neben der aktuellen Phase für **Wiederholen**, **Abbrechen** oder den bestätigten Neustart, soweit verfügbar. Nur für diesen Job zulässige Befehle werden angezeigt.

Der Start wird nach dauerhafter Aufnahme und Übernahme des Auftrags bestätigt. Der Auftrag hat danach seinen eigenen Fortschritt und Ausgang. Ein wartender oder laufender Befehl bestätigt die Aufnahme allein nicht. Der Abbruch wird erst nach dem Auftragsstopp mit gespeichertem Abbruchergebnis bestätigt. Warteschlange oder Stoppsignal bestätigen keinen Abbruch. Prüfen Sie bei unklarem Ergebnis den Auftrag vor dem Wiederholen.

Jedes Projekt hat eine gemeinsame Grenze für gleichzeitige Aufträge: Start, Wiederholen, Neustart und Fortsetzung. Die Überwachungspause stoppt die automatische Aufnahme und lässt den ausdrücklichen Start zu. Eine niedrigere Grenze lässt bestehende Aufträge weiterlaufen. Wartende Befehle und abgeschlossene Übergänge zur Klärungs-, Freigabe- oder Review-Wartephase nutzen keinen Executor; Initialisierung und Bereinigung behalten ihren Platz bis zur sicheren Freigabe. Warten vor der Ausführung verbraucht keine aktive Arbeitszeit.

Parallele Aufträge haben eigene Arbeitsordner, Ressourcen, Zugangsdaten und Ausgaben. Wird einer abgebrochen, laufen die anderen weiter. Gemeinsame Aktualisierungen können warten; bereite Agenten arbeiten weiter.

Projekte arbeiten unabhängig. Bei einer Grenze von zwei laufen zwei Aufträge gleichzeitig; der nächste Start wartet auf einen Platz. Das Beenden der Anwendung stoppt ihre Worker und Aufträge; unklare unterbrochene Arbeit muss vor einem ausdrücklichen Wiederholen geprüft werden.

Nach einer niedrigeren Auftragsgrenze warten aufgenommene, noch nicht gestartete Aufträge auf einen Platz gemäß der neuen Grenze. Bereits laufende Aufträge arbeiten auch oberhalb dieser Grenze weiter; die Bereinigung behält ihren Platz bis zur sicheren Freigabe. Einstellungen anderer Projekte und die Serververwaltung bleiben verfügbar.

Auf kleinen Bildschirmen stehen Ereignis und Phase über der Uhrzeit. Der nächste Schritt steht bei der erforderlichen Aktion.

## Phasen {#stages}

ADORE führt die AEGIS-Phasen nacheinander aus, jeden Versuch in einer neuen Executor-Sitzung. Executoren übertragen nie, öffnen keinen MR/PR und führen nie zusammen.

| Phase | Was geschieht |
|---|---|
| Rahmen | Der Umfang wird abgestimmt, und der Executor hält die bestehenden Anforderungen fest, die die Arbeit abdecken. |
| Spezifikation | Die Anforderung wird geschrieben. |
| Entwurf | Für nicht triviale Arbeit wird eine kurze Entwurfsnotiz geschrieben. |
| Umsetzung | Der Agent implementiert das Ticket und wählt passende Prüfungen gemäß den Repository-Anweisungen. |
| Validierung | Der Agent meldet Prüfungen gemäß den Repository-Anweisungen, einschließlich nur in CI ausführbarer Prüfungen, und schließt die AEGIS-Aufgabe. ADORE beobachtet den Abschluss ohne erneute Tests. |

Spezifikation und Entwurf können als übersprungen festgehalten werden, wenn bestehende Anforderungen die Arbeit bereits abdecken. Nach der Validierung zeigt der Auftrag die Phase **Fertig**, während er auf Freigabe wartet, veröffentlicht wird und in menschlicher Prüfung ist. AEGIS kann zu jeder früheren Phase zurückkehren, auch vom Entwurf zur Spezifikation. ADORE speichert die Phase und setzt dasselbe Jobgespräch innerhalb der bestehenden Grenzen fort. Eine fertige Aufgabe kehrt zur erneuten Prüfung zur Validierung zurück. Eine Phase erhält standardmäßig drei Fehlversuche (**Erlaubte Fehlversuche je Phase**).

## Direkte Jobs {#direct-evidence}

Liste und Jobseite zeigen **Workflow**: **AEGIS** oder **Direkt**, wie für den Job gespeichert. Ein direkter Job verwendet **Implementierung** (`build`), **Validierung** (`validate`), dann **Fertig**. Er hat weder Rahmen, Spezifikation, Entwurf noch eine AEGIS-Aufgabe. Der Verlauf zeigt nur gespeicherte Ereignisse, keine angenommenen abgeschlossenen Schritte.

**Letzter gespeicherter Versuch** zeigt den letzten gespeicherten Agentenstart. Andernfalls erscheint **Versuch nicht verfügbar**. Tests und Prüfungen meldet der Agent; ADORE führt sie nicht zusätzlich aus.

Direkte **Implementierung** nutzt `build` aus `workflow.stage_timeout_overrides`, sonst `budgets.per_gate_timeout_seconds`. **Validierung** (`validate`) speichert den Kandidaten zur Freigabe ohne separaten Testbefehl.

## KI-Review {#verification}

Ist **KI-Review** in den [Einstellungen](/help/settings#groups) eingeschaltet, bewertet eine zweite Modellsitzung jede Version, die ADORE am PR/MR veröffentlicht, so wie es ein anderer Entwickler täte. Sie vergleicht die Änderung mit dem Ticket und mit den [Antworten](#clarification), die ADORE dem Agenten übergeben hat, bei AEGIS-Jobs und direkten Jobs. Die Sitzung kann Dateien lesen und durchsuchen, aber nichts ändern oder ausführen. ADORE führt keine Repository-Tests aus.

Das KI-Review beginnt nach der Veröffentlichung, nie vor der Freigabe. Ist kein Platz frei, wartet es. ADORE schreibt das Ergebnis als einen Kommentar an den PR/MR und zeigt es auf der Jobseite.

| Urteil | Was geschieht |
|---|---|
| Bestanden | Der PR/MR bleibt offen. Eine Person entscheidet darüber. |
| Änderungen verlangt | Der Agent erhält die Befunde und korrigiert die Änderung am selben PR/MR, als eine Überarbeitungsrunde. Ein AEGIS-Job erhält dafür eine neue Aufgabe. Die neue Version braucht eine frische Freigabe, wenn Ihr Projekt sie verlangt, und wird dann erneut bewertet. |
| Nicht abgeschlossen | Es gibt kein gültiges Urteil, etwa wegen eines Zeitlimits oder eines Anbieterfehlers. Der Kommentar nennt den Grund. ADORE wiederholt das KI-Review dieser Version nicht. |

Das geht weiter, bis das KI-Review bestanden ist oder **Maximale Überarbeitungsrunden** erreicht ist. Anfragen von Personen und Pipeline-Reparaturen verbrauchen dieselben Runden. Ist keine Runde übrig oder reicht das Budget des Auftrags nicht für eine Korrektur, sagt der Kommentar das, und der Auftrag bleibt im Review.

Das Urteil ist ein Rat. Es schließt keinen PR/MR, gibt keinen frei und führt keinen zusammen, und Menschen gehen vor: `agent-revise`, ein Merge, ein geschlossener PR/MR oder ein geschlossenes Ticket und **Abbrechen** haben Vorrang vor einem wartenden oder laufenden KI-Review. Bei einem AEGIS-Job erhält die Sitzung auch die in der Aufgabe festgehaltenen Abweichungen. Eine festgehaltene Abweichung ist für sich allein kein Grund, die Änderung abzulehnen.

> Ein bestandenes Urteil ist die Meinung eines Modells und kann falsch sein. Über den Merge entscheidet weiterhin eine Person.

### Urteil auf der Jobseite {#verdict}

**Jobdetails** zeigt den Bereich **KI-Review**, sobald eine veröffentlichte Version auf ihr KI-Review wartet. Der Bereich bleibt, wenn die Option später ausgeschaltet wird. Ein Job ohne KI-Review hat keinen solchen Bereich. Der Bereich nennt den bewerteten Commit und einen dieser Zustände:

- **Wartet**: Das KI-Review beginnt, sobald ein Platz frei ist.
- **Läuft**: Ein zweites Modell vergleicht den PR/MR mit dem Ticket.
- **Bestanden** oder **Änderungen verlangt**: Zusammenfassung, Modell, Zeit und die Überarbeitungsrunden vor diesem Review. Zuerst kommen die blockierenden Befunde, dann die Hinweise, jeweils mit Datei, Zeile, Problem und erwartetem Ergebnis.
- **Nicht abgeschlossen**: der Grund, warum es kein Urteil gibt.

Nach verlangten Änderungen sagt der Bereich, ob der Agent sie korrigiert, gerade daran arbeitet oder warum es keine Korrektur gibt. Ist eine neuere Version veröffentlicht, sagt das Ergebnis einer früheren das. Befunde sind reiner Text: Links und Formatierung darin sind nicht aktiv.

### Kosten und Wahl des Modells {#verification-cost}

Jedes KI-Review ist ein weiterer Start und eine vollständige Modellsitzung. Es liest das Ticket, die Antworten, die Änderung und Dateien des Repositorys; eine große Änderung verbraucht daher mehr Token. Es zählt zu den Starts, der aktiven Zeit und den Kosten des Auftrags, und der Modellanbieter kann es berechnen. Jede Korrektur kostet so viel wie jede andere Überarbeitung.

| Verlauf des Jobs | Direkter Job | AEGIS-Job |
|---|---|---|
| Sofort bestanden | 1 weiterer Start | 1 weiterer Start |
| Eine Korrektur, dann bestanden | 3 weitere Starts | etwa 7 weitere Starts |

Eine wiederholte Sitzung, etwa nach einem Netzwerkfehler, kostet einen Start mehr.

Wählen Sie als **Modell des KI-Reviews** ein anderes Modell als das, das die Änderung umsetzt. Dasselbe Modell übersieht seine eigenen Fehler leicht ein zweites Mal.

> Prüfen Sie vor dem Einschalten **Maximale Executor-Starts je Auftrag** in den Einstellungen. Ist kein Start mehr übrig, wird das KI-Review nicht abgeschlossen.

## Klärung {#clarification}

Wenn der Executor Informationen benötigt, veröffentlicht ADORE einen Klärungskommentar mit den Fragen und setzt `agent-clarify`. Der Job wartet auf Klärung. **Frage lesen** öffnet die Frage in **Jobdetails**; die Antwortaktion führt zum gespeicherten Ort im Ticket.

Direkte Jobs sichern vor einer Rückfrage einen Prüfpunkt und veröffentlichen ihn bei aktivierter Fortschrittsveröffentlichung. Austauschdateien sind ausgeschlossen; der Job wird dadurch weder abgeschlossen noch genehmigt.

Antworten Sie mit einem normalen Kommentar am Ticket und setzen Sie dann `agent-answered`. Beides ist nötig; Kommentare von ADORE selbst zählen nicht. ADORE entfernt beide Labels und setzt die Arbeit fort. Fragen zählen nicht als Fehlversuche. **Maximale Rückfragerunden** (standardmäßig 3) begrenzt, wie oft ein Auftrag fragen darf, und **Wartezeit auf eine menschliche Antwort** (standardmäßig 72 Stunden) lässt den Auftrag bei Ablauf fehlschlagen.

Alle neuen Antworten zusammen sollten mit Zitaten und Überschriften unter 64 KiB bleiben. Wartet der Auftrag wegen zu langer Antworten, kürzen Sie diese vor Fristablauf im Ticket. Bei einem erneuten Versuch bleiben die vor dem Start gespeicherten Antworten erhalten.

## Freigabe {#approval}

Eine Prüfung ohne Änderung zählt nicht als neue Aktivität.

Details werden separat aktualisiert und bleiben bei Listenfehlern verfügbar.

Der letzte erlaubte Start kann den Auftrag abschließen. Pi erhält alle neuen Antworten.

Die menschliche Freigabe vor Veröffentlichung ist standardmäßig aktiv. Administratoren können **Menschliche Freigabe vor PR/MR verlangen** in Einstellungen ändern. Ohne diese Freigabe prüft ADORE vor Veröffentlichung Kandidat und Ziel auf Aktualität; Repository-Tests bleiben Aufgabe des Agenten.

Wenn der Agent seinen Workflow beendet, speichert ADORE den Kandidaten, entfernt das alte Freigabelabel und fordert eine neue menschliche Freigabe an. Prüfungen im Journal wurden vom Agenten gemeldet.

Prüfen Sie ihn und setzen Sie dann `agent-approved` erneut; nur ein frisches Setzen zählt. Die Freigabe ist an diesen Kandidaten und den Commit des Zielbranches gebunden. Ändert sich eines von beiden, ist die Freigabe ungültig, und ADORE integriert, validiert und fragt erneut. Dieses Warten hat keinen Timer. Die Auftragsdetails bieten **Kandidat auf der Forge prüfen**.

Ist die Option deaktiviert, prüft ADORE den validierten Kandidaten und das Ziel und veröffentlicht ohne Label. ADORE führt nie zusammen.

## Veröffentlichung und Prüfung {#review}

Nach Validierung und gegebenenfalls Freigabe überträgt ADORE den Branch und öffnet den MR/PR gegen den Zielbranch, fordert bei den Konten unter **Review anfordern von** ein Review an und setzt `agent-mr`. **PR/MR-Status bei Veröffentlichung** wählt Entwurf (Standard) oder Bereit zur Prüfung. Der Auftrag zeigt **Veröffentlichung** und dann **Menschliche Prüfung**. ADORE führt nie zusammen. Nachdem ein Mensch zusammengeführt hat, setzt ADORE `agent-done`, der Auftrag zeigt **Abgeschlossen**, und standardmäßig wird der Remote-Branch entfernt. Ein ohne Merge geschlossener MR/PR lässt den Auftrag fehlschlagen.

Um Änderungen anzufordern, setzt ein Reviewer `agent-revise` am MR/PR. ADORE entfernt das Label, startet neue Arbeit auf demselben Branch (eine neue Aufgabe bei AEGIS) und wiederholt Validierung und frische Freigabe, bevor es überträgt. **Maximale Überarbeitungsrunden** (standardmäßig 5) begrenzt das. Nach der letzten Runde, oder wenn das Budget des Auftrags für Starts, Zeit oder Kosten nicht für eine Überarbeitung reicht, beantwortet ADORE das Label mit einem Kommentar und entfernt es, und der Auftrag bleibt im Review. Erhöhen Sie das im Kommentar genannte Limit und setzen Sie das Label erneut, um fortzufahren.

Lehnt die Forge einen Kommentar ab, auf den der Auftrag wartet, steht das oben auf der Auftragsseite, mit Zeit und Grund. ADORE versucht es bei jeder Prüfung erneut.

Schlagen CI-Prüfungen am MR/PR fehl, entscheidet **Aktion bei fehlgeschlagenen PR/MR-CI-Prüfungen**: Automatisch reparieren (Standard) startet eine Überarbeitung, Nur benachrichtigen postet einen Kommentar, und Ignorieren überspringt den CI-Status. Automatische Reparaturen, Anfragen von Personen und Korrekturen nach einem [KI-Review](#verification) teilen sich das Überarbeitungsbudget. Ist es aufgebraucht oder reicht das Budget des Auftrags nicht für eine Reparatur, postet ADORE einen Hinweis, und der Auftrag bleibt in der Prüfung. Schlägt die Pipeline fehl und verlangt das KI-Review für dieselbe Version Änderungen, behandelt eine Überarbeitung beides.

Eine Überarbeitung kann ohne Änderung enden, zum Beispiel wenn der Agent feststellt, dass eine Anforderung schon erfüllt ist. Dann erscheinen keine neuen Commits, und ADORE sagt das in einem Kommentar am MR/PR. Er zeigt, was der Agent berichtet hat, und sagt, ob Befunde des letzten KI-Reviews offen sind und wie Sie eine weitere Runde bekommen. Die Version durchläuft das KI-Review nicht noch einmal, und ein Mensch entscheidet. Ein AEGIS-Auftrag speichert seine Aufgabendatei meist als Commit; eine solche Version ist neu und durchläuft das KI-Review erneut. Schlägt die Pipeline einer unveränderten Version weiter oder erneut fehl, startet die automatische Reparatur keine weitere Runde für sie; ein Kommentar sagt das.

## Fehler und Wiederherstellung {#failures}

Schlägt eine Phase fehl, hält ADORE einen Störungskommentar am Ticket aktuell, mit Phase, Versuch, Fehlercode, Nachweisen und nächster Aktion; hat der Agent beendet, ohne die Phase voranzubringen, zeigen die Nachweise auch seine letzten Fehlerausgabezeilen. Nach dem letzten Versuch postet es einen abschließenden Kommentar, setzt `agent-failed`, stoppt den Container, behält den Worktree und gibt den Platz frei. Weitere Ursachen sind eine abgelaufene Antwortzeit, ein gelöschtes Quellticket und ein überschrittenes Limit wie Kosten oder geänderte Dateien. Das Schließen des Quelltickets, während ein Auftrag wartet, bricht ihn ab.

Unter Aufträge zeigt ein fehlgeschlagener Auftrag **Fehlgeschlagen**, und seine Details erklären, dass Wiederherstellungsnachweise erhalten bleiben. **Wiederholen** bittet den Worker, den Auftrag wiederherzustellen; es umgeht weder Validierung noch erforderliche Freigabe. In der Ticketansicht ersetzt Wiederholen das Starten. Das Entfernen von `agent-failed` löst keine Wiederholung aus. **Abbrechen** erscheint bei unbeendeten Aufträgen und bittet den Worker, zu stoppen und aufzuräumen. Beendete Aufträge können nicht abgebrochen werden. Administratoren und zugewiesene Entwickler können beides nutzen. Ein eingereihter Befehl zeigt seinen Fortschritt, etwa Befehl eingereiht oder Befehl abgeschlossen. Ein fehlgeschlagener oder ungewisser Befehl nennt außerdem den Grund, wenn die Engine einen angibt, und zeigt die letzten Zeilen der Engine.

Bei lokalen Aufträgen prüft **Wiederholen** den installierten Executor erneut und akzeptiert ein aktualisiertes Programm oder eine geänderte geerbte Umgebung auf demselben Computer und Konto. Aufgabe, Worktree, Branch, Verlauf und kumulative Grenzen bleiben erhalten. Die automatische Überwachung tut dies nicht. Geänderte Ausführungseinstellungen oder beschädigte Wiederherstellungsnachweise müssen korrigiert werden. Scheitert der Neustart, zeigt der Vorgang den gespeicherten Grund: fehlendes Programm, ungültige Version, Befehlsfehler oder Zeitüberschreitung. Diese Versionsprüfung sendet keine Modellanfrage; verwenden Sie dafür **KI-Verbindung testen**.

Überschreitet ein Container-Befehl sein Zeitlimit, stoppt ADORE den Container vor dem nächsten Befehl. Der nächste zulässige Versuch startet denselben Container mit installierten Abhängigkeiten und Dateien; der Netzwerkzugriff bleibt unverändert. Lässt sich sicheres Stoppen oder Starten nicht bestätigen, schlägt der Auftrag fehl und bewahrt Nachweise zur Prüfung vor **Wiederholen**. Eine fehlgeschlagene Vorbereitung benötigt weiterhin ihre ausdrückliche Wiederherstellung.

Container-Jobs behalten das beim Start gewählte Image und die Ressource, auch ohne Vorbereitung. Wird die Ressource ersetzt, starten Sie einen neuen Job. Die Vorbereitung bleibt optional.

### Fehlerdiagnose {#diagnosis}

Ein Modell kann erklären, warum ein Auftrag fehlgeschlagen ist: eine Kategorie, die wahrscheinliche Ursache, die Belege dafür und vorgeschlagene nächste Schritte. Die Erklärung steht unter dem Ergebnis im Tab **Jobdetails** und ist mit **Vom Modell vorgeschlagen** gekennzeichnet.

Ist **Fehlerdiagnose** in den [Einstellungen](/help/settings#groups) eingeschaltet, startet ADORE nach jedem neuen Fehler eine Diagnose, sobald der Fehler im Ticket gemeldet ist. Sie nimmt anderen Aufträgen keinen Platz weg, und je Projekt läuft nur eine zur gleichen Zeit. Von selbst startet ADORE keine bei einem abgebrochenen Auftrag, einem Auftrag, der vor der Übernahme des Tickets fehlschlug, einem geschlossenen oder gelöschten Ticket oder Merge Request sowie bei einer Anmeldung, einem Schlüssel oder einem Nutzungslimit, die der Anbieter abgelehnt hat. Fehler aus der Zeit vor dem Einschalten bleiben ebenfalls unberührt.

**Erneut diagnostizieren** startet eine weitere, auch für einen älteren Fehler, bei dem der Auftrag noch steht. Alle, die **Wiederholen** nutzen dürfen, können sie starten.

ADORE sendet dem Modellanbieter des Projekts den Fehlercode und den Fehlerverlauf, die letzten Journalereignisse, die letzte Nachricht und den letzten Werkzeugfehler des Agenten, die genutzten Limits und die Namen geänderter Dateien, höchstens 64 KiB. Bekannte Zugangsdaten und erkennbare Geheimnisse werden vorher entfernt. Repository, Dateiinhalte und die Beschreibung des Tickets werden nicht beigefügt. Der Titel des Tickets und Fragen des Agenten können in den Journalereignissen stehen, und die letzte Nachricht oder der letzte Werkzeugfehler des Agenten kann den Rest zitieren. Der Anbieter kann jede Sitzung berechnen.

Der Auftrag ändert sich nicht: **Wiederholen** funktioniert während einer Diagnose, und ihre Zeit und Token zählen nicht zu den Limits des Auftrags. Nach **Wiederholen** sagt ein älteres Ergebnis, dass es zu einem früheren Fehler gehört.

> Die Erklärung ist ein Vorschlag eines Modells und kann falsch sein. Prüfen Sie sie, bevor Sie handeln; ADORE führt einen vorgeschlagenen Schritt nie aus.

Es antwortet das Modell des Projekts, sofern in den [Einstellungen](/help/settings#groups) kein anderes festgelegt ist: Schalten Sie **Fehlerdiagnose** unter **Wiederherstellung nach Fehlern** ein, um Modell, Denkaufwand und Zeitlimit zu sehen.

In einem Projekt, das nur die Schleife der Befehlszeile ausführt, startet nichts von selbst. Dort startet ein Administrator eine Diagnose auf dem ADORE-Server mit `adore --profile NAME diagnose RUN_ID`, auch bei ausgeschalteter Einstellung. Diese Seite zeigt das Ergebnis.

## Verwerfen und neu starten {#restart}

Bei einem fehlgeschlagenen Auftrag löscht **Verwerfen und mit AEGIS neu starten** oder **Verwerfen und ohne AEGIS neu starten** den gespeicherten Zustand, die Arbeitskopie samt unveröffentlichter Arbeit und den unveränderten eigenen Remote-Branch. Lesen und bestätigen Sie die Warnung. ADORE prüft die Eigentümerschaft vor der Bereinigung und startet dasselbe offene Ticket mit aktuellen Einstellungen erst nach erfolgreicher Bereinigung. Eine pausierte Überwachung bleibt pausiert. Administratoren und zugewiesene Entwickler dürfen diese Aktion nutzen.

Wiederholen behebt keine geänderte Ausführungsart oder feste Einstellungen; die Jobdetails erklären dies und bieten die bestätigte Aktion an. Stellen Sie gespeicherte Einstellungen wieder her, um Arbeit zu behalten. Wiederholen kann veränderliche native Umgebungswerte weiterhin neu prüfen, auch Prozessorvariablen nach einer VM-Größenänderung.

Fremde Ressourcen, andere Rechner oder Konten, beschädigte Eigentumsnachweise und geänderte Remote-Branches blockieren die Wiederherstellung. Eine Teilbereinigung behält restliche Nachweise ohne neuen Auftrag. Bei Änderungen nach der Bestätigung aktualisieren und prüfen Sie die Details erneut. Eine CLI-Sperre kann dem Web-Worker gehören: Überwachung in der Projektübersicht pausieren und das Ende des begrenzten Auftrags abwarten. Keine aktive Sperrdatei löschen.

Hat ein früher gelöschter Auftrag einen Branch ohne gespeicherten Checkpoint hinterlassen, behält ADORE ihn und nutzt eine neue Generation. Ein geänderter bekannter Checkpoint blockiert weiterhin die Wiederherstellung. Höchstens drei alternative Namen werden geprüft; die Repository-Regeln müssen einen freien Namen erlauben. Andernfalls stoppt die Wiederherstellung vor der Bereinigung. Das Ergebnis nennt einen behaltenen alten Branch.

## Aufträge verfolgen {#following-jobs}

Automatische Abfragen behalten Zeilen, Verbrauch, Tabellensteuerung und offene Jobdetails. **Aktualisieren** nutzt dieselbe Hintergrundabfrage; **Letzte erfolgreiche Aktualisierung** zeigt ihren Abschluss. Bei einer vorübergehenden Verbindungsstörung der Liste oder des Verbrauchs kann der vorherige Stand mit Veraltet-Hinweis und **Wiederholen** bleiben. Ungültige Jobnachweise oder abgelaufene Seitenstände verlangen weiterhin Wiederherstellung oder Neuladen der ersten Seite; veraltete Informationen berechtigen nicht zu Jobaktionen.

**Jobs** in der Seitenleiste oder den separaten **Jobs**-Reiter des Projekts verwenden. Die Tabelle enthält diese Spalten:

| Spalte | Inhalt |
|---|---|
| Ticket | Nummer und Titel; öffnet die Auftragsdetails. |
| Projekt | Das zugehörige Projekt. |
| Status | Der Zustand, der gespeicherte Workflow, die aktuelle Phase und ein Link zum Ticket oder MR/PR, wenn ein Mensch handeln muss. |
| Letzte Aktivität | Zeitpunkt des letzten gespeicherten Ereignisses. |
| Verbrauch | Vom Auftrag verbrauchte Token. |

Klicken Sie auf eine Spaltenüberschrift, um zu sortieren. **Jobs suchen** findet Titel, Nummern, Projekte, Auftrags-IDs, Status, Phase oder Ergebnis. Der Filter **Status** bietet Aktive Aufträge, Wartend, Menschliche Prüfung und Beendete Jobs. Die Seite aktualisiert sich selbst, solange sie sichtbar ist.

Die Detailansicht ersetzt ihre Ursprungsliste. **Aktivität**, **Agentensitzungen** und **Jobdetails** stehen über dem Titel, **Ticket anzeigen** und **Schließen** rechts. Status, Phase und Workflow folgen dem Titel. Budgets und Verbrauch stehen rechts. Erforderliche Frage-, Freigabe- und Reviewaktionen bleiben sichtbar. **Schließen** stellt Ansicht, Umfang, Suche, Filter und Seitenauswahl wieder her.

**Aktivität** ist eine paginierte Tabelle mit Zeit, Aktivität, Phase und Sitzung. 10, 25, 50 oder Alle Zeilen wählen und Zurück/Weiter verwenden. **Unterhaltung öffnen** führt zur genauen Sitzung, wenn Phase und Versuch einen aufgezeichneten Start eindeutig bestimmen; andere Ereignisse haben keinen Link. Die Rückkehr erhält die Seite. Budgets und Verbrauch stehen rechts, auf schmalen Bildschirmen darunter.

## Verlauf der Agentensitzungen {#agent-sessions}

**Agentensitzungen** öffnet die aktuelle oder zuletzt abgeschlossene Sitzung. Die Unterhaltung zeigt die ursprüngliche Anweisung, Agentenantworten, Benutzernachrichten sowie ausklappbare Werkzeugaufrufe und Ergebnisse. Antworten verwenden lesbares Markdown. Nachrichten erscheinen direkt mit einer Autorenzeile; Überlegungen und Werkzeuge lassen sich aufklappen. Der Verbrauch bleibt rechts.

Pi behält ein Implementierungsgespräch für den Job über Phasen, Fortsetzungen und Korrekturen hinweg. Prozesse können an Kontrollpunkten neu starten; das Gespräch wird mit Kontext und automatischer Komprimierung durch Pi fortgesetzt. Die Auswahl zeigt weiterhin gespeicherte Versuche mit jeweils neuer Aktivität und Nutzung. Unabhängige Prüfungen verwenden getrennte Kontexte, wenn die Prüfrichtlinie des Repositorys dies verlangt. Auch eine Sitzung des [KI-Reviews](#verification) ist getrennt. Die Auswahl nennt sie **KI-Review**, während sie läuft und nach ihrem Ende, und zeigt ihren Text ohne Formatierung.

Sitzung, Auswahl und Live-Aktivität stehen in einer Zeile direkt über der Unterhaltung und nutzen deren Breite. Die Unterhaltung nutzt die verfügbare Bildschirmhöhe und scrollt bei neuen Nachrichten intern. Die Sendeschaltflächen stehen auf breiten Bildschirmen rechts neben dem Textfeld, auf schmalen darunter.

Der Verlauf lädt schrittweise, ohne gespeicherten Nachrichtentext zu kürzen. Neue Nachrichten werden nur am unteren Ende automatisch verfolgt; **Neue Nachrichten** führt dorthin zurück. Die Sitzungsauswahl erhält frühere Versuche, **Aktuelle Sitzung** führt zur laufenden Arbeit.

Neue Starts speichern ausgehende Anweisungen und Nachrichtenzeiten ausdrücklich. Frühere Sitzungen zeigen nur vorhandene Aufzeichnungen. Zugriffsrechte für Administratoren und zugewiesene Entwickler bleiben unverändert; strukturierte Kosten bleiben Administratoren vorbehalten.

**Maximieren** nutzt die ganze Seite für die Sitzung. **Wiederherstellen** oder Escape kehrt zur normalen Ansicht zurück. Gewählte Sitzung, Nachrichten und Entwurf bleiben erhalten.

### Anweisungen senden {#instructions}

Eine **Nachricht an den Agenten** unten in der aktuellen Unterhaltung eingeben. **Jetzt senden** übergibt sie an der nächsten sicheren Agentengrenze; **Nachricht einreihen** wartet auf den Abschluss der aktuellen Arbeit. Zwischen Sitzungen bleibt Einreihen während der Bearbeitung verfügbar. Historische Unterhaltungen sind schreibgeschützt.

Die Nachricht erscheint mit **Wartend**, **Vom Agenten empfangen** oder einem Fehlerstatus. Empfangen bestätigt den Empfang, nicht die erledigte Arbeit. Eingabefehler werden beim Senden erklärt: 1–4000 Zeichen ohne NUL, höchstens 256 gespeicherte Anweisungen pro Job.

Unbestätigte Anweisungen bleiben für eine spätere Sitzung eingereiht. Bestätigter Empfang wird im Job gespeichert und im Ticket veröffentlicht; vorübergehende Kommentarfehler werden unabhängig erneut versucht.

Ein KI-Review erhält keine Nachrichten. Während es läuft, ist der Job im Review, und die Seite bietet kein Nachrichtenfeld. Um Änderungen zu verlangen, kommentieren Sie den PR/MR und setzen Sie `agent-revise`. Eine Nachricht, die beim Ende der Arbeit des Agenten noch **Wartend** war, bleibt es, und die Unterhaltung sagt, dass keine Sitzung sie erhalten hat.

## Jobbudgets {#budgets}

Jobdetails zeigen **Executorstarts** (zum Beispiel 9 / 20) und **Aktive Arbeit (Sekunden)** neben den aktuellen Projektgrenzen, unabhängig von Tokenstatistiken. Ab 90 % erscheint ein Hinweis; bei Erreichen soll die Grenze vor dem Fortsetzen erhöht werden. Die Startvorgabe ist 20 bei Registrierung und `adore init`.

Administratoren können **Budgets in den Projekteinstellungen anpassen** wählen, **Implementierung** öffnen, nur Budgets ändern, **Speichern** wählen und die genauen Werte bestätigen. Solche geprüften Budgetänderungen sind bei wartenden Rückfragen erlaubt, ohne aktiven Conductor oder unfertigen Vorgang. Andere Einstellungen behalten die üblichen Ruhe- und Pausenprüfungen; Entwickler haben Lesezugriff.

Budgets werden vor jedem Versuch, Fortsetzen und Wiederholen neu gelesen. Ein laufender Versuch behält sein Zeitlimit. Aktive Arbeit wird über Wiederholungen, Rückfrageantworten und Überarbeitungen summiert; Wartezeit zählt nicht. Eine Erhöhung erhält Verbrauch, Aufgabe und Fortschritt. Ein wegen Budgetüberschreitung fehlgeschlagener Job braucht danach weiterhin **Wiederholen**. Ungültige oder fehlende Konfiguration sperrt weitere Versuche bis zur Korrektur.

Sind aktuelle Grenzen nicht lesbar, bleiben Verbrauch, Nachweise und Wiederherstellung sichtbar. Grenzen zeigen — mit einem ausdrücklichen Hinweis; Standardwerte werden nicht angenommen. Vor erneutem Ausführen die Projektkonfiguration korrigieren.

## Jobdetails und Diagnose {#operational-evidence}

**Jobdetails** zeigt das gespeicherte Ergebnis einmal, den aufgezeichneten **Branch**, den **Letzten veröffentlichten Commit**, falls vorhanden, den MR/PR-Link und Reviewrunden getrennt. Ein fehlender Branch wird als **Nicht aufgezeichnet** angezeigt. Der veröffentlichte Commit ist der letzte verifizierte, gepushte Kontrollpunkt, kein Kandidatenfingerabdruck.

Bei Klärungsbedarf öffnet **Frage lesen** diesen Reiter. Die Frage verwendet lesbares Markdown; unsichere Links bleiben inaktiv und Bilder laden nicht automatisch. Antwort-, Freigabe- und Reviewaktionen bleiben bei Bedarf neben dem Status sichtbar. Die Originalfrage steht unter **Diagnose**.

**Diagnose** ist zunächst eingeklappt. Dort stehen interne Projekt-/Jobkennungen, **Fehlversuche in der aktuellen Phase**, direkte Versuche oder Vorbereitungsergebnisse sowie die letzte Executorausgabe. Reviewrunden bleiben von aktuellen Phasenfehlern getrennt.

**Nicht verfügbare Daten** nennt Ticket, Aktivitätsverlauf, Titel oder Aktivitätszeit nur bei fehlenden Quellen. Dies beschreibt verfügbare Nachweise, keinen Tokenverbrauch. Der Verbrauch bleibt rechts.

Die letzte Executorausgabe zeigt normalisiertes operatives stdout/stderr mit Zeit, Versuch, Phase und Exitcode. Private Inhalte bleiben verborgen; höchstens 500 Einträge innerhalb 64 KiB je Stream werden behalten. Fehlende oder beschädigte Nachweise werden gemeldet; geänderte Nachweise bieten Erneut versuchen.

**Aktivität** ist die einzige Ereignistabelle. Veröffentlichter Code ist über den MR/PR-Link erreichbar. Die Details verwenden gespeicherte Nachweise, erstellen keine Dateien und starten keinen Executor.

## Projektkapazität {#project-capacity}

**Zusammenfassung** zeigt die Grenze paralleler Jobs, freie Plätze und wartende Jobs neben den Betriebsdaten. Jobs und Tickets sind separate Projektreiter ohne Kapazitätsunterreiter. Die globale Jobs-Seite behält ihre Kapazitätstabelle mit Projektgrenzen, freien Plätzen, Warteschlange, Überwachung und Seitennavigation.

Die Warteschlange zählt eingereichte Anfragen und aufgenommene Aufträge vor ihrem Start, keine nicht angeforderten Tickets. Ein volles Projekt blockiert keine anderen. Einstellungen zeigt weiterhin **Ihre letzten Vorgänge** und gespeicherte Ergebnisse; Eingereiht und In Bearbeitung bedeuten nicht Bestätigt.

Ein vorgemerktes kleineres Limit hält neue Starts und Wiederaufnahmen bereits zurück, bis die Belegung darunter liegt; bereits laufende Aufträge laufen weiter; eingereihte Reservierungen warten auf einen Ausführungsplatz. Es erhöht niemals die aktive Grenze. Die sichere Anwendung wartet weiterhin auf unfertige Arbeit; gespeicherter Wert und Kandidat bleiben bis Speichern oder Änderungen verwerfen sichtbar.

## Workflow auswählen {#workflow-choice}

Wählen Sie in **Jobaktionen** für einen neuen Job **Verwerfen und mit AEGIS neu starten** oder **Verwerfen und ohne AEGIS neu starten** und bestätigen Sie den kurzen Browserdialog zum Verwerfen bestehender Arbeit. Fehlendes AEGIS deaktiviert diese Aktion. Tickets behält die Auswahl **Workflow** vor **Starten**. Wiederholen, Fortsetzung und Review-Korrekturen behalten den gespeicherten Workflow und dieselbe Pi-Unterhaltung.

## Abgebrochene Jobs neu starten {#restart-cancelled}

Wählen Sie für den letzten abgebrochenen Job **Job neu starten** unter Tickets, wählen Sie den Workflow und bestätigen Sie, oder wählen Sie **Job mit AEGIS neu starten** / **Job ohne AEGIS neu starten** in den Jobaktionen. ADORE verwendet aktuelle Projekteinstellungen und die normalen Zulassungsprüfungen; pausierte Überwachung bleibt pausiert.

Die neue Ausführung erhält eigene Identität, Arbeitsressourcen, Unterhaltung und Budgets. Der abgebrochene Job mit Aktivitäten, gespeicherten Sitzungen und Ergebnis bleibt lesbar. **Vorheriger Job** und **Neuer Job** verbinden die Ausführungen; ein bereits neu gestarteter älterer Job erzeugt kein Duplikat. Nach dauerhafter Zulassung öffnet die Bestätigung den neuen Job.

Wenn der Neustart nicht bestätigt wird, aktualisieren Sie Jobs oder Tickets und suchen Sie vor einem erneuten Versuch nach dem neuen Job. Fehlende Bestätigung bedeutet weder fehlgeschlagene Bereinigung noch einen fehlenden neuen Job. Ein abgelehnter Neustart wird gesondert gemeldet.

Der Verlauf läuft nicht automatisch ab. Betreiber können eine ausgewählte alte Ausführung mit `adore delete RUN_ID --force` löschen. Audit-Aufbewahrung entfernt keinen Jobverlauf.

Retry, Rückfragen und Review behalten die gespeicherten Ausführungseinstellungen und die Pi-Unterhaltung des Jobs. Änderungen am Projektimage, Modell oder Netzwerk gelten für neue Jobs. Ressourcenprüfung, aktuelle Freigaberegeln und Joblimits bleiben gültig. Nach einem Timeout zählen erhaltene Änderungen auch dann, wenn der nächste Versuch nur das Ergebnis prüft und zusammenfasst.
