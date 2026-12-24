# Setările proiectului

Fila Setări a unui proiect listează regulile de lucru pe care ADORE le aplică: ce tichete preia, limitele, cum publică și ce agent folosește. Administratorii modifică mai multe setări și le salvează împreună; dezvoltatorii le citesc.

Aceste setări aparțin proiectului selectat. Crearea, Setările, importurile și CLI folosesc aceleași limite și valori implicite: 40 de lansări, 8 ore active, 500 de fișiere și 50 de minute per tentativă. Intervalul tentativei este 60–14400 secunde, plafonat la 3000 pentru ChatGPT. Plafonul costului raportat este implicit 0 (dezactivat); celelalte bugete nu se dezactivează cu 0. Limitele pe etape au prioritate. Tentativele pornite își păstrează timeoutul; bugetele curente se aplică înainte de următoarea fără resetarea consumului. Clarificările au implicit 10 runde și 7 zile. Execuția locală folosește contul real al serverului; nu există selector de cont sau TTL configurabil pentru containerele parcate.

## Repository Azure și scope tichete {#azure-settings}

Azure DevOps Services adaugă **URL organizație**, **Proiect Azure**, **Area Path pentru Work Items**, **Tipuri Work Item permise** și **Stări terminale Work Item** în Repository. Folosește nume native exacte ale procesului, unul pe linie. Rezervă repository-ului o subarie exactă, distinctă. Prioritatea nativă nu înlocuiește tags de prioritate. Reviewerii sunt GUID-uri de identitate Azure. Revizia folosește labels pe PR; preluarea și aprobarea folosesc tags pe Work Items. Administratorii previzualizează și aplică folosind aceleași reguli de pauză și lipsă a lucrărilor active; dezvoltatorii nu editează. Executor Configuration rămâne separat. CI ilizibil rămâne necunoscut, niciodată succes.

## Unde găsiți Setările {#where}

Deschideți [Proiecte](/projects), alegeți un proiect și selectați fila **Setări**. Filele sunt Rezumat, Setări, Lucrări, Tichete, Statistici, Istoric și, pentru administratori, Acces.

Setările salvate se actualizează la fiecare 15 secunde cât timp fila browserului este vizibilă. Actualizarea se oprește dacă aveți setări nesalvate sau dacă salvarea ori renunțarea la modificări este în curs. Actualizarea se oprește și când introduceți un tarif sau o cheie API ori când vă conectați la ChatGPT.

Administratorii pot edita. Dezvoltatorii cu acces la proiect văd **Setări doar pentru citire**, fără butoane Modifică și fără secrete sau setări financiare. Monitorizarea, mediul de execuție, modelul, limitele și politicile aparțin fiecărui proiect. Conturile, auditul, autentificarea ChatGPT comună și administrarea serviciului rămân globale.

## Grupuri de setări {#groups}

Fiecare grup este închis când deschideți Setări, iar numărul de lângă numele lui numără rândurile sale.

| Grup | Ce controlează |
|---|---|
| Repository | Forge-ul și repository-ul, login-ul Gitea, **Ramura de integrare** (baza lucrărilor noi și destinația PR/MR-urilor), șablonul numelui ramurii lucrării, cu o regulă opțională de denumire și un exemplu în timp real, precum și numele afișat al agentului, numele resursei și e-mailul autorului commit-urilor. |
| Tichete | **Eticheta pentru preluare**, **Eticheta de excludere de la preluare**, **Etichete de stare** (pliate), cât de des verifică ADORE forge-ul, dacă tichetele cer criterii de acceptare sau o etichetă de prioritate și tipul implicit de sarcină. Vezi [Tichete pentru preluare automată](/help/tickets#labels). |
| Implementare | Limite per lucrare: **Limita lucrărilor active**, **Numărul maxim de lansări ale executorului per lucrare**, **Limita timpului de lucru activ (secunde)**, **Plafonul costului lucrării (USD)**, **Numărul maxim de fișiere modificate per lucrare** și **Limita timpului pentru o încercare de etapă (secunde)**. Conține și **Clarificări**, **Recuperare după erori** cu **Diagnosticarea eșecurilor**, **Limite avansate de timp pe etapă** și **Publică commituri de progres**. |
| PR/MR și review | **Solicită review de la**, **Starea PR/MR la publicare** (Draft sau Pregătit pentru review), **Cere aprobare umană înainte de PR/MR** și eticheta de aprobare, **Verificare înainte de PR** pentru lucrările directe, **Șterge ramura după integrarea făcută de o persoană**, rundele de revizie și **Acțiune când verificările CI ale PR/MR eșuează** (Reparare automată, Doar notificare sau Ignoră). |
| Statistici | **Înregistrează măsurătorile lucrărilor finalizate** și **Înregistrează tokenurile raportate de agent**. **Fișierul bazei de date pentru statistici** este afișat doar cu titlu informativ. |
| Agent și model | Furnizorul, modelul, autentificarea și **Testează conexiunea AI** [Executori și modele](/help/executors). |
| Detalii tehnice | Valori de instalare doar pentru citire, precum dosarul de stare al lucrărilor, calea repository-ului local și folderele de lucru ale lucrărilor. Se modifică în `config.toml` al proiectului, pe server, iar schimbarea unei căi nu mută datele existente. |

## Valori și ajutor {#values}

Fiecare rând are o etichetă, o descriere mereu vizibilă, o **Valoare activă** și o **Valoarea implicită ADORE**. Descrierea spune ce controlează setarea, unitatea sau valorile permise și ce efect are modificarea, sau că este rezervată și nefolosită. Nu există un buton de ajutor separat.

O insignă **Implicit** înseamnă că `config.toml` al proiectului nu setează valoarea, deci se aplică valoarea implicită ADORE. Modificarea ei scrie o valoare doar pentru acest proiect. Un rând marcat **Nu se poate modifica aici** se modifică în `config.toml` pe server. Un rând marcat **Se aplică doar cu preluarea în pauză și fără lucrări active** are nevoie de condiția suplimentară descrisă mai jos.

Alegeți **Instalat pe server** pentru Pi administrat de ADORE sub contul curent al sistemului. **PATH pentru uneltele proiectului** selectează opțional directoarele cu unelte. Vedeți [Instalarea Pi pe server](/help/executors#installed-executors).

## Editare {#editing}

Bara **Salvează** și **Renunță la modificări** apare doar pentru modificări nesalvate sau recuperate, în timpul salvării ori când o eroare cere recuperare. Dispare după salvare sau renunțare reușită. Deschiderea unui editor fără schimbarea valorii nu afișează bara.

1. Alege **Editează** lângă fiecare valoare de modificat. Poți edita mai multe setări din grupuri diferite.
2. Folosește unicul buton **Salvează** deasupra grupurilor. Se activează doar când există valori schimbate și toate modificările sunt valide.
3. Pentru schimbări importante, **Confirmă modificările importante** arată proiectul, valorile schimbate și efectele. Alege **Salvează modificările**, sau **Continuă editarea** pentru a reveni fără salvare.

Reguli aplicabile:

- **Renunță la modificări** elimină toate editările nesalvate. Anularea confirmării le păstrează fără să creeze un candidat salvat.
- Salvarea este legată de configurația editată. O revizie depășită oprește salvarea și păstrează datele introduse. Renunțați la modificări pentru a reîncărca setările salvate înainte de a edita din nou. Modificările simultane produc un conflict.
- Serverul verifică întreaga configurație și salvează toate modificările împreună. Salvarea revizuită doar a bugetelor permite și lucrări în așteptarea clarificărilor, fără conductor activ sau operații neterminate. Alte setări cer lucrări încheiate. O eroare păstrează datele introduse și candidatul pregătit.
- Schimbările de identitate sau mediu cer și monitorizare în pauză. Alege **Pune monitorizarea în pauză** în Sumar și așteaptă terminarea lucrărilor active; pauza nu întrerupe o lucrare.
- Bugetele se aplică înaintea următoarei încercări sau reluări și păstrează consumul și progresul. Vezi [Bugetele lucrării](#budgets).

Valorile editabile nesalvate rămân în fila browserului pentru același cont și proiect la navigare și reîncărcare. **Renunță la modificări** le șterge; deconectarea curăță drafturile păstrate. Credențialele rămân în editorii separați. Dacă stocarea browserului este indisponibilă, ține pagina deschisă sau renunță la draft. O revizie schimbată pe server blochează Salvează până renunți la modificări și reîncarci.

Salvările și verificările rulează separat de lucrări și pregătiri lungi. Așteptați rezultatul confirmat înainte de a considera schimbarea salvată. Pauza/reluarea monitorizării și semnalul de anulare nu cer un loc liber pentru lucrări. O schimbare incompatibilă rămâne pregătită pentru proiect cu un conflict explicit; lucrările active și celelalte proiecte își păstrează setările.

## TOML original {#toml}

Lângă Setările proiectului, administratorii au **Previzualizare configurație originală** și **Exportă configurația brută**. Previzualizarea arată TOML-ul salvat exact, într-un dialog care poate fi închis. Sunt excluse modificările în așteptare, fișierele de mediu separate, credențialele externe și datele lucrărilor în curs. Un TOML simplu poate conține valori în clar și trebuie tratat ca secret; exportul complet de construire refuză credențialele în clar.

Apasă **Exportă configurația brută**, alege destinația și salvează. Proiectele în container exportă un ZIP cu configurația salvată și definiția completă a imaginii. Proiectele native salvează `config.toml`. Nu există un panou de configurare a exportului. Dacă browserul nu oferă alegerea destinației, se aplică preferințele sale obișnuite de descărcare. Selectează direct ZIP-ul exportat în Proiecte → Importă configurația brută pentru a importa configurația și rețetele împreună, cu validare automată.

Administratorii gestionează sursele separat în **Detalii tehnice → Definiția imaginii**. Alege un Dockerfile sau ZIP în **Fișier de definiție**; fișierul este verificat automat. **Salvează rețeta** îl păstrează, iar **Schimbă definiția** îl înlocuiește. Tot aici se adaugă bazele locale lipsă. Baza standard a executorului ADORE este inclusă automat.

Definițiile sunt păstrate pe imagine și sunt comune proiectelor care o folosesc. Salvarea unei rețete nu construiește imaginea, nu schimbă setările și nu repornește lucrări. ZIP-ul include toate sursele declarate pentru bazele locale și un fișier Compose pentru construire pe alt server. Sunt excluse imaginile binare și pachetele instalate ulterior de agent. Registrele și sursele de pachete trebuie să fie accesibile acolo.

Dacă o rețetă este coruptă, dialogul indică ce trebuie șters pe server pentru a începe din nou. Resetarea catalogului elimină definițiile de imagine salvate pentru toate proiectele; configurațiile, autentificările și lucrările rămân neschimbate. ADORE nu șterge niciodată automat aceste date.

## Administrarea mediului din container {#system-packages}

Administratorii activează **Permite agentului administrarea mediului** în **Settings → Agent and model**. Permisiunea este implicit oprită și disponibilă doar pentru containere. Pi poate folosi `sudo -n` pentru a instala dependențe și a configura mediul, inclusiv permisiunile uneltelor; fișierele proiectului rămân deținute de utilizatorul normal. Accesul la rețea rămâne separat. Porniți o lucrare nouă după schimbare. Dependențele rămân în acel container, nu în imaginea de bază.

Containerele noi autorizate folosesc o politică seccomp comună care permite sandboxuri de aplicație și 512 MiB de memorie partajată dacă nu configurați altă valoare. Pe hosturile AppArmor, administratorul trebuie să instaleze întâi politica adore-executor inclusă pe hostul runtime-ului. Sandboxul aplicațiilor rămâne activ. Verificările native Windows necesită Windows. Administrarea include fișierele proiectului montate, nu administrarea hostului.

## Bugetele lucrării {#budgets}

Detaliile afișează **Lansări executor** (de exemplu 9 / 20) și **Lucru activ (secunde)** lângă limitele actuale ale proiectului, independent de statisticile de tokenuri. La 90% apare avertizarea de apropiere; la limită se cere majorarea înainte de reluare. Limita implicită este 20 în înrolare și `adore init`.

Administratorii pot urma **Ajustează bugetele în Setările proiectului**, deschide **Implementare**, modifica doar bugete, alege **Salvează** și confirma valorile exacte. Salvarea revizuită numai a bugetelor este permisă când lucrările așteaptă clarificări, fără conductor activ sau operații neterminate. Celelalte setări păstrează verificările obișnuite de repaus și pauză; dezvoltatorii au acces doar la citire.

Bugetele sunt recitite înaintea fiecărei încercări, inclusiv la reluare și reîncercare. Încercarea în curs își păstrează limita de timp. Lucrul activ se cumulează între reîncercări, răspunsuri și revizii; așteptarea este exclusă. Majorarea păstrează consumul, taskul și progresul salvat. O lucrare eșuată prin epuizarea bugetului cere în continuare **Reia** după ajustare. Configurația nevalidă sau lipsă oprește încercările următoare până la corectare.

Dacă limitele actuale nu pot fi citite, detaliile păstrează consumul salvat, dovezile și acțiunile de recuperare. Limitele arată — cu un mesaj explicit de indisponibilitate; nu se presupune o valoare implicită. Corectează configurația înainte de o nouă execuție.


**Implementare** (`build`) folosește `workflow.stage_timeout_overrides` sau limita generală `budgets.per_gate_timeout_seconds`. Pentru AEGIS, **Validare** (`validate`) limitează tot sesiunea agentului. ADORE nu rulează teste suplimentare; agentul alege verificările locale și CI conform instrucțiunilor repository-ului.


## Capacitatea proiectului {#project-capacity}

**Limita lucrărilor active** din Implementare este unica limită de lucrări paralele a proiectului (`polling.max_concurrent_runs`), implicit **1**. Monitorizarea, backend-ul local/container, runtime-ul Docker/Podman/WSL, imaginea, pregătirea, agentul, modelul, bugetele și politicile aparțin acestui proiect. Un proiect ocupat nu împiedică salvarea setărilor altuia.

O limită redusă pregătită oprește deja pornirile și reluările noi până când ocuparea scade sub ea; lucrările deja pornite continuă; rezervările în coadă așteaptă un loc de execuție. Nu mărește niciodată limita activă. Aplicarea sigură așteaptă în continuare lucrul neterminat; valoarea salvată și candidatul rămân vizibile până la Salvează sau Renunță la modificări.

Drafturile conexiunii sunt păstrate numai când sunt valide. Corectează un endpoint invalid sau păstrează-l în memorie; credențialele nu intră în drafturile păstrate.

## Alegerea fluxului de lucru {#workflow-choice}

**Flux de lucru implicit** din **Implementare** setează `workflow.mode`: `auto` detectează AEGIS și refuză o instalare inutilizabilă; `direct` ocolește AEGIS pentru lucrări noi. Pornirea și repornirea suprascriu această setare per lucrare. `workflow.default_kind` alege numai tipul sarcinii AEGIS.
