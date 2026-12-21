# Adăugarea unui repository

Aprobarea umană înainte de publicare este activată implicit. Administratorii pot modifica **Cere aprobare umană înainte de PR/MR** în Setări. Când este dezactivată, ADORE verifică actualitatea candidatului și a țintei înainte de publicare; testele repository-ului rămân responsabilitatea agentului.

Adăugați un repository ca proiect pentru ca ADORE să poată prelua tichetele lui pregătite, să ruleze un agent de programare pe ele și să publice MR/PR-uri ciornă pe care oamenii să le revizuiască. Doar administratorii adaugă proiecte, iar ADORE nu integrează niciodată modificările.


O verificare actuală a mediului se transferă proiectului creat. Cerințele neverificate rămân parțiale; schimbarea configurației învechește rezultatul. Dacă verificarea expiră, ruleaz-o din nou.


O autentificare CLI externă reușită rămâne parțială deoarece se poate schimba în afara ADORE fără o modificare observabilă. Conectați accesul la repository și verificați din nou pentru a lega credențialele proiectului.

## Azure DevOps Services {#azure-devops}

Alege Azure DevOps Services pentru Azure Repos și Boards în cloud; Server nu este suportat. Citește URL-ul repository-ului, confirmă **URL organizație**, **Proiect Azure**, numele repository-ului și ramura țintă, apoi introdu **Area Path pentru Work Items** exact, rezervat repository-ului, de exemplu `Payments\Backend`. Subariile sunt excluse. Administratorul instalează Azure CLI cu extensia oficială și gestionează extern autentificarea nesupravegheată a contului de serviciu ADORE; nu introduce niciodată tokenuri în setări. Accesul Git este separat. Importurile folosesc același scope. Revizuiește, verifică cerințele și creează proiectul oprit înainte de activarea preluării.

## Înainte de a începe {#before-you-start}

Pregătiți următoarele:

- Adresa repository-ului (https sau ssh) pe care contul serverului ADORE o poate citi. ADORE îl clonează în propriul dosar când creați proiectul.
- Un cont GitLab, GitHub, Gitea sau Azure DevOps Services care poate citi și actualiza tichetele și poate crea cereri de revizuire ciornă.
- Numele etichetelor ready și de aprobare. O persoană adaugă eticheta ready pentru ca un tichet să devină eligibil; vezi [Tichete pentru preluare automată](/help/tickets#labels).
- ID-ul modelului pentru Pi și, pentru containere, un serviciu Docker sau Podman pornit. Imaginea comună implicită se pregătește automat la import; imaginile personalizate trebuie să existe deja în acel serviciu. Vezi [Executori și modele](/help/executors).

## Înrolarea unui proiect nou {#add-project}

Indicațiile de sub **URL-ul repository-ului** explică adresa și acțiunea **Citește repository-ul**. Ghidul de identitate explică ID-ul fix al proiectului și câmpul editabil **Nume afișat**.

Alegeți **Înrolează un proiect nou** în [Proiecte](/projects). Asistentul ghidat începe cu Repository și identitate și are șase pași, iar schimbarea oricărui răspuns face ca validările și verificările anterioare să devină învechite.

Când nu mai există proiecte, Prezentare și Proiecte oferă administratorilor **Înrolează un proiect nou** și **Importă configurația brută**. Ștergerea ultimului proiect vă readuce la Proiecte, unde ambele acțiuni rămân disponibile.

| Pas | Ce cere |
|---|---|
| Repository și identitate | **URL-ul repository-ului** și **Citește repository-ul**: ADORE completează **Forge**, **Depozit**, **Gitea tea login**, **Ramură țintă** și ID-ul proiectului, pentru confirmare, și propune o **Calea clonei locale** pe care o puteți schimba. **Continuă** rămâne dezactivat până când repository-ul a fost citit. **Nume afișat** pornește de la numele repository-ului; **Descriere** este opțională. |
| Acces AI | Alegeți **Furnizor**, **Model**, **Efort de raționament** și detaliile endpointului, când e nevoie. Pentru un furnizor cu cheie API, pasul numește cheia de salvat în Setări după creare. Pentru **Abonament ChatGPT** afișează [autentificarea ChatGPT](/help/executors#chatgpt) a serverului; autentificarea este opțională aici și nu blochează niciodată **Continuă**. |
| Mediu | Alegeți **Rulează în**, motorul și imaginea pentru un container. Pentru **Instalat pe server** se afișează doar contul curent al sistemului de operare și opțional **PATH pentru uneltele proiectului**. Numele suplimentare de credențiale sunt opționale. |
| Eligibilitate, recenzori și limite | **Etichetă ready**, **Etichetă de aprobare**, **Revizori (separați prin virgulă)** opționali și patru limite per lucrare: lansări ale executorului, secunde active, cost raportat în USD și fișiere modificate. O limită de cost 0 dezactivează acea limită; nu înseamnă gratuit. |
| Verificare | Deschiderea acestui pas verifică automat configurarea, folderele serverului, Git și accesul la forge. **Reverifică mediul** repetă aceste verificări. **Workflow** arată separat fluxul observat al repository-ului, fără să blocheze înrolarea. Pentru execuția nativă, **Pi pe server** afișează erorile locale, inclusiv versiunile Node incompatibile. Pentru execuția în container, se verifică motorul și Pi din imaginea locală. Nu se publică nimic. **Continuă** deschide revizuirea după ce configurarea este validă. |
| Revizuire și creare | Afișează candidatul exact și locațiile de pe server, plus o listă restrânsă **Setări lăsate la valorile implicite** cu valoarea implicită a fiecărei alte setări (doar citire; le schimbați în Setări după creare). **Modifică** revine la un pas. **Creează cu preluarea oprită** clonează întâi repository-ul (dintr-un URL), verifică ramura țintă, apoi salvează proiectul și, dacă nu debifați **Creează etichetele ADORE în repository**, creează etichetele ADORE lipsă și arată rezultatul; urmează **Deschide proiectul**. |

Pentru execuția locală nativă alegeți **Rulează în → Instalat pe server**. Configurările specializate de container folosesc metoda avansată cu TOML de server de mai jos.

Alegeți **Instalat pe server** pentru Pi administrat de ADORE sub contul curent al sistemului. **PATH pentru uneltele proiectului** selectează opțional directoarele cu unelte. Vedeți [Instalarea Pi pe server](/help/executors#installed-executors).

**Locație automată** păstrează calea propusă pentru clonă. Alege **Locație personalizată** și **Alege folderul…** pentru a răsfoi folderele gazdei ADORE. Un clic selectează rândul; dublu-clic sau Enter deschide folderul. Folosește Înapoi sau Folderul părinte, apoi **Selectează folderul** pentru a confirma exact folderul existent. Introdu o destinație nouă direct în câmpul căii clonei din formularul principal. Selectorul nu creează nimic; legăturile și căile de rețea sunt refuzate. **Anulează** păstrează schița. Calea tastată în timpul încărcării listei rămâne în bara de adrese.

**Ramură țintă** listează ramurile remote pentru GitHub, GitLab și Gitea, inclusiv instanțe proprii. Ramura implicită a repository-ului este selectată și marcată **implicită**. Alegeți altă ramură dacă este nevoie. **Citește repository-ul** actualizează lista și păstrează o selecție explicită dacă ramura mai există. Schimbarea URL-ului șterge opțiunile anterioare. Dacă nu este raportată o ramură implicită, alegeți una; dacă repository-ul nu are ramuri, adăugați una acolo și recitiți-l. Se folosește accesul Git al contului ADORE; tipul forge necunoscut se selectează în continuare manual.

## Fluxurile repository-ului {#workflows}

La confirmarea înrolării ghidate sau a unui import de configurație, ADORE pregătește imaginile comune de execuție și de proxy care lipsesc, înainte să salveze proiectul. Progresul arată etapa curentă; prima pregătire poate dura câteva minute și necesită internet pe server. Importurile următoare reutilizează imaginile. După un eșec al pregătirii, reîncercați importul fără să introduceți din nou aceleași răspunsuri. Importurile native omit pregătirea containerelor. Definițiile imaginilor personalizate rămân în responsabilitatea administratorului.

**AEGIS / Direct**. Agentul descoperă și rulează verificările conform instrucțiunilor repository-ului. Cu AEGIS urmează etapele înregistrate; fără AEGIS implementează direct tichetul. ADORE urmărește progresul și jurnalul, înregistrează candidatul și cere aprobarea umană. Nu rulează separat testele repository-ului sau verificări AEGIS stricte.

## Importă configurația brută {#import-project}

În [Proiecte](/projects), alegeți **Importă configurația brută** și selectați în dialog ZIP-ul exportat sau fișierul UTF-8 `config.toml`. ADORE verifică automat fișierul, căile de pe server, dosarul de stare și secretele incluse. Corectați problemele semnalate în fișier și selectați-l din nou. Alegeți **Importă** după validare. Proiectul nou pornește cu monitorizarea în pauză și păstrează configurația octet cu octet. Sunt acceptate doar cheile configurației curente. Elimină fiecare cheie nesuportată indicată de validare; ADORE păstrează fișierul nemodificat.

Selectează direct ZIP-ul exportat complet: configurația și definițiile imaginilor sunt importate împreună. ADORE verifică și graful surselor, corespondența imaginii și definițiile existente. O definiție diferită care folosește deja numele imaginii principale este refuzată. Fișierele TOML pot avea până la 512 KiB, iar ZIP-urile până la 18 MiB. Construiește imaginile separat pe serverul destinație, folosind fișierul Compose inclus. Vezi [Setări → Exportă configurația brută](/help/settings#toml).


Un proiect nou începe cu monitorizarea oprită. Dezvoltatorii îl văd după ce un administrator acordă accesul în fila **Acces** a proiectului. În fila **Rezumat**:

Rezumatul arată și limita paralelă, locurile libere și lucrările în coadă în dreptunghiuri compacte lângă informațiile operaționale.

Setări, Statistici, Istoric și Acces nu repetă panoul de capacitate a proiectului.

1. Alegeți **Acces la repository**. Introduceți adresa serverului forge și un token de acces creat pe forge, apoi **Verifică și conectează**. Aceasta confirmă contul și accesul de citire la repository. Tokenul rămâne pe server, niciodată în browser. Alternativ, autentificați instrumentul forge sub contul de serviciu ADORE.
2. Alegeți **Verifică cerințele gazdei**. Detaliile acoperă Git, instrumentul de linie de comandă al repository-ului, autentificarea în repository, motorul de containere, Pi din imagine, plus autentificarea ChatGPT a serverului pentru un abonament ChatGPT, imaginea proxyului de rețea când [accesul la internet](/help/executors#internet) este dezactivat și cheia de căutare web când Brave sau Tavily are nevoie de una. Pentru un proiect care rulează direct pe server, **Execuție locală** înlocuiește rândurile pentru motorul de containere și imagine: verifică versiunea compatibilă de Node, Pi administrat de ADORE și credențialele furnizorului. Rândul separat **Workflow** identifică fluxul fără să execute AEGIS. Aceasta nu este o lucrare completă și nu dovedește permisiunea de push.
3. Rulați **Testează conexiunea AI** în Setări, așa cum este descris în [Executori și modele](/help/executors#test-connection).
4. Alegeți **Activează monitorizarea**. Cardul Monitorizare trece din În pauză în Activă, iar ADORE începe să preia tichetele care poartă eticheta ready. **Pune monitorizarea în pauză** oprește preluările noi, dar nu întrerupe o lucrare în curs.

## Arhivare, restaurare și ștergere {#lifecycle}

Arhivarea și ștergerea cer ca toate lucrările să fi încheiat execuția și curățarea, chiar dacă starea salvată indică deja finalizarea. Resursele fără proprietate dovedită sunt păstrate pentru inspecție.

Administratorii găsesc aceste butoane în fila Rezumat.

- **Arhivează proiectul** funcționează după încheierea lucrărilor și golirea cererilor din coadă. Păstrează setările, istoricul, metricile și înregistrările de audit și oprește lucrul nou. **Restaurează proiectul** îl readuce.
- **Șterge proiectul** apare doar pentru proiectele arhivate și vă cere să tastați numele proiectului. Elimină setările ADORE ale proiectului, istoricul lucrărilor, metricile, containerele și worktree-urile. Păstrează repository-ul și ramurile sale, worktree-urile lucrărilor predate unei persoane, un dosar de stare al lucrărilor din afara directorului ADORE și jurnalul de audit. Ștergerea este refuzată cât timp există lucru în coadă sau neterminat. **Elimină și clona locală** (nebifat) șterge și clona făcută de ADORE în dosarul său `repos`; opțiunea apare doar pentru o clonă curată a repository-ului acestui proiect, pe care nu o folosește alt proiect și de care nu mai are nevoie niciun worktree păstrat la ștergere, altfel fereastra spune de ce se păstrează clona.

> Ștergerea nu poate fi anulată. Pentru a ajusta un proiect după aceea, vezi [Setările proiectului](/help/settings).

## Autentificare Gitea pe acest calculator {#gitea-sign-in}

ADORE folosește mai întâi conexiunea salvată a proiectului. Altfel reutilizează configurația tea a contului curent. Dacă tea raportează un login lipsă, ADORE verifică locațiile standard Windows sau Linux și selectează loginul configurat, un singur login implicit sau singurul login disponibil. Mai multe conturi fără o selecție clară necesită o conexiune explicită.

Detectarea respectă `XDG_CONFIG_HOME`. Pe Windows verifică și directoarele Local AppData, Roaming AppData și `.config` din home-ul contului; pe Linux verifică directorul `.config` din home. Nu caută în cache-urile private ale aplicațiilor și nu copiază credențiale între calculatoare.

1. Deschide fila **Rezumat** a proiectului și alege **Acces la repository**.
2. Completează **Serverul depozitului** cu adresa de bază Gitea, inclusiv portul dacă este necesar.
3. Creează pe serverul Gitea un token pentru contul cu drept de citire/actualizare a tichetelor și creare de cereri de revizuire în draft și introdu-l în **Token de acces**.
4. Apasă **Verifică și conectează**. Un server HTTP necesită confirmarea afișată. O verificare eșuată păstrează conexiunea salvată.
5. Verifică din nou cerințele gazdei. Credențialele Git pentru clone/push se configurează separat.

Pe alt calculator, pregătește autentificarea CLI locală sau folosește acest formular de conectare. Arhiva de livrare nu conține tokenurile utilizatorilor.

## Alegerea fluxului de lucru {#workflow-choice}

**Fără AEGIS** suprascrie numai instrucțiunile repository-ului care impun procedurile AEGIS. Celelalte reguli de cod, licențiere și verificare rămân valabile. Fișierele AEGIS instalate rămân intacte. Direct folosește Implementare, Validare și Finalizată; verificările sunt raportate de agent. Etapele AEGIS descrise aici se aplică opțiunii **Cu AEGIS**.
